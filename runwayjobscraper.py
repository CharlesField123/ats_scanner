#!/usr/bin/env python3
"""
Runway.io Job Scraper
Clicks "Add Filters", sets:
  - Posted Within    → Last 24 Hours
  - Role Type        → Internship + Full-Time
  - Work Arrangement → Remote
Then parses job cards from the real DOM structure.

Requirements:
    pip install playwright
    playwright install chromium

Usage:
    python runway_jobs_scraper.py
    python runway_jobs_scraper.py --debug          # saves screenshots + prints filter panel text
    python runway_jobs_scraper.py --no-headless    # watch the browser live
    python runway_jobs_scraper.py --output jobs.json
    python runway_jobs_scraper.py --no-filter      # skip filters, scrape everything (for debugging)
"""

import json
import re
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright, Page

BASE_URL = "https://app.joinrunway.io/explore"
SCREENSHOT_DIR = Path("./runway_debug_screenshots")

# ── Date helpers ───────────────────────────────────────────────────────────────

def parse_relative_date(s: str) -> datetime | None:
    now = datetime.now(timezone.utc)
    s = s.strip().lower()
    if not s:
        return None
    if s in ("just now", "moments ago", "now", "today"):
        return now
    if m := re.match(r"(\d+)\s*min", s):
        return now - timedelta(minutes=int(m.group(1)))
    if m := re.match(r"(\d+)\s*h(?:our)?", s):
        return now - timedelta(hours=int(m.group(1)))
    if "yesterday" in s:
        return now - timedelta(days=1)
    if m := re.match(r"(\d+)\s*day", s):
        return now - timedelta(days=int(m.group(1)))
    if m := re.match(r"(\d+)\s*week", s):
        return now - timedelta(weeks=int(m.group(1)))
    for fmt in ("%b %d", "%B %d", "%m/%d/%Y", "%Y-%m-%d", "%b %d, %Y"):
        try:
            parsed = datetime.strptime(s.strip(), fmt)
            if parsed.year == 1900:
                parsed = parsed.replace(year=now.year)
            return parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None

def is_within_24h(date_str: str) -> bool:
    posted = parse_relative_date(date_str)
    if posted is None:
        # If we can't parse the date, include it — the UI filter already
        # narrowed to last 24h so unknown dates are likely fine
        return True
    return posted >= datetime.now(timezone.utc) - timedelta(hours=24)

# ── Screenshot helper ──────────────────────────────────────────────────────────

def shot(page: Page, name: str, debug: bool):
    if not debug:
        return
    SCREENSHOT_DIR.mkdir(exist_ok=True)
    p = SCREENSHOT_DIR / f"{name}.png"
    page.screenshot(path=str(p), full_page=True)
    print(f"    [screenshot] {p}")

# ── Accordion / filter helpers ─────────────────────────────────────────────────

def expand_accordion(page: Page, section_label: str) -> bool:
    """Click a Radix accordion button to expand it (if not already open)."""
    btn = page.locator("button[data-radix-collection-item]") \
              .filter(has_text=section_label).first
    if btn.count() == 0:
        print(f"  [-] Accordion not found: '{section_label}'")
        return False
    if btn.get_attribute("data-state") != "open":
        btn.click()
        page.wait_for_timeout(700)
    print(f"  [+] Expanded: '{section_label}'")
    return True


def get_region(page: Page, section_label: str):
    """Return the region locator for an accordion section."""
    btn = page.locator("button[data-radix-collection-item]") \
              .filter(has_text=section_label).first
    if btn.count() == 0:
        return None
    region_id = btn.get_attribute("aria-controls")
    if not region_id:
        return None
    return page.locator(f"#{region_id}")


def debug_region(page: Page, section_label: str):
    region = get_region(page, section_label)
    if region and region.count() > 0:
        print(f"\n  [debug '{section_label}']:")
        print("  " + region.inner_text().replace("\n", "\n  "))
        print()


def select_in_section(page: Page, section_label: str, *option_labels: str) -> bool:
    """Expand a section then click the first matching option inside it."""
    expand_accordion(page, section_label)
    region = get_region(page, section_label)
    if region is None or region.count() == 0:
        print(f"  [-] Region not accessible for '{section_label}'")
        return False

    for label in option_labels:
        for sel in [
            f"label:has-text('{label}')",
            f"button:has-text('{label}')",
            f"div[role='option']:has-text('{label}')",
            f"div[role='menuitem']:has-text('{label}')",
            f"li:has-text('{label}')",
            f"span:has-text('{label}')",
            f"p:has-text('{label}')",
        ]:
            try:
                el = region.locator(sel).first
                if el.count() > 0:
                    el.scroll_into_view_if_needed()
                    el.click()
                    print(f"    [+] Selected '{label}' in '{section_label}'")
                    page.wait_for_timeout(400)
                    return True
            except Exception:
                continue

    print(f"  [-] No option matched in '{section_label}': {option_labels}")
    return False

# ── Apply filters ──────────────────────────────────────────────────────────────

def apply_filters(page: Page, debug: bool):
    # Open filter panel
    print("[*] Opening filter panel...")

    input_locater = page.get_by_placeholder('What are you looking for?')

    search = "dev"
    input_locater.click()
    input_locater.fill(search)
    page.keyboard.press("Enter")
    page.wait_for_timeout(1_500)
    print(f"[*] Applied search filter: '{search}'")

    panel_trigger = page.locator("button", has_text="Edit Filters").or_(
        page.locator("button", has_text="Add Filters")
    ).first
    panel_trigger.wait_for(state="visible", timeout=15_000)
    panel_trigger.click()
    page.wait_for_timeout(1_500)
    shot(page, "02_filter_panel_open", debug)

    # Posted Within → Last 24 Hours
    print("[*] Setting 'Posted Within'...")
    select_in_section(page, "Posted Within",
        "Last 24 Hrs (Fresh Roles)", "Last 24h", "Past 24 Hours", "24 Hours",
        "Today", "Past Day", "1 Day", "Last Day",
    )
    if debug:
        debug_region(page, "Posted Within")
    shot(page, "03_posted_within", debug)

    # Role Type → Internships + Full Time
    print("[*] Setting 'Role Type'...")
    select_in_section(page, "Role Type",
        "Internships", "Internship", "Intern",
    )
    select_in_section(page, "Role Type",
        "Full Time", "Full-Time", "Full time", "Fulltime",
    )
    if debug:
        debug_region(page, "Role Type")
    shot(page, "04_role_type", debug)

    # Work Arrangement → Remote Only
    print("[*] Setting 'Work Arrangement'...")
    select_in_section(page, "Work Arrangement",
        "Remote Only", "Remote", "Fully Remote", "100% Remote",
    )
    if debug:
        debug_region(page, "Work Arrangement")
    shot(page, "05_work_arrangement", debug)

    # Save Filters
    print("[*] Saving filters...")
    save_btn = page.locator("button span span", has_text="Save Filters").first
    if save_btn.count() == 0:
        save_btn = page.get_by_text("Save Filters").first
    if save_btn.count() > 0:
        save_btn.click()
        print("  [+] Clicked 'Save Filters'")
    else:
        # Close via X button (first button in the dialog)
        page.locator("[role='dialog'] button").first.click()
        print("  [+] Closed panel via X button")

    page.wait_for_timeout(3_000)
    shot(page, "06_results_loaded", debug)
    print("[*] Filters applied.")

# ── Job card parser ────────────────────────────────────────────────────────────
# Real card structure (from actual HTML):
#
# <div role="link" class="cursor-pointer">
#   <div class="...bg-layer!...">           ← card wrapper
#     <!-- header row -->
#     <div class="flex items-center gap-3">
#       <div style="background-image: url(logo)">    ← company logo
#       <p class="...text-gray-100">Twilio</p>       ← company name
#     </div>
#     <!-- title + location -->
#     <p class="...text-white">Software Engineer Intern</p>
#     <p class="...text-gray-100">No Location Provided</p>
#     <!-- footer -->
#     <p class="...text-green-100">Today</p>         ← date (green)
#   </div>
# </div>

def parse_cards(page: Page) -> list[dict]:
    """Parse job cards using the real DOM structure."""
    # Cards are div[role="link"] wrappers
    cards = page.locator("div[role='link']").all()
    print(f"[*] Found {len(cards)} job cards")
    jobs = []

    for card in cards:
        try:
            # Company name: first gray-100 <p> in the card header
            company_els = card.locator("p.text-gray-100, p[class*='text-gray-100']").all()
            company = company_els[0].inner_text().strip() if company_els else ""

            # Job title: white <p> — skip single-char initials used as company logo fallback
            # (cards without a logo image render the company's first letter in text-white)
            title = ""
            for el in card.locator("p.text-white, p[class*='text-white']").all():
                t = el.inner_text().strip()
                if len(t) > 1:
                    title = t
                    break

            # Location: second gray-100 <p> (inside the location sub-div)
            location = company_els[1].inner_text().strip() if len(company_els) > 1 else "No Location Provided"

            # Date: the green <p>
            date_el = card.locator("p.text-green-100, p[class*='text-green-100']").first
            date_str = date_el.inner_text().strip() if date_el.count() > 0 else ""

            # Link: the card itself is role="link" — try to find an <a> or data attribute
            link = ""
            a_el = card.locator("a[href]").first
            if a_el.count() > 0:
                href = a_el.get_attribute("href") or ""
                link = ("https://app.joinrunway.io" + href) if href.startswith("/") else href

            if not title and not company:
                continue  # skip empty/skeleton rows

            jobs.append({
                "company":     company,
                "title":       title,
                "location":    location,
                "date_posted": date_str,
                "link":        link,
            })
        except Exception as e:
            print(f"  [warn] Card parse error: {e}")

    return jobs


def scroll_and_collect(page: Page, debug: bool) -> list[dict]:
    """Scroll to lazy-load all cards, then parse."""
    last_count = 0
    for i in range(40):
        page.keyboard.press("End")
        page.wait_for_timeout(1_100)
        count = page.locator("div[role='link']").count()
        if count == last_count and i >= 4:
            print(f"  [scroll] Stable at {count} cards after {i+1} passes.")
            break
        last_count = count
    shot(page, "07_all_scrolled", debug)
    return parse_cards(page)

# ── Post-filter (safety net) ───────────────────────────────────────────────────
# The UI already filtered to Remote + 24h, but we enforce it in case filters
# didn't fully apply. "No Location Provided" is KEPT — the Work Arrangement
# filter already ensured those are remote roles.

REMOTE_KW = {"remote", "no location provided", "work from home", "wfh",
             "anywhere", "distributed", "virtual", "worldwide"}
ONSITE_KW = {"onsite", "on-site", "on site", "in-office", "in office",
             "hybrid", "relocation"}

def location_ok(location: str) -> bool:
    loc = location.lower().strip()
    # "No Location Provided" → treat as remote (already filtered by Work Arrangement)
    if not loc or "no location" in loc:
        return True
    # Has a remote keyword and no onsite keyword
    has_remote = any(k in loc for k in REMOTE_KW)
    has_onsite = any(k in loc for k in ONSITE_KW)
    return has_remote and not has_onsite

# ── Main ───────────────────────────────────────────────────────────────────────

def scrape(headless: bool = True, debug: bool = False, skip_filters: bool = False) -> list[dict]:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1440, "height": 900},
        )
        page = context.new_page()

        print(f"[*] Loading {BASE_URL}")
        page.goto(BASE_URL, wait_until="load", timeout=60_000)
        page.wait_for_timeout(2_000)
        shot(page, "01_initial_load", debug)

        if not skip_filters:
            apply_filters(page, debug)

        raw_jobs = scroll_and_collect(page, debug)
        print(f"[*] {len(raw_jobs)} raw cards parsed")
        browser.close()

    if skip_filters:
        # No filter applied — return everything for inspection
        return raw_jobs

    # Post-filter safety net: keep only remote + last 24h
    filtered = []
    for job in raw_jobs:
        if location_ok(job["location"]) and is_within_24h(job["date_posted"]):
            filtered.append(job)

    # De-duplicate by (company, title)
    seen, unique = set(), []
    for job in filtered:
        key = (job["company"].lower(), job["title"].lower())
        if key not in seen:
            seen.add(key)
            unique.append(job)

    return unique

# ── Output ─────────────────────────────────────────────────────────────────────

def print_results(jobs: list[dict]):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    div = "=" * 68
    print(f"\n{div}")
    print(f"  RUNWAY - Remote Jobs Posted in Last 24h  |  {now_str}")
    print(div)
    if not jobs:
        print("\n  No matching jobs found.")
        print("\n  Troubleshooting tips:")
        print("    • Run with --debug to save step-by-step screenshots")
        print("    • Run with --no-headless to watch the browser live")
        print("    • Run with --no-filter to skip filters and see all cards\n")
    for i, job in enumerate(jobs, 1):
        print(f"\n  [{i}]  {job.get('title') or '(no title)'}")
        print(f"       Company   : {job.get('company') or 'N/A'}")
        print(f"       Location  : {job.get('location') or 'N/A'}")
        print(f"       Posted    : {job.get('date_posted') or 'N/A'}")
        if job.get("link"):
            print(f"       Link      : {job['link']}")
    print(f"\n{div}")
    print(f"  Total: {len(jobs)} remote job(s) posted in the last 24 hours.")
    print(f"{div}\n")


def save_results(jobs: list[dict], path: str):
    with open(path, "w") as f:
        json.dump(jobs, f, indent=2, default=str)
    print(f"[+] Saved {len(jobs)} jobs -> {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Scrape Runway.io for remote internship/FT jobs posted in last 24h."
    )
    parser.add_argument("--no-headless", action="store_true",
                        help="Show the browser window.")
    parser.add_argument("--debug", action="store_true",
                        help=f"Save step-by-step screenshots to {SCREENSHOT_DIR}/")
    parser.add_argument("--no-filter", action="store_true",
                        help="Skip applying filters (useful to verify card parsing works).")
    parser.add_argument("--output", default="runway_remote_jobs.json",
                        help="Output JSON file (default: runway_remote_jobs.json).")
    args = parser.parse_args()

    jobs = scrape(
        headless=not args.no_headless,
        debug=args.debug,
        skip_filters=args.no_filter,
    )
    print_results(jobs)
    if jobs:
        save_results(jobs, args.output)
