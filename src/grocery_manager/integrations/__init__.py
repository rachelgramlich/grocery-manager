"""External service integrations (Notion, NYT Cooking, …)."""

from src.grocery_manager.integrations.notion import NotionRecipesDB, Recipe

__all__ = ["NotionRecipesDB", "Recipe"]
