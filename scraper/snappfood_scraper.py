#!/usr/bin/env python3
"""
Snappfood vendor menu scraper -> CSV (category,name,description,price,image,available)

Setup:
    pip install playwright
    # No `playwright install` needed if Chrome/Chromium/Brave/Edge is already installed;
    # it is auto-detected, or pass --browser-path /path/to/browser

Usage:
    python snappfood_scraper.py "https://snappfood.ir/restaurant/menu/<vendor-slug>/" -o menu.csv
    python snappfood_scraper.py <url> --full-size-images --headed

Notes:
  * The output CSV is ACCUMULATIVE: existing rows are never deleted. Each run
    merges the scraped items into the file (key = category + name). New items are
    appended, items already present get their price/description/image refreshed.
    This keeps breakfast / lunch / dinner items even after they leave the site.
  * The `available` column is recomputed on EVERY run: 1 = the item was found on the
    Snappfood page during this run, 0 = it is stored in the CSV but not on the page now.
  * The menu list is virtualized, so items are collected while scrolling.
  * Price = the regular price (data-product-fee), NOT the discounted price.
    Values are in Toman, exactly as shown on the site.
"""
import argparse
import csv
import os
import re
import shutil
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

EXTRACT_JS = """
() => {
  const out = [];
  document.querySelectorAll('[data-testid^="ProductCard-"]').forEach(card => {
    const id = card.getAttribute('data-product-id') || card.getAttribute('data-testid');
    const name = card.getAttribute('data-product-name') ||
                 (card.querySelector('h3') || {}).textContent || '';
    const category = card.getAttribute('data-category-name') || '';

    // description: <p> in the sibling block right after the <h3> wrapper
    let desc = '';
    const h3 = card.querySelector('h3');
    if (h3 && h3.parentElement && h3.parentElement.nextElementSibling) {
      const p = h3.parentElement.nextElementSibling.querySelector('p');
      if (p) desc = p.textContent;
    }

    // regular (non-discounted) price lives on the inner element with data-product-fee
    const priceEl = card.querySelector('[data-product-fee]');
    let price = priceEl ? priceEl.getAttribute('data-product-fee') : '';
    if (!price && priceEl) price = priceEl.getAttribute('data-product-price') || '';
    if (!price) {
      const t = card.querySelector('.price span[dir="ltr"]');
      price = t ? t.textContent : '';
    }

    const img = card.querySelector('img');
    const image = img ? (img.getAttribute('src') || '') : '';

    out.push({id, category, name, desc, price, image});
  });
  return out;
}
"""


def clean_text(s: str) -> str:
    return re.sub(r"[ \t]*\n[ \t]*", " ", (s or "")).strip()


def clean_price(s: str) -> str:
    # strip separators (٬ , space) and convert Persian/Arabic digits to ASCII
    trans = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    digits = re.sub(r"\D", "", (s or "").translate(trans))
    return digits


# Snappfood serves its own logo for items without a photo; we use our own picture instead.
PLACEHOLDER = "assets/placeholder.svg"


# Fixed display order of categories. Categories not listed here go after these,
# in order of first appearance.
CATEGORY_ORDER = ["صبحانه", "رژیمی", "ساندویچ", "کته", "خوراک", "سالاد", "پیتزا", "نوشیدنی", "سرویس اضافه", "سس"]


def _norm_cat(name: str) -> str:
    return re.sub(r"\s+", " ", name.replace("ي", "ی").replace("ك", "ک")).strip()


def normalize_image(url: str) -> str:
    url = (url or "").strip()
    return PLACEHOLDER if (not url or "placeholder-images" in url) else url


def full_size(url: str) -> str:
    # https://cdn.snappfood.ir/200x201/cdn/... -> https://cdn.snappfood.ir/cdn/...
    return re.sub(r"(cdn\.snappfood\.ir)/\d+x\d+/", r"\1/", url)


def find_system_browser():
    """Find an installed Chromium-based browser so no Playwright download is needed."""
    names = [
        "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
        "brave-browser", "brave", "microsoft-edge", "microsoft-edge-stable",
        "vivaldi", "opera",
    ]
    for n in names:
        path = shutil.which(n)
        if path:
            return path
    return None


def scrape(url: str, headed: bool, step: int, pause: float, full_imgs: bool,
           browser_path: str = None):
    items = {}  # id -> row, insertion ordered (keeps menu order)
    with sync_playwright() as p:
        exe = browser_path or find_system_browser()
        if exe:
            print(f"Using browser: {exe}")
            browser = p.chromium.launch(executable_path=exe, headless=not headed)
        else:
            # falls back to Playwright's own bundled Chromium (needs `playwright install chromium`)
            browser = p.chromium.launch(headless=not headed)
        ctx = browser.new_context(locale="fa-IR", viewport={"width": 430, "height": 900})
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector('[data-testid^="ProductCard-"]', timeout=60000)

        def harvest():
            added = 0
            for r in page.evaluate(EXTRACT_JS):
                if r["id"] in items:
                    continue
                img = r["image"]
                if full_imgs and img:
                    img = full_size(img)
                img = normalize_image(img)
                items[r["id"]] = {
                    "category": clean_text(r["category"]),
                    "name": clean_text(r["name"]),
                    "description": clean_text(r["desc"]),
                    "price": clean_price(r["price"]),
                    "image": img,
                }
                added += 1
            return added

        page.mouse.move(200, 500)

        # Pass 1: scroll down; stop only after many rounds with nothing new
        idle_rounds = 0
        while idle_rounds < 15:
            added = harvest()
            idle_rounds = 0 if added else idle_rounds + 1
            # bring the last rendered card to the bottom of the viewport, then wheel-scroll
            page.evaluate(
                """() => {
                  const c = document.querySelectorAll('[data-testid^="ProductCard-"]');
                  if (c.length) c[c.length - 1].scrollIntoView({block: 'end'});
                }"""
            )
            page.mouse.wheel(0, step)
            time.sleep(pause)

        # Pass 2: click every category tab so each section gets rendered and harvested
        tabs = page.evaluate(
            """() => [...document.querySelectorAll('.byn-tab-item[data-category-id]')]
                      .map(t => t.getAttribute('data-category-id'))"""
        )
        for cid in tabs:
            try:
                page.evaluate(
                    """(id) => {
                      const t = document.querySelector('.byn-tab-item[data-category-id="' + id + '"]');
                      if (t) t.click();
                    }""",
                    cid,
                )
                time.sleep(pause + 0.6)
                harvest()
                for _ in range(4):  # nudge down inside the section
                    page.mouse.wheel(0, step)
                    time.sleep(pause)
                    harvest()
            except Exception as e:
                print(f"tab {cid} skipped: {e}")

        # summary per category
        counts = {}
        for r in items.values():
            counts[r["category"]] = counts.get(r["category"], 0) + 1
        for c, n in counts.items():
            print(f"  {c}: {n}")
        browser.close()
    return list(items.values())


FIELDS = ["category", "name", "description", "price", "image", "available"]


def item_key(row: dict) -> tuple:
    return (row["category"], row["name"])


def load_existing(path: str) -> list:
    """Read the current CSV (if any) so previously collected items are preserved."""
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            row = {k: (r.get(k) or "").strip() for k in FIELDS}
            row["image"] = normalize_image(row["image"])
            if row["name"]:
                rows.append(row)
    return rows


def merge_rows(existing: list, scraped: list):
    """Merge scraped rows into existing ones without ever removing anything.

    Returns (merged_rows, stats). Existing order is kept; rows are grouped by category (CATEGORY_ORDER).
    For items already present, non-empty scraped values replace the old ones (so
    price changes are picked up); an empty scraped value never wipes a stored one.

    `available` is recomputed from scratch: "1" for every item found in this scrape,
    "0" for every stored item that was not found.
    """
    merged = {}
    for r in existing:
        merged.setdefault(item_key(r), r)

    seen = set()
    added = updated = 0
    for r in scraped:
        k = item_key(r)
        seen.add(k)
        old = merged.get(k)
        if old is None:
            merged[k] = {**r, "available": "1"}
            added += 1
            continue
        new = {f: (r[f] or old[f]) for f in FIELDS if f != "available"}
        # a real photo is never replaced by the placeholder
        if r["image"] in ("", PLACEHOLDER) and old["image"] not in ("", PLACEHOLDER):
            new["image"] = old["image"]
        new["available"] = old["available"]  # settled below, for every row at once
        if new != old:
            merged[k] = new
            updated += 1

    for k, row in merged.items():
        row["available"] = "1" if k in seen else "0"

    # keep the file grouped by category, in CATEGORY_ORDER (unknown ones last)
    fixed = {_norm_cat(c): i for i, c in enumerate(CATEGORY_ORDER)}
    first = {}
    for row in merged.values():
        first.setdefault(row["category"], len(first))
    rows = sorted(
        merged.values(),
        key=lambda r: (fixed.get(_norm_cat(r["category"]), len(fixed)), first[r["category"]]),
    )
    available = sum(1 for r in rows if r["available"] == "1")
    stats = {
        "added": added,
        "updated": updated,
        "available": available,
        "unavailable": len(rows) - available,
    }
    return rows, stats


def write_csv(path: str, rows: list) -> None:
    """Write atomically (temp file + rename) so a crash can't leave a half-written CSV."""
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        # utf-8-sig so Excel shows Persian correctly; use encoding="utf-8" if you prefer
        with os.fdopen(fd, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("-o", "--output", default="menu.csv")
    ap.add_argument("--headed", action="store_true", help="show the browser")
    ap.add_argument("--step", type=int, default=500, help="scroll step in px")
    ap.add_argument("--pause", type=float, default=0.8, help="seconds between scrolls")
    ap.add_argument("--browser-path",
                    help="path to a Chrome/Chromium/Brave/Edge executable (auto-detected if omitted)")
    ap.add_argument("--min-items", type=int, default=1,
                    help="abort WITHOUT touching the CSV if fewer items are scraped")
    ap.add_argument("--full-size-images", action="store_true",
                    help="drop the 200x201 thumbnail prefix from image URLs")
    a = ap.parse_args()

    scraped = scrape(a.url, a.headed, a.step, a.pause, a.full_size_images, a.browser_path)
    if len(scraped) < a.min_items:
        sys.exit(f"Only {len(scraped)} items found (min {a.min_items}); CSV not modified.")

    existing = load_existing(a.output)
    merged, st = merge_rows(existing, scraped)
    write_csv(a.output, merged)
    print(
        f"Scraped {len(scraped)} items: {st['added']} new, {st['updated']} updated. "
        f"Saved {len(merged)} total items to {a.output} "
        f"({st['available']} available, {st['unavailable']} unavailable)"
    )


if __name__ == "__main__":
    main()