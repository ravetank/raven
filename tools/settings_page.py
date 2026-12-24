"""
tools/settings_page.py
Writes docs/settings.md from the explanations in config/settings.py:

    uv run python -m tools.settings_page
"""

from config import explained, settings

PAGE = settings.BASE_DIR / "docs" / "settings.md"

if __name__ == "__main__":
    PAGE.parent.mkdir(exist_ok=True)
    PAGE.write_text(explained.as_page(explained.read()), "utf-8")
    print(f"Wrote {PAGE}")
