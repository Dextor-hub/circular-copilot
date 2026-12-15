"""Takes the README screenshots from a running server (uvicorn on :8010)."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8010"
OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)

ASKS = [
    ("ask-kyc-this-year.png", "What changed in KYC rules this year?"),
    ("ask-money-mule.png", "When can a bank put a debit hold on a suspected money mule account?"),
    ("ask-superseded.png", "What is the cooling-off period on a digital loan?"),
]

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1180, "height": 900}, device_scale_factor=2)
    page.goto(BASE)
    for name, q in ASKS:
        page.fill("#q", q)
        page.click("button.go")
        page.wait_for_selector("#out .cite", timeout=180_000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / name), full_page=True)
        print("saved", name)
    page.click("#tCmp")
    page.click("#cmp button.go")
    page.wait_for_selector("#cmpOut .chg", timeout=300_000)
    page.wait_for_timeout(400)
    page.set_viewport_size({"width": 1180, "height": 1100})
    page.screenshot(path=str(OUT / "compare.png"))
    print("saved compare.png")
    page.click("#tLib")
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / "library.png"))
    print("saved library.png")
    b.close()
