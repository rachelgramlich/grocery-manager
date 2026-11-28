"""Batch backfill for existing Notion recipe rows (ingredients and metadata)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from src.grocery_manager.ingredients.parsed import is_nyt_cooking_url
from src.grocery_manager.ingredients.sync import prepare_ingredients_for_notion
from src.grocery_manager.integrations.notion import (
    ColumnInfo,
    DatabaseSchema,
    NotionFieldValues,
    NotionRecipesDB,
    Recipe,
    notion_page_url,
)
from src.grocery_manager.integrations.notion_io_errors import NOTION_BOUNDARY_ERRORS
from src.grocery_manager.recipes.add_recipe import _weeknight_column_name
from src.grocery_manager.recipes.classify import MEALS_WITHOUT_DINNER_CATEGORY, classify_recipe
from src.grocery_manager.recipes.recipe_image_attach import attach_recipe_cover_image
from src.grocery_manager.recipes.recipe_image_resolver import (
    ImageResolveError,
    resolve_recipe_image_url,
)
from src.grocery_manager.recipes.recipe_images import recipe_has_cover_image
from src.grocery_manager.recipes.recipe_meal_plan_stats import (
    filter_columns_for_recipe_classify,
    is_meal_plan_tracking_column,
)
from src.grocery_manager.recipes.recipe_metadata_na import (
    PROTEIN_LEGACY_NONE_LABEL,
    protein_column_name,
    protein_na_option,
)
from src.grocery_manager.recipes.recipe_schema_columns import (
    dinner_lunch_category_na_option,
    is_dinner_lunch_category_column,
    is_dinner_lunch_category_na_only,
)
from src.grocery_manager.recipes.scraper import ScrapeError, ingredients_to_text, scrape_recipe
from src.grocery_manager.recipes.weeknight import is_weeknight_friendly

if TYPE_CHECKING:
    from src.grocery_manager.integrations.notion import (
        ColumnInfo,
        DatabaseSchema,
        NotionFieldValues,
        NotionRecipesDB,
        Recipe,
    )

_LUNCH_DINNER_MEALS = frozenset({"Lunch", "Dinner"})

ProgressCallback = Callable[[str], None]
FractionCallback = Callable[[float], None]


@dataclass(slots=True)
class BackfillSummary:
    """Counts for a backfill run."""

    scanned: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    messages: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CommonMetadataRepairSummary:
    """Result of strip + metadata backfill (rule-based repair, not blind overwrite)."""

    strip: BackfillSummary | None = None
    protein_none_to_na: BackfillSummary | None = None
    backfill: BackfillSummary | None = None


def recipe_has_link(recipe: Recipe) -> bool:
    return bool((recipe.link or "").strip())


def recipe_missing_cover_image(recipe: Recipe, schema: DatabaseSchema) -> bool:
    if not schema.image_column:
        return False
    if not recipe_has_link(recipe):
        return False
    return not recipe_has_cover_image(recipe, schema)


def recipes_missing_cover_images(recipes: list[Recipe], schema: DatabaseSchema) -> list[Recipe]:
    return [recipe for recipe in recipes if recipe_missing_cover_image(recipe, schema)]


def ingredients_text(recipe: Recipe) -> str:
    return (recipe.ingredients or "").strip()


def recipe_missing_ingredients(recipe: Recipe, schema: DatabaseSchema) -> bool:
    if not schema.ingredients_column:
        return False
    if not recipe_has_link(recipe):
        return False
    return not ingredients_text(recipe)


def recipes_missing_ingredients(recipes: list[Recipe], schema: DatabaseSchema) -> list[Recipe]:
    return [recipe for recipe in recipes if recipe_missing_ingredients(recipe, schema)]


def recipe_manual_ingredients_in_notion(recipe: Recipe, schema: DatabaseSchema) -> bool:
    """No link and no ingredients — cannot auto-backfill; edit both in Notion."""
    if not schema.ingredients_column:
        return not recipe_has_link(recipe)
    return not recipe_has_link(recipe) and not ingredients_text(recipe)


def recipes_manual_ingredients_in_notion(
    recipes: list[Recipe],
    schema: DatabaseSchema,
) -> list[Recipe]:
    return [recipe for recipe in recipes if recipe_manual_ingredients_in_notion(recipe, schema)]


def recipe_possibly_missing_all_checkboxes(recipe: Recipe, schema: DatabaseSchema) -> bool:
    """All review checkboxes unchecked — may be intentional; shown as *possibly* missing."""
    if not schema.checkbox_columns:
        return False
    return all(not bool(recipe.properties.get(col.name)) for col in schema.checkbox_columns)


def recipes_possibly_missing_all_checkboxes(
    recipes: list[Recipe],
    schema: DatabaseSchema,
) -> list[Recipe]:
    return [recipe for recipe in recipes if recipe_possibly_missing_all_checkboxes(recipe, schema)]


def normalize_meal_values(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, list):
        return {str(item).strip() for item in value if str(item).strip()}
    text = str(value).strip()
    return {text} if text else set()


def meal_values_on_recipe(recipe: Recipe, schema: DatabaseSchema) -> set[str]:
    for col in schema.filter_columns:
        if col.name.lower() == "meal":
            return normalize_meal_values(recipe.properties.get(col.name))
    return set()


def metadata_filter_columns_for_meals(
    schema: DatabaseSchema,
    meals: set[str],
) -> list[ColumnInfo]:
    """Which select/multi columns to scan or fill for a known (or unknown) meal set."""
    unknown_meal = not meals
    columns: list[ColumnInfo] = []
    for col in schema.filter_columns:
        if is_meal_plan_tracking_column(col.name):
            continue
        key = col.name.lower()
        if key in ("meal", "cuisine"):
            columns.append(col)
        elif key == "protein":
            if unknown_meal or meals & _LUNCH_DINNER_MEALS:
                columns.append(col)
        elif is_dinner_lunch_category_column(col.name):
            if unknown_meal or meals & _LUNCH_DINNER_MEALS or meals & MEALS_WITHOUT_DINNER_CATEGORY:
                columns.append(col)
        elif key == "tags":
            if unknown_meal or meals != {"Drink"}:
                columns.append(col)
        elif unknown_meal or meals & _LUNCH_DINNER_MEALS:
            columns.append(col)
    return columns


def metadata_checkbox_columns_for_meals(
    schema: DatabaseSchema,
    meals: set[str],
) -> list[ColumnInfo]:
    """Weeknight friendly only when Meal includes Dinner."""
    if "Dinner" not in meals:
        return []
    weeknight_column = _weeknight_column_name(schema)
    if not weeknight_column:
        return []
    return [col for col in schema.checkbox_columns if col.name == weeknight_column]


def metadata_backfill_columns_for_recipe(
    recipe: Recipe,
    schema: DatabaseSchema,
) -> list[ColumnInfo]:
    meals = meal_values_on_recipe(recipe, schema)
    return [
        *metadata_filter_columns_for_meals(schema, meals),
        *metadata_checkbox_columns_for_meals(schema, meals),
    ]


def metadata_column_names(schema: DatabaseSchema) -> list[str]:
    """Filter column names considered for metadata backfill when meal is unknown."""
    return [col.name for col in metadata_filter_columns_for_meals(schema, set())]


def is_blank_metadata_value(column_type: str, value: Any) -> bool:
    if value is None:
        return True
    if column_type in ("select", "status"):
        return not str(value).strip()
    if column_type == "multi_select":
        if not isinstance(value, list):
            return True
        return len(value) == 0 or all(not str(item).strip() for item in value)
    return False


def is_blank_checkbox_value(value: Any) -> bool:
    return not bool(value)


def _column_is_blank(col: ColumnInfo, value: Any) -> bool:
    if col.type == "checkbox":
        return is_blank_checkbox_value(value)
    return is_blank_metadata_value(col.type, value)


def recipe_missing_metadata(recipe: Recipe, schema: DatabaseSchema) -> bool:
    """Link + ingredients, with an empty meal-aware metadata column."""
    if not recipe_has_link(recipe):
        return False
    if not ingredients_text(recipe):
        return False
    for col in metadata_backfill_columns_for_recipe(recipe, schema):
        if _column_is_blank(col, recipe.properties.get(col.name)):
            return True
    return False


def recipes_missing_metadata(recipes: list[Recipe], schema: DatabaseSchema) -> list[Recipe]:
    return [recipe for recipe in recipes if recipe_missing_metadata(recipe, schema)]


def dinner_category_column_name(schema: DatabaseSchema) -> str | None:
    from src.grocery_manager.recipes.recipe_schema_columns import (
        dinner_lunch_category_column_from_schema,
    )

    return dinner_lunch_category_column_from_schema(schema)


def dinner_lunch_category_na_label(schema: DatabaseSchema) -> str | None:
    column = dinner_category_column_name(schema)
    if not column:
        return None
    col = schema.all_columns.get(column)
    if not col:
        return None
    return dinner_lunch_category_na_option(col.options)


def recipe_has_invalid_dinner_category(recipe: Recipe, schema: DatabaseSchema) -> bool:
    """Dessert/drink/breakfast rows whose Dinner/Lunch Category is empty or not **N/A**."""
    column = dinner_category_column_name(schema)
    na_label = dinner_lunch_category_na_label(schema)
    if not column or not na_label:
        return False
    meals = meal_values_on_recipe(recipe, schema)
    if not meals or not meals & MEALS_WITHOUT_DINNER_CATEGORY:
        return False
    current = recipe.properties.get(column)
    if is_blank_metadata_value("multi_select", current):
        return True
    return not is_dinner_lunch_category_na_only(current, na_label=na_label)


def recipes_invalid_dinner_category(
    recipes: list[Recipe],
    schema: DatabaseSchema,
) -> list[Recipe]:
    return [recipe for recipe in recipes if recipe_has_invalid_dinner_category(recipe, schema)]


def run_strip_invalid_dinner_categories(
    db: NotionRecipesDB,
    candidates: list[Recipe],
    *,
    on_progress: ProgressCallback | None = None,
    on_fraction: FractionCallback | None = None,
) -> BackfillSummary:
    """Set Dinner/Lunch Category to N/A for dessert, drink, or breakfast."""
    column = dinner_category_column_name(db.schema)
    na_label = dinner_lunch_category_na_label(db.schema)
    summary = BackfillSummary(scanned=len(candidates))
    if not column or not na_label:
        summary.skipped = len(candidates)
        return summary

    total = len(candidates)
    for index, recipe in enumerate(candidates, start=1):
        if on_fraction and total:
            on_fraction(index / total)
        if not recipe_has_invalid_dinner_category(recipe, db.schema):
            summary.skipped += 1
            continue
        db.update_recipe(recipe.page_id, {column: [na_label]})
        summary.succeeded += 1
        if on_progress:
            on_progress(format_recipe_progress_line("Set Dinner/Lunch Category to N/A: ", recipe))

    if on_fraction:
        on_fraction(1.0)
    return summary


def _ingredient_lines(recipe: Recipe) -> list[str]:
    return [line.strip() for line in ingredients_text(recipe).splitlines() if line.strip()]


def _blank_metadata_updates(
    recipe: Recipe,
    schema: DatabaseSchema,
    inferred: NotionFieldValues,
    *,
    eligible_names: set[str],
) -> NotionFieldValues:
    """Only write inferred values into empty cells; never replace existing non-blank tags."""
    updates: NotionFieldValues = {}
    columns_by_name = {col.name: col for col in [*schema.filter_columns, *schema.checkbox_columns]}
    for name in eligible_names:
        col = columns_by_name.get(name)
        if col is None or name not in inferred:
            continue
        current = recipe.properties.get(col.name)
        if not _column_is_blank(col, current):
            continue
        value = inferred[name]
        if value is None or value in ("", []):
            continue
        updates[name] = value
    return updates


def _resolve_total_minutes(
    url: str,
    *,
    nyt_client: Any | None,
) -> float | None:
    if nyt_client is not None and is_nyt_cooking_url(url):
        from src.grocery_manager.integrations.nyt_cooking import _fetch_nyt_total_minutes

        minutes = _fetch_nyt_total_minutes(nyt_client, "", url)
        if minutes is not None:
            return minutes
    try:
        scraped = scrape_recipe(url)
    except ScrapeError:
        return None
    else:
        return scraped.total_time_minutes


def infer_metadata_field_values(
    db: NotionRecipesDB,
    recipe: Recipe,
    *,
    nyt_client: Any | None = None,
) -> NotionFieldValues:
    schema = db.schema
    url = (recipe.link or "").strip()
    filter_columns = filter_columns_for_recipe_classify(schema.filter_columns)
    total_minutes = _resolve_total_minutes(url, nyt_client=nyt_client)
    inferred = classify_recipe(
        recipe.name,
        _ingredient_lines(recipe),
        filter_columns,
        total_minutes=total_minutes,
        weeknight_column=None,
    )

    meals = meal_values_on_recipe(recipe, schema)
    meals |= normalize_meal_values(inferred.get("Meal"))

    if "Dinner" in meals:
        weeknight_column = _weeknight_column_name(schema)
        if weeknight_column:
            inferred[weeknight_column] = is_weeknight_friendly(
                recipe.name,
                meal="Dinner",
                total_minutes=total_minutes,
            )

    eligible_names = {col.name for col in metadata_filter_columns_for_meals(schema, meals)}
    eligible_names |= {col.name for col in metadata_checkbox_columns_for_meals(schema, meals)}

    return _blank_metadata_updates(
        recipe,
        schema,
        inferred,
        eligible_names=eligible_names,
    )


def format_backfill_summary(label: str, summary: BackfillSummary) -> str:
    return (
        f"{label}: {summary.succeeded} updated, "
        f"{summary.failed} failed, {summary.skipped} skipped "
        f"(of {summary.scanned} scanned)"
    )


def format_common_metadata_repair_summary(summary: CommonMetadataRepairSummary) -> str:
    parts: list[str] = []
    if summary.strip is not None:
        parts.append(format_backfill_summary("Strip invalid categories", summary.strip))
    if summary.protein_none_to_na is not None:
        parts.append(format_backfill_summary("Protein None → N/A", summary.protein_none_to_na))
    if summary.backfill is not None:
        parts.append(format_backfill_summary("Metadata backfill", summary.backfill))
    return " · ".join(parts) if parts else "No repair steps ran"


def recipe_has_legacy_protein_none(recipe: Recipe, schema: DatabaseSchema) -> bool:
    """Protein is **None** but the schema also offers **N/A** (should normalize)."""
    column = protein_column_name(schema)
    col = schema.all_columns.get(column) if column else None
    if not column or col is None:
        return False
    na_label = protein_na_option(col.options)
    if not na_label or na_label == PROTEIN_LEGACY_NONE_LABEL:
        return False
    current = recipe.properties.get(column)
    if not isinstance(current, list) or not current:
        return False
    items = [str(item).strip() for item in current if str(item).strip()]
    return PROTEIN_LEGACY_NONE_LABEL in items and na_label not in items


def recipes_legacy_protein_none(recipes: list[Recipe], schema: DatabaseSchema) -> list[Recipe]:
    return [recipe for recipe in recipes if recipe_has_legacy_protein_none(recipe, schema)]


def run_normalize_protein_none_to_na(
    db: NotionRecipesDB,
    candidates: list[Recipe],
    *,
    on_progress: ProgressCallback | None = None,
    on_fraction: FractionCallback | None = None,
) -> BackfillSummary:
    column = protein_column_name(db.schema)
    col = db.schema.all_columns.get(column) if column else None
    na_label = protein_na_option(col.options) if col else None
    summary = BackfillSummary(scanned=len(candidates))
    if not column or not col or not na_label or na_label == PROTEIN_LEGACY_NONE_LABEL:
        summary.skipped = len(candidates)
        return summary

    total = len(candidates)
    for index, recipe in enumerate(candidates, start=1):
        if on_fraction and total:
            on_fraction(index / total)
        if not recipe_has_legacy_protein_none(recipe, db.schema):
            summary.skipped += 1
            continue
        current = recipe.properties.get(column)
        assert isinstance(current, list)
        updated = [
            na_label if str(item).strip() == PROTEIN_LEGACY_NONE_LABEL else str(item).strip()
            for item in current
            if str(item).strip()
        ]
        db.update_recipe(recipe.page_id, {column: updated})
        summary.succeeded += 1
        if on_progress:
            on_progress(format_recipe_progress_line("Protein None → N/A: ", recipe))

    if on_fraction:
        on_fraction(1.0)
    return summary


def run_common_metadata_repair(
    db: NotionRecipesDB,
    recipes: list[Recipe],
    *,
    nyt_client: Any | None = None,
    do_strip: bool = True,
    do_protein_normalize: bool = True,
    do_backfill: bool = True,
    on_progress: ProgressCallback | None = None,
    on_fraction: FractionCallback | None = None,
) -> CommonMetadataRepairSummary:
    """Strip rule-invalid dinner/lunch tags, normalize Protein, then backfill metadata."""
    result = CommonMetadataRepairSummary()
    steps = [do_strip, do_protein_normalize, do_backfill]
    step_index = 0

    def _step_fraction(inner: float, *, active: bool) -> None:
        if not on_fraction or not any(steps):
            return
        total_steps = sum(1 for flag in steps if flag)
        base = step_index / total_steps
        on_fraction(base + (inner / total_steps if active else 0.0))

    if do_strip:
        invalid = recipes_invalid_dinner_category(recipes, db.schema)
        if on_progress:
            on_progress(f"Strip: {len(invalid)} recipe(s) with invalid dinner/lunch category")
        result.strip = run_strip_invalid_dinner_categories(
            db,
            invalid,
            on_progress=on_progress,
            on_fraction=lambda f: _step_fraction(f, active=True),
        )
        step_index += 1
        _step_fraction(1.0, active=False)

    if do_protein_normalize:
        legacy_protein = recipes_legacy_protein_none(recipes, db.schema)
        if on_progress:
            on_progress(f"Protein: {len(legacy_protein)} recipe(s) with legacy None")
        result.protein_none_to_na = run_normalize_protein_none_to_na(
            db,
            legacy_protein,
            on_progress=on_progress,
            on_fraction=lambda f: _step_fraction(f, active=True),
        )
        step_index += 1
        _step_fraction(1.0, active=False)

    if do_backfill:
        missing = recipes_missing_metadata(recipes, db.schema)
        if on_progress:
            on_progress(f"Backfill: {len(missing)} recipe(s) with empty metadata")
        result.backfill = run_metadata_backfill(
            db,
            missing,
            nyt_client=nyt_client,
            on_progress=on_progress,
            on_fraction=lambda f: _step_fraction(f, active=True),
        )
        step_index += 1
        _step_fraction(1.0, active=False)

    if on_fraction:
        on_fraction(1.0)
    return result


def _markdown_link_label(text: str) -> str:
    """Escape brackets so recipe titles are safe inside Markdown link text."""
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def recipe_notion_markdown_link(recipe: Recipe) -> str:
    """Recipe name as a Markdown link to its Notion page, or plain text when no page id."""
    page_id = (recipe.page_id or "").strip()
    label = _markdown_link_label(recipe.name)
    if not page_id:
        return label
    return f"[{label}]({notion_page_url(page_id)})"


def format_recipe_progress_line(prefix: str, recipe: Recipe, *, suffix: str = "") -> str:
    """Progress log prefix + linked recipe name + optional suffix (Markdown when page id exists)."""
    return f"{prefix}{recipe_notion_markdown_link(recipe)}{suffix}"


def format_backfill_failed_line(recipe: Recipe, reason: str) -> str:
    """Progress line for a failed recipe row (includes a Notion link when possible)."""
    return format_recipe_progress_line("Failed: ", recipe, suffix=f" — {reason}")


def run_ingredients_backfill(
    db: NotionRecipesDB,
    candidates: list[Recipe],
    *,
    on_progress: ProgressCallback | None = None,
    on_fraction: FractionCallback | None = None,
) -> BackfillSummary:
    schema = db.schema
    summary = BackfillSummary(scanned=len(candidates))
    if not schema.ingredients_column:
        summary.skipped = len(candidates)
        return summary

    total = len(candidates)
    for index, recipe in enumerate(candidates, start=1):
        if on_fraction and total:
            on_fraction(index / total)

        url = (recipe.link or "").strip()
        if not url:
            summary.skipped += 1
            if on_progress:
                on_progress(format_recipe_progress_line("Skipped (no link): ", recipe))
            continue

        if on_progress:
            on_progress(format_recipe_progress_line("Scraping ingredients: ", recipe))

        try:
            scraped = scrape_recipe(url)
        except ScrapeError as exc:
            summary.failed += 1
            if on_progress:
                on_progress(format_backfill_failed_line(recipe, str(exc)))
            continue

        if not scraped.ingredients:
            summary.skipped += 1
            if on_progress:
                on_progress(
                    format_recipe_progress_line("Skipped (no ingredients on page): ", recipe)
                )
            continue

        ingredients_text_value = prepare_ingredients_for_notion(
            ingredients_to_text(scraped.ingredients),
            source_url=url,
        )
        db.update_recipe(
            recipe.page_id,
            {schema.ingredients_column: ingredients_text_value},
        )
        summary.succeeded += 1
        if on_progress:
            on_progress(format_recipe_progress_line("Updated ingredients: ", recipe))

    if on_fraction:
        on_fraction(1.0)
    return summary


def run_metadata_backfill(
    db: NotionRecipesDB,
    candidates: list[Recipe],
    *,
    nyt_client: Any | None = None,
    on_progress: ProgressCallback | None = None,
    on_fraction: FractionCallback | None = None,
) -> BackfillSummary:
    summary = BackfillSummary(scanned=len(candidates))
    total = len(candidates)

    for index, recipe in enumerate(candidates, start=1):
        if on_fraction and total:
            on_fraction(index / total)

        url = (recipe.link or "").strip()
        if not url:
            summary.skipped += 1
            if on_progress:
                on_progress(format_recipe_progress_line("Skipped (no link): ", recipe))
            continue

        if on_progress:
            on_progress(format_recipe_progress_line("Inferring metadata: ", recipe))

        try:
            updates = infer_metadata_field_values(db, recipe, nyt_client=nyt_client)
        except (ScrapeError, *NOTION_BOUNDARY_ERRORS) as exc:
            summary.failed += 1
            if on_progress:
                on_progress(format_backfill_failed_line(recipe, str(exc)))
            continue

        if not updates:
            summary.skipped += 1
            if on_progress:
                on_progress(format_recipe_progress_line("Skipped (nothing to fill): ", recipe))
            continue

        db.update_recipe(recipe.page_id, updates)
        summary.succeeded += 1
        detail = ", ".join(f"{key}={value!r}" for key, value in updates.items())
        if on_progress:
            on_progress(
                format_recipe_progress_line("Updated metadata: ", recipe, suffix=f" ({detail})")
            )

    if on_fraction:
        on_fraction(1.0)
    return summary


def run_image_backfill(
    db: NotionRecipesDB,
    candidates: list[Recipe],
    *,
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
    on_fraction: FractionCallback | None = None,
) -> BackfillSummary:
    schema = db.schema
    summary = BackfillSummary(scanned=len(candidates))
    if not schema.image_column:
        summary.skipped = len(candidates)
        if on_progress:
            on_progress("Skipped: no Files image column configured in Notion.")
        return summary

    total = len(candidates)
    for index, recipe in enumerate(candidates, start=1):
        if on_fraction and total:
            on_fraction(index / total)

        url = (recipe.link or "").strip()
        if not url:
            summary.skipped += 1
            if on_progress:
                on_progress(format_recipe_progress_line("Skipped (no link): ", recipe))
            continue

        if recipe_has_cover_image(recipe, schema):
            summary.skipped += 1
            if on_progress:
                on_progress(format_recipe_progress_line("Skipped (already has image): ", recipe))
            continue

        if on_progress:
            on_progress(format_recipe_progress_line("Resolving cover image: ", recipe))

        try:
            resolved = resolve_recipe_image_url(url)
        except ImageResolveError as exc:
            summary.failed += 1
            if on_progress:
                on_progress(format_backfill_failed_line(recipe, str(exc)))
            continue

        if dry_run:
            summary.succeeded += 1
            if on_progress:
                on_progress(
                    format_recipe_progress_line(
                        "Would upload: ",
                        recipe,
                        suffix=(f" [{resolved.host}/{resolved.method}] → {resolved.image_url}"),
                    )
                )
            continue

        try:
            result = attach_recipe_cover_image(db, recipe.page_id, url, dry_run=False)
        except NOTION_BOUNDARY_ERRORS as exc:
            summary.failed += 1
            if on_progress:
                on_progress(format_backfill_failed_line(recipe, str(exc)))
            continue
        if result.ok:
            summary.succeeded += 1
            if on_progress:
                on_progress(
                    format_recipe_progress_line(
                        "Updated image: ",
                        recipe,
                        suffix=f" ({resolved.host})",
                    )
                )
        else:
            summary.failed += 1
            if on_progress:
                on_progress(
                    format_backfill_failed_line(
                        recipe,
                        result.error or "upload failed",
                    )
                )

    if on_fraction:
        on_fraction(1.0)
    return summary
