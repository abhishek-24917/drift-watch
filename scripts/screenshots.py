"""Regenerate README screenshots from the seeded demo (Playwright).

Playwright is NOT a project dependency (it downloads browsers). Install it
locally if you want fresh screenshots:

    pip install playwright && playwright install chromium

Then, with the app seeded and serving (see docs/deployment.md):

    DRIFTWATCH_DATABASE_URL=sqlite:///./data/demo.db python scripts/seed_demo.py
    uvicorn modeldriftwatch.app.main:app --port 8000        # in another terminal
    python scripts/screenshots.py           # writes docs/screenshots/*.jpg

Outputs mirror the existing committed screenshots:
- docs/screenshots/overview.jpg  (project overview, seeded RETRAIN demo)
- docs/screenshots/drift-explorer.jpg

If Playwright is unavailable this script exits with instructions instead of
fabricating images. Never commit screenshots you did not actually capture.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
BASE = os.environ.get("MODELDRIFTWATCH_URL", "http://localhost:8000")


def main() -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "Playwright is not installed. To regenerate screenshots:\n"
            "  pip install playwright && playwright install chromium\n"
            "  python scripts/seed_demo.py   (with your demo DATABASE_URL)\n"
            "  uvicorn modeldriftwatch.app.main:app --port 8000\n"
            "  python scripts/screenshots.py\n"
            "Existing committed screenshots were captured previously; "
            "no new images were fabricated."
        )
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.goto(BASE, wait_until="networkidle")
        # Land on the seeded demo project if present; otherwise capture overview.
        page.wait_for_selector("text=demo-electricity", timeout=15_000)
        page.click("text=demo-electricity")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=str(OUT / "overview.jpg"), type="jpeg", quality=80)
        page.goto(BASE + "/#/projects/1/drift", wait_until="networkidle")
        page.wait_for_timeout(2_000)
        page.screenshot(path=str(OUT / "drift-explorer.jpg"), type="jpeg", quality=80)
        browser.close()
    print(f"screenshots written to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
