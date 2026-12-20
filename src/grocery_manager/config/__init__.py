"""Environment configuration for Grocery Hub."""

from __future__ import annotations

import logging
import os
import re
import tomllib
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.grocery_manager.paths import REPO_ROOT as _REPO_ROOT

# Committed package configuration (store aisles only).
CONFIG_DIR = Path(__file__).resolve().parent
STORE_AISLES_PATH = CONFIG_DIR / "store_aisles.txt"

# Per-week local runtime data (gitignored via .local/).
DATA_DIR = Path(".local/grocery_manager")

WEEK_PLAN_PATH = DATA_DIR / "week_plan.json"
NYT_LAST_SYNC_PATH = DATA_DIR / "nyt_last_sync.json"
LIST_HISTORY_DIR = DATA_DIR / "list_history"
_REPO_SECRETS_PATH = _REPO_ROOT / "secrets.toml"
_LEGACY_STREAMLIT_SECRETS_PATH = _REPO_ROOT / ".streamlit" / "secrets.toml"
_STREAMLIT_SECRETS_SYMLINK = _LEGACY_STREAMLIT_SECRETS_PATH
_DEFAULT_GITHUB_FEEDBACK_REPOSITORY = "rachelgramlich/grocery-manager"
_DEPLOY_FEEDBACK_TOKEN_LOG = (
    "GITHUB_FEEDBACK_TOKEN is unset; Send feedback will fail until Streamlit Cloud "
    "Secrets are updated (see docs/operations/household-deploy.md)."
)


def _coerce_bool_env(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off", ""}:
            return False
    return bool(value)


class AuthGateSettings(BaseModel):
    """Auth-only settings for ``enforce_access_gate`` (no Notion validation)."""

    require_auth: bool = False
    auth_email_allowlist: str | None = None


class Config(BaseSettings):
    """Notion and Grocery Hub settings loaded from environment / ``.env``."""

    model_config = SettingsConfigDict(
        env_file=_REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    notion_api_key: str = Field(validation_alias="NOTION_API_KEY")
    notion_recipe_database_id: str = Field(
        validation_alias="NOTION_RECIPE_DATABASE_ID",
    )
    notion_pantry_database_id: str = Field(validation_alias="NOTION_PANTRY_DATABASE_ID")
    notion_recurring_weekly_database_id: str = Field(
        validation_alias="NOTION_RECURRING_WEEKLY_DATABASE_ID",
    )
    notion_weekly_meal_plans_database_id: str = Field(
        validation_alias="NOTION_WEEKLY_MEAL_PLANS_DATABASE_ID",
    )
    notion_debug_logs_database_id: str = Field(
        validation_alias="NOTION_DEBUG_LOGS_DATABASE_ID",
    )
    # Optional: the app finds or creates an "Aisle fixes" database next to Pantry when unset.
    notion_aisle_fixes_database_id: str | None = Field(
        default=None,
        validation_alias="NOTION_AISLE_FIXES_DATABASE_ID",
    )
    default_meals: int = Field(
        default=7,
        validation_alias="DEFAULT_MEALS",
    )
    dev_ui_enabled: bool = Field(default=False, validation_alias="DEV_UI")
    notion_hub_url: str | None = Field(
        default="https://app.notion.com/p/Grocery-Manager-41deab9e0539804fbfffe9608f24634b",
        validation_alias="NOTION_HUB_URL",
    )
    notion_data_source_id: str | None = Field(
        default=None,
        validation_alias="NOTION_DATA_SOURCE_ID",
    )
    name_column: str | None = Field(
        default=None,
        validation_alias="NAME_COLUMN",
    )
    link_column: str | None = Field(
        default=None,
        validation_alias="LINK_COLUMN",
    )
    ingredients_column: str | None = Field(
        default=None,
        validation_alias="INGREDIENTS_COLUMN",
    )
    instructions_column: str | None = Field(
        default=None,
        validation_alias="INSTRUCTIONS_COLUMN",
    )
    nyt_synced_column: str | None = Field(
        default=None,
        validation_alias="NYT_SYNCED_COLUMN",
    )
    suggestion_rejections_column: str | None = Field(
        default=None,
        validation_alias="SUGGESTION_REJECTIONS_COLUMN",
    )
    plan_selections_column: str | None = Field(
        default=None,
        validation_alias="PLAN_SELECTIONS_COLUMN",
    )
    meal_plan_status_column: str | None = Field(
        default=None,
        validation_alias="MEAL_PLAN_STATUS_COLUMN",
    )
    recipe_image_column: str | None = Field(
        default=None,
        validation_alias="RECIPE_IMAGE_COLUMN",
    )
    github_feedback_token: str | None = Field(
        default=None,
        validation_alias="GITHUB_FEEDBACK_TOKEN",
    )
    github_feedback_repository: str = Field(
        default=_DEFAULT_GITHUB_FEEDBACK_REPOSITORY,
        validation_alias="GITHUB_FEEDBACK_REPOSITORY",
    )
    require_auth: bool = Field(
        default=False,
        validation_alias="REQUIRE_AUTH",
    )
    auth_email_allowlist: str | None = Field(
        default=None,
        validation_alias="AUTH_EMAIL_ALLOWLIST",
    )

    @field_validator("require_auth", "dev_ui_enabled", mode="before")
    @classmethod
    def _coerce_bool_fields(cls, value: object) -> object:
        return _coerce_bool_env(value)

    @field_validator(
        "notion_api_key",
        "notion_recipe_database_id",
        "notion_pantry_database_id",
        "notion_recurring_weekly_database_id",
        "notion_weekly_meal_plans_database_id",
        "notion_debug_logs_database_id",
        "notion_aisle_fixes_database_id",
        "notion_data_source_id",
        "name_column",
        "link_column",
        "ingredients_column",
        "instructions_column",
        "nyt_synced_column",
        "suggestion_rejections_column",
        "plan_selections_column",
        "meal_plan_status_column",
        "recipe_image_column",
        "github_feedback_token",
        "github_feedback_repository",
        "auth_email_allowlist",
        mode="before",
    )
    @classmethod
    def _strip_string(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("notion_api_key")
    @classmethod
    def _require_api_key(cls, value: str | None) -> str:
        if not value:
            raise ValueError("NOTION_API_KEY is required (set in .env or Cloud Agent Secrets)")
        return value

    @field_validator("notion_recipe_database_id")
    @classmethod
    def _require_recipe_database_id(cls, value: str | None) -> str:
        if not value:
            raise ValueError(
                "NOTION_RECIPE_DATABASE_ID is required (set in .env or Cloud Agent Secrets)",
            )
        return normalize_notion_database_id(value)

    @field_validator("notion_pantry_database_id")
    @classmethod
    def _require_pantry_database_id(cls, value: str | None) -> str:
        if not value:
            raise ValueError(
                "NOTION_PANTRY_DATABASE_ID is required (set in .env or Cloud Agent Secrets)",
            )
        return normalize_notion_database_id(value)

    @field_validator("notion_recurring_weekly_database_id")
    @classmethod
    def _require_recurring_database_id(cls, value: str | None) -> str:
        if not value:
            raise ValueError(
                "NOTION_RECURRING_WEEKLY_DATABASE_ID is required "
                "(set in .env or Cloud Agent Secrets)",
            )
        return normalize_notion_database_id(value)

    @field_validator("notion_weekly_meal_plans_database_id")
    @classmethod
    def _require_weekly_plans_database_id(cls, value: str | None) -> str:
        if not value:
            raise ValueError(
                "NOTION_WEEKLY_MEAL_PLANS_DATABASE_ID is required "
                "(set in .env or Cloud Agent Secrets)",
            )
        return normalize_notion_database_id(value)

    @field_validator("notion_debug_logs_database_id")
    @classmethod
    def _require_debug_logs_database_id(cls, value: str | None) -> str:
        if not value:
            raise ValueError(
                "NOTION_DEBUG_LOGS_DATABASE_ID is required (set in .env or Cloud Agent Secrets)",
            )
        return normalize_notion_database_id(value)


def normalize_notion_database_id(value: str) -> str:
    """Format a Notion database id as lowercase UUID when value is 32 hex chars."""
    cleaned = value.strip()
    stripped = cleaned.replace("-", "")
    if len(stripped) == 32 and re.fullmatch(r"[0-9a-fA-F]{32}", stripped):
        return (
            f"{stripped[0:8]}-{stripped[8:12]}-{stripped[12:16]}-"
            f"{stripped[16:20]}-{stripped[20:32]}"
        ).lower()
    return cleaned


def _secrets_toml_path() -> Path | None:
    """Repo-root ``secrets.toml`` first, then legacy ``.streamlit/secrets.toml``."""
    if _REPO_SECRETS_PATH.is_file():
        return _REPO_SECRETS_PATH
    if _LEGACY_STREAMLIT_SECRETS_PATH.is_file():
        return _LEGACY_STREAMLIT_SECRETS_PATH
    return None


def ensure_streamlit_secrets_symlink() -> None:
    """Link ``.streamlit/secrets.toml`` to repo-root ``secrets.toml`` for Streamlit auth."""
    if not _REPO_SECRETS_PATH.is_file():
        return
    _STREAMLIT_SECRETS_SYMLINK.parent.mkdir(parents=True, exist_ok=True)
    desired = _REPO_SECRETS_PATH.resolve()
    if _STREAMLIT_SECRETS_SYMLINK.is_symlink():
        if _STREAMLIT_SECRETS_SYMLINK.resolve() == desired:
            return
        _STREAMLIT_SECRETS_SYMLINK.unlink()
    elif _STREAMLIT_SECRETS_SYMLINK.is_file():
        return
    _STREAMLIT_SECRETS_SYMLINK.symlink_to("../secrets.toml")


def _setdefault_env(key: str, value: object) -> None:
    if isinstance(value, bool):
        os.environ.setdefault(key, "true" if value else "false")
    else:
        os.environ.setdefault(key, str(value))


def _apply_flat_secrets_mapping(raw: dict[str, object]) -> None:
    """Map flat TOML / ``st.secrets`` keys into ``os.environ`` (skip nested ``[auth]``)."""
    for key, value in raw.items():
        if isinstance(value, dict):
            continue
        _setdefault_env(str(key), value)


def _apply_streamlit_secrets_file_to_environ() -> None:
    """Inject flat keys from repo-root ``secrets.toml`` (local dev)."""
    path = _secrets_toml_path()
    if path is None:
        return
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    _apply_flat_secrets_mapping(raw)


def _apply_streamlit_runtime_secrets_to_environ() -> None:
    """Inject flat keys from ``st.secrets`` (Streamlit Community Cloud Secrets)."""
    try:
        import streamlit as st
        from streamlit.errors import StreamlitSecretNotFoundError
    except ImportError:
        return
    try:
        secrets = st.secrets
        mapping: dict[str, object] = {}
        for key in secrets:
            if key == "auth":
                continue
            mapping[str(key)] = secrets[key]
    except (
        KeyError,
        TypeError,
        AttributeError,
        RuntimeError,
        StreamlitSecretNotFoundError,
    ):
        return
    _apply_flat_secrets_mapping(mapping)


def _format_config_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors():
        loc = error.get("loc", ())
        field = loc[0] if loc else "config"
        msg = error.get("msg", "invalid value")
        parts.append(f"{field}: {msg}")
    detail = "; ".join(parts)
    return (
        "Configuration is invalid. Check repo-root secrets.toml or Streamlit Cloud Secrets "
        f"(NOTION_*, GITHUB_*, NYT_*, unprefixed app keys). Details: {detail}"
    )


def _prime_config_environ() -> None:
    _apply_streamlit_runtime_secrets_to_environ()
    _apply_streamlit_secrets_file_to_environ()


def load_auth_gate_settings() -> AuthGateSettings:
    """Load Google gate flags without validating Notion credentials."""
    _prime_config_environ()
    return AuthGateSettings(
        require_auth=_coerce_bool_env(os.environ.get("REQUIRE_AUTH", "false")),
        auth_email_allowlist=os.environ.get("AUTH_EMAIL_ALLOWLIST"),
    )


def warn_if_missing_github_feedback_token_when_deployed() -> None:
    """Log once per process when auth-gated deploy lacks ``GITHUB_FEEDBACK_TOKEN``."""
    gate = load_auth_gate_settings()
    if not gate.require_auth:
        return
    token = os.environ.get("GITHUB_FEEDBACK_TOKEN", "").strip()
    if token:
        return
    logging.getLogger(__name__).warning(_DEPLOY_FEEDBACK_TOKEN_LOG)


def load_config() -> Config:
    """Load configuration from environment, Streamlit secrets, ``secrets.toml``, and ``.env``."""
    _prime_config_environ()
    try:
        return Config()
    except ValidationError as exc:
        for error in exc.errors():
            loc = error.get("loc", ())
            if "notion_api_key" in loc:
                raise ValueError(
                    "NOTION_API_KEY is required (set in .env or Cloud Agent Secrets)",
                ) from exc
            if "notion_recipe_database_id" in loc:
                raise ValueError(
                    "NOTION_RECIPE_DATABASE_ID is required (set in .env or Cloud Agent Secrets)",
                ) from exc
            if "notion_pantry_database_id" in loc:
                raise ValueError(
                    "NOTION_PANTRY_DATABASE_ID is required (set in .env or Cloud Agent Secrets)",
                ) from exc
            if "notion_recurring_weekly_database_id" in loc:
                raise ValueError(
                    "NOTION_RECURRING_WEEKLY_DATABASE_ID is required "
                    "(set in .env or Cloud Agent Secrets)",
                ) from exc
            if "notion_weekly_meal_plans_database_id" in loc:
                raise ValueError(
                    "NOTION_WEEKLY_MEAL_PLANS_DATABASE_ID is required "
                    "(set in .env or Cloud Agent Secrets)",
                ) from exc
            if "notion_debug_logs_database_id" in loc:
                raise ValueError(
                    "NOTION_DEBUG_LOGS_DATABASE_ID is required "
                    "("
                    "set in .env or Cloud Agent Secrets)",
                ) from exc
        raise ValueError(_format_config_validation_error(exc)) from exc
