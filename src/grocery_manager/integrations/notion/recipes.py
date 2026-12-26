"""Notion database integration for recipe storage."""

from __future__ import annotations

__all__ = [
    "NOTION_CLEAR_SELECT",
    "ColumnInfo",
    "DatabaseSchema",
    "NotionFieldValues",
    "NotionRecipesDB",
    "Recipe",
    "normalize_recipe_link",
    "normalize_recipe_name",
    "notion_page_url",
    "recipe_export_link",
    "recipe_lookup_key",
]

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from notion_client import Client

from src.grocery_manager.integrations.notion.data_source import resolve_notion_data_source_id
from src.grocery_manager.integrations.notion.table import build_notion_rich_text
from src.grocery_manager.recipes.recipe_images import (
    read_files_property_download,
    read_files_property_names,
    recipe_has_cover_image,
)

if TYPE_CHECKING:
    from src.grocery_manager.config import Config

# Values accepted by ``create_recipe`` / ``update_recipe`` keyed by Notion column name.
# Strings map to title/url/text/select/status; lists to multi_select; bool to checkbox;
# int/float to number; ``None`` skips the field on create.
type NotionFieldValues = dict[str, str | list[str] | bool | int | float | None]


@dataclass
class ColumnInfo:
    name: str
    type: str
    options: list[str] = field(default_factory=list)


@dataclass
class DatabaseSchema:
    name_column: str
    link_column: str
    ingredients_column: str | None
    filter_columns: list[ColumnInfo]
    checkbox_columns: list[ColumnInfo]
    all_columns: dict[str, ColumnInfo]
    instructions_column: str | None = None
    image_column: str | None = None

    @property
    def review_columns(self) -> list[ColumnInfo]:
        """Select/multi-select/status columns plus checkbox columns for review."""
        return [*self.filter_columns, *self.checkbox_columns]


@dataclass
class Recipe:
    page_id: str
    name: str
    link: str | None
    ingredients: str | None
    properties: dict[str, Any]
    last_edited_time: datetime | None = None
    image_file_url: str | None = None
    image_file_url_expires_at: datetime | None = None


def normalize_recipe_name(name: str) -> str:
    """Trim leading/trailing whitespace on recipe titles (Notion and plan lines both use this)."""
    return name.strip()


_YOUTUBE_WATCH_HOSTS = frozenset({"youtube.com", "m.youtube.com"})


def normalize_recipe_link(url: str) -> str:
    """Canonical recipe URL for duplicate detection and Notion storage."""
    stripped = url.strip()
    if not stripped:
        return ""
    parsed = urlparse(stripped)
    netloc = parsed.netloc.lower()
    netloc = netloc.removeprefix("www.")
    path = parsed.path.rstrip("/") or parsed.path
    query = ""
    if netloc in _YOUTUBE_WATCH_HOSTS and path == "/watch":
        video_ids = parse_qs(parsed.query).get("v", [])
        if video_ids:
            query = urlencode({"v": video_ids[0]})
    return urlunparse((parsed.scheme.lower(), netloc, path, "", query, ""))


def recipe_lookup_key(name: str) -> str:
    """Case-insensitive match key — same normalization as meal pickers and Notion reads."""
    return normalize_recipe_name(name).lower()


def notion_page_url(page_id: str) -> str:
    """Return a browser URL for a Notion page from its API page id."""
    return f"https://www.notion.so/{page_id.replace('-', '')}"


def recipe_export_link(recipe: Recipe) -> str | None:
    """Prefer external Link when set; otherwise link to the Notion recipe card."""
    external = (recipe.link or "").strip()
    if external:
        return external
    page_id = (recipe.page_id or "").strip()
    if page_id:
        return notion_page_url(page_id)
    return None


def _normalize_recipe_field_values(
    schema: DatabaseSchema,
    field_values: NotionFieldValues,
) -> NotionFieldValues:
    updated: NotionFieldValues | None = None

    name_column = schema.name_column
    if name_column in field_values:
        raw = field_values[name_column]
        if isinstance(raw, str):
            normalized = normalize_recipe_name(raw)
            if normalized != raw:
                updated = dict(field_values)
                updated[name_column] = normalized

    link_column = schema.link_column
    base = updated if updated is not None else field_values
    if link_column in base:
        raw_link = base[link_column]
        if isinstance(raw_link, str):
            normalized_link = normalize_recipe_link(raw_link)
            if normalized_link != raw_link:
                if updated is None:
                    updated = dict(field_values)
                updated[link_column] = normalized_link

    return updated if updated is not None else field_values


DEFAULT_NYT_SYNCED_COLUMN = "Synced from NYT recipe box"

# Meal-plan stat columns (also listed in recipe_meal_plan_stats); included on list queries.
_STAT_NUMBER_COLUMNS = (
    "Rejection count",
    "Selection count",
    "Suggestion rejections",
    "Plan selections",
)
_STAT_STATUS_COLUMNS = ("Meal plan status",)


class _NotionClearSelect:
    """Sentinel: clear a Notion select/status property on update."""


NOTION_CLEAR_SELECT = _NotionClearSelect()


class NotionRecipesDB:
    def __init__(self, config: Config) -> None:
        self._client = Client(auth=config.notion_api_key)
        self._database_id = config.notion_recipe_database_id
        self._config = config
        self._data_source_id = self._resolve_data_source_id()
        self.schema = self._load_schema()

    def _resolve_data_source_id(self) -> str:
        """Resolve the data source that holds column schema (Notion API 2025+)."""
        return resolve_notion_data_source_id(
            self._client.databases,
            self._client.data_sources,
            self._database_id,
            configured_id=self._config.notion_data_source_id,
            prefer_property="Link",
        )

    def _load_schema(self) -> DatabaseSchema:
        ds = self._client.data_sources.retrieve(data_source_id=self._data_source_id)
        properties = ds.get("properties", {})

        all_columns: dict[str, ColumnInfo] = {}
        title_columns: list[str] = []
        url_columns: list[str] = []
        text_columns: list[str] = []
        filter_columns: list[ColumnInfo] = []
        checkbox_columns: list[ColumnInfo] = []

        for name, prop in properties.items():
            prop_type = prop.get("type", "")
            options = _extract_options(prop, prop_type)
            all_columns[name] = ColumnInfo(name=name, type=prop_type, options=options)

            if prop_type == "title":
                title_columns.append(name)
            elif prop_type == "url":
                url_columns.append(name)
            elif prop_type in ("rich_text", "text"):
                text_columns.append(name)
            elif prop_type in ("select", "multi_select", "status"):
                filter_columns.append(all_columns[name])
            elif prop_type == "checkbox":
                checkbox_columns.append(all_columns[name])

        name_column = self._config.name_column or (title_columns[0] if title_columns else "Name")
        link_column = self._resolve_link_column(url_columns, all_columns)
        ingredients_column = self._resolve_ingredients_column(text_columns, all_columns)
        instructions_column = self._resolve_instructions_column(
            text_columns,
            all_columns,
            ingredients_column,
        )
        image_column = self._resolve_image_column(all_columns)

        return DatabaseSchema(
            name_column=name_column,
            link_column=link_column,
            ingredients_column=ingredients_column,
            image_column=image_column,
            instructions_column=instructions_column,
            filter_columns=filter_columns,
            checkbox_columns=checkbox_columns,
            all_columns=all_columns,
        )

    def _resolve_link_column(
        self,
        url_columns: list[str],
        all_columns: dict[str, ColumnInfo],
    ) -> str:
        if self._config.link_column:
            return self._config.link_column
        if "Link" in url_columns:
            return "Link"
        if "Link" in all_columns:
            return "Link"
        if len(url_columns) == 1:
            return url_columns[0]
        if not url_columns:
            raise ValueError("No URL column found in Notion database")
        raise ValueError("Multiple URL columns found; set LINK_COLUMN in .env")

    def _resolve_ingredients_column(
        self,
        text_columns: list[str],
        all_columns: dict[str, ColumnInfo],
    ) -> str | None:
        if self._config.ingredients_column:
            return self._config.ingredients_column
        if "Ingredients" in text_columns:
            return "Ingredients"
        if "Ingredients" in all_columns:
            return "Ingredients"
        return None

    def _resolve_instructions_column(
        self,
        text_columns: list[str],
        all_columns: dict[str, ColumnInfo],
        ingredients_column: str | None,
    ) -> str | None:
        if self._config.instructions_column:
            return self._config.instructions_column
        if "Instructions" in text_columns or "Instructions" in all_columns:
            resolved = "Instructions"
        else:
            return None
        if resolved == ingredients_column:
            return None
        return resolved

    def _resolve_image_column(self, all_columns: dict[str, ColumnInfo]) -> str | None:
        if self._config.recipe_image_column:
            name = self._config.recipe_image_column
            column = all_columns.get(name)
            if column and column.type == "files":
                return name
            return None
        for candidate in ("Cover image", "Cover Image", "Image", "Cover", "Photo"):
            column = all_columns.get(candidate)
            if column and column.type == "files":
                return candidate
        files_columns = [name for name, col in all_columns.items() if col.type == "files"]
        if len(files_columns) == 1:
            return files_columns[0]
        return None

    def nyt_synced_column_name(self) -> str | None:
        """Return the NYT sync checkbox column if it exists in the database."""
        name = self._config.nyt_synced_column or DEFAULT_NYT_SYNCED_COLUMN
        column = self.schema.all_columns.get(name)
        if column and column.type == "checkbox":
            return name
        return None

    def query_recipes(self) -> list[Recipe]:
        recipes = [self._page_to_recipe(page) for page in self._query_recipe_pages()]
        return self._fill_missing_recipe_image_urls(recipes)

    def query_recipes_edited_since(self, since: datetime) -> list[Recipe]:
        """Recipes created or edited at or after ``since`` (Notion stamps to the minute)."""
        edited_filter = {
            "timestamp": "last_edited_time",
            "last_edited_time": {"on_or_after": since.astimezone(UTC).isoformat()},
        }
        pages = self._query_recipe_pages(filter=edited_filter)
        recipes = [self._page_to_recipe(page) for page in pages]
        return self._fill_missing_recipe_image_urls(recipes)

    def _fill_missing_recipe_image_urls(self, recipes: list[Recipe]) -> list[Recipe]:
        """List queries can omit file download URLs; retrieve those pages for Browse."""
        schema = self.schema
        image_column = schema.image_column
        if not image_column:
            return recipes
        filled: list[Recipe] = []
        for recipe in recipes:
            if recipe.image_file_url or not recipe_has_cover_image(recipe, schema):
                filled.append(recipe)
                continue
            page = self._client.pages.retrieve(page_id=recipe.page_id)
            filled.append(self._page_to_recipe(page))
        return filled

    def _recipe_query_filter_properties(self) -> list[str]:
        """Notion property names for list queries — every field ``Recipe`` reads on refresh."""
        schema = self.schema
        names: set[str] = {schema.name_column, schema.link_column}
        if schema.ingredients_column:
            names.add(schema.ingredients_column)
        if schema.instructions_column:
            names.add(schema.instructions_column)
        if schema.image_column:
            names.add(schema.image_column)
        for col in schema.filter_columns:
            names.add(col.name)
        for col in schema.checkbox_columns:
            names.add(col.name)
        for configured in (
            self._config.suggestion_rejections_column,
            self._config.plan_selections_column,
            self._config.meal_plan_status_column,
        ):
            if configured and configured.strip():
                names.add(configured.strip())
        for column_name in (*_STAT_NUMBER_COLUMNS, *_STAT_STATUS_COLUMNS):
            if column_name in schema.all_columns:
                names.add(column_name)
        nyt_column = self.nyt_synced_column_name()
        if nyt_column:
            names.add(nyt_column)
        return sorted(names)

    def _query_recipe_pages(
        self,
        *,
        filter: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        pages: list[dict[str, Any]] = []
        cursor: str | None = None
        filter_properties = self._recipe_query_filter_properties()
        while True:
            query_kwargs: dict[str, Any] = {
                "data_source_id": self._data_source_id,
                "filter_properties": filter_properties,
            }
            if filter is not None:
                query_kwargs["filter"] = filter
            if cursor is not None:
                query_kwargs["start_cursor"] = cursor
            response = self._client.data_sources.query(**query_kwargs)
            pages.extend(response.get("results", []))
            if not response.get("has_more"):
                break
            cursor = response.get("next_cursor")
        return pages

    def find_by_link(self, url: str) -> Recipe | None:
        stripped = url.strip()
        if not stripped:
            return None
        canonical = normalize_recipe_link(stripped)
        candidates: list[str] = []
        for candidate in (canonical, stripped, stripped.rstrip("/")):
            if candidate and candidate not in candidates:
                candidates.append(candidate)
        for candidate in candidates:
            recipe = self._find_recipe_by_link_equals(candidate)
            if recipe is not None:
                return recipe
        return self._find_by_link_scan(stripped)

    def _find_recipe_by_link_equals(self, url: str) -> Recipe | None:
        link_column = self.schema.link_column
        column = self.schema.all_columns.get(link_column)
        if column is None or column.type != "url":
            return self._find_by_link_scan(url)
        response = self._client.data_sources.query(
            data_source_id=self._data_source_id,
            filter={"property": link_column, "url": {"equals": url}},
            filter_properties=self._recipe_query_filter_properties(),
        )
        for page in response.get("results", []):
            recipe = self._page_to_recipe(page)
            if recipe.link and self._recipe_links_match(recipe.link, url):
                return recipe
        return None

    def _recipe_links_match(self, stored: str, candidate: str) -> bool:
        return normalize_recipe_link(stored) == normalize_recipe_link(candidate)

    def _find_by_link_scan(self, url: str) -> Recipe | None:
        target = normalize_recipe_link(url)
        if not target:
            return None
        for recipe in self.query_recipes():
            if recipe.link and normalize_recipe_link(recipe.link) == target:
                return recipe
        return None

    def create_recipe(self, field_values: NotionFieldValues) -> Recipe:
        field_values = _normalize_recipe_field_values(self.schema, field_values)
        properties = {
            name: self._to_notion_property(name, value)
            for name, value in field_values.items()
            if value is not None and value not in ("", [])
        }
        page = self._client.pages.create(
            parent={
                "type": "data_source_id",
                "data_source_id": self._data_source_id,
            },
            properties=properties,
        )
        return self._page_to_recipe(page)

    def upload_recipe_image_file(
        self,
        page_id: str,
        column_name: str,
        *,
        filename: str,
        data: bytes,
        content_type: str,
    ) -> Recipe:
        """Upload bytes to Notion and set a Files property (single cover image)."""
        column = self.schema.all_columns.get(column_name)
        if column is None or column.type != "files":
            raise ValueError(f"Not a Files column: {column_name}")

        upload = self._client.file_uploads.create(
            mode="single_part",
            filename=filename,
            content_type=content_type,
        )
        upload_id = upload["id"]
        self._client.file_uploads.send(
            upload_id,
            file=(filename, data, content_type),
        )
        # single_part: send leaves the upload in `uploaded` status — attach via
        # page update (no separate complete call; see Notion file_uploads API).

        properties = {
            column_name: {
                "files": [
                    {
                        "type": "file_upload",
                        "name": filename,
                        "file_upload": {"id": upload_id},
                    },
                ],
            },
        }
        page = self._client.pages.update(page_id=page_id, properties=properties)
        return self._page_to_recipe(page)

    def update_recipe(self, page_id: str, field_values: NotionFieldValues) -> Recipe:
        field_values = _normalize_recipe_field_values(self.schema, field_values)
        properties = {
            name: self._to_notion_property(name, value)
            for name, value in field_values.items()
            if value is not None or value is NOTION_CLEAR_SELECT
        }
        page = self._client.pages.update(page_id=page_id, properties=properties)
        return self._page_to_recipe(page)

    def trash_recipe(self, page_id: str) -> None:
        """Move a recipe page to Notion's trash (recoverable there for 30 days)."""
        self._client.pages.update(page_id=page_id, in_trash=True)

    def get_select_options(self, column_name: str) -> list[str]:
        column = self.schema.all_columns.get(column_name)
        return column.options if column else []

    def strip_whitespace_from_all_recipe_names(
        self,
        *,
        dry_run: bool = True,
    ) -> tuple[list[tuple[str, str, str]], list[str]]:
        """Trim leading/trailing spaces on recipe titles.

        Returns ``(updates, skip_messages)`` where each update is
        ``(page_id, before, after)`` and skips explain conflicts.
        """
        name_column = self.schema.name_column
        scanned: list[tuple[str, str, str]] = []
        cursor: str | None = None
        while True:
            response = self._client.data_sources.query(
                data_source_id=self._data_source_id,
                start_cursor=cursor,
            )
            for page in response.get("results", []):
                page_id = page["id"]
                props = page.get("properties", {})
                raw_name = _read_property(props.get(name_column))
                if not raw_name:
                    continue
                before = str(raw_name)
                after = normalize_recipe_name(before)
                scanned.append((page_id, before, after))
            if not response.get("has_more"):
                break
            cursor = response.get("next_cursor")

        key_owner: dict[str, str] = {}
        for page_id, _before, after in scanned:
            key = recipe_lookup_key(after)
            key_owner.setdefault(key, page_id)

        changes: list[tuple[str, str, str]] = []
        skips: list[str] = []
        for page_id, before, after in scanned:
            if before == after:
                continue
            key = recipe_lookup_key(after)
            owner = key_owner.get(key)
            if owner != page_id:
                skips.append(
                    f"Skipped {before!r} → {after!r}: another recipe already uses that title.",
                )
                continue
            changes.append((page_id, before, after))

        if dry_run or not changes:
            return changes, skips

        for page_id, _before, after in changes:
            self.update_recipe(page_id, {name_column: after})
        return changes, skips

    def canonicalize_all_recipe_links(
        self,
        *,
        dry_run: bool = True,
    ) -> tuple[list[tuple[str, str, str, str]], list[str]]:
        """Rewrite stored recipe links with :func:`normalize_recipe_link`.

        Returns ``(updates, skips)`` where each update is
        ``(page_id, recipe_name, before, after)``.
        """
        link_column = self.schema.link_column
        key_owner: dict[str, str] = {}
        changes: list[tuple[str, str, str, str]] = []
        skips: list[str] = []

        for recipe in self.query_recipes():
            link = (recipe.link or "").strip()
            if not link:
                continue
            after = normalize_recipe_link(link)
            if link == after:
                continue
            owner = key_owner.get(after)
            if owner is not None and owner != recipe.page_id:
                skips.append(
                    f"Skipped {recipe.name!r}: canonical link {after!r} already on another recipe.",
                )
                continue
            key_owner.setdefault(after, recipe.page_id)
            changes.append((recipe.page_id, recipe.name, link, after))

        if dry_run or not changes:
            return changes, skips

        for page_id, _name, _before, after in changes:
            self.update_recipe(page_id, {link_column: after})
        return changes, skips

    def _page_to_recipe(self, page: dict[str, Any]) -> Recipe:
        props = page.get("properties", {})
        schema = self.schema

        raw_name = _read_property(props.get(schema.name_column))
        name = normalize_recipe_name(str(raw_name)) if raw_name else ""
        image_column = schema.image_column
        image_download = (
            read_files_property_download(props.get(image_column)) if image_column else None
        )
        return Recipe(
            page_id=page["id"],
            name=name,
            link=_read_property(props.get(schema.link_column)),
            ingredients=(
                _read_property(props.get(schema.ingredients_column))
                if schema.ingredients_column
                else None
            ),
            properties={name: _read_property(prop) for name, prop in props.items()},
            last_edited_time=_parse_notion_timestamp(page.get("last_edited_time")),
            image_file_url=image_download.url if image_download else None,
            image_file_url_expires_at=image_download.expires_at if image_download else None,
        )

    def _to_notion_property(self, column_name: str, value: Any) -> dict[str, Any]:
        column = self.schema.all_columns.get(column_name)
        if column is None:
            raise ValueError(f"Unknown column: {column_name}")

        if column.type == "title":
            return {"title": [{"text": {"content": str(value)}}]}
        if column.type == "url":
            # Notion clears a URL with null; an empty string is rejected.
            return {"url": str(value) or None}
        if column.type in ("rich_text", "text"):
            return build_notion_rich_text(value)
        if column.type == "select":
            if value is NOTION_CLEAR_SELECT:
                return {"select": None}
            return {"select": {"name": str(value)}}
        if column.type == "multi_select":
            values = value if isinstance(value, list) else [value]
            return {"multi_select": [{"name": str(v)} for v in values]}
        if column.type == "status":
            if value is NOTION_CLEAR_SELECT:
                return {"status": None}
            return {"status": {"name": str(value)}}
        if column.type == "checkbox":
            return {"checkbox": bool(value)}
        if column.type == "number":
            return {"number": float(value)}
        raise ValueError(f"Unsupported column type for {column_name}: {column.type}")


def _extract_options(prop: dict[str, Any], prop_type: str) -> list[str]:
    if prop_type == "select":
        return [opt["name"] for opt in prop.get("select", {}).get("options", [])]
    if prop_type == "multi_select":
        return [opt["name"] for opt in prop.get("multi_select", {}).get("options", [])]
    if prop_type == "status":
        return [opt["name"] for opt in prop.get("status", {}).get("options", [])]
    return []


def _parse_notion_timestamp(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _read_property(prop: dict[str, Any] | None) -> Any:
    if not prop:
        return None

    prop_type = prop.get("type")
    if prop_type == "title":
        texts = prop.get("title", [])
        return "".join(item.get("plain_text", "") for item in texts) or None
    if prop_type in ("rich_text", "text"):
        texts = prop.get("rich_text", [])
        return "".join(item.get("plain_text", "") for item in texts) or None
    if prop_type == "url":
        return prop.get("url")
    if prop_type == "select":
        selected = prop.get("select")
        return selected.get("name") if selected else None
    if prop_type == "multi_select":
        return [item.get("name", "") for item in prop.get("multi_select", [])]
    if prop_type == "status":
        status = prop.get("status")
        return status.get("name") if status else None
    if prop_type == "checkbox":
        return prop.get("checkbox")
    if prop_type == "number":
        return prop.get("number")
    if prop_type == "files":
        return read_files_property_names(prop)
    return None
