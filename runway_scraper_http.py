#!/usr/bin/env python3
"""
Runway.io Job Scraper — HTTP edition (no Chromium / no Playwright).

This is a browser-free replica of runwayjobscraper.py. Instead of driving a
headless Chromium instance to render the SPA at https://app.joinrunway.io/explore,
it talks to the backend JSON the page fetches and applies the exact same
"remote + posted in the last 24h" logic, de-duplication, and output format.

Why a different fetch strategy?
  The /explore page is a client-rendered single-page app. Without a browser the
  only way to get data is the JSON API the app calls. This script:
    1. Pulls the page HTML and extracts an embedded Next.js __NEXT_DATA__ blob
       if present.
    2. Falls back to a list of candidate JSON endpoints (override with --api-url).
    3. Walks whatever JSON it receives and pulls out job-shaped records,
       regardless of the exact field names the API uses.

Requirements:
    pip install requests          # no playwright, no browser binary

Usage:
    python runway_scraper_http.py
    python runway_scraper_http.py --output jobs.json
    python runway_scraper_http.py --api-url https://app.joinrunway.io/api/<endpoint>
    python runway_scraper_http.py --no-filter        # keep everything (debugging)
    python runway_scraper_http.py --self-test        # offline pipeline test
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone

import requests

BASE_URL = "https://app.joinrunway.io/explore"

# Candidate JSON endpoints tried in order when --api-url is not supplied.
# The real endpoint must be confirmed against the live site (browser devtools →
# Network tab). Override with --api-url once known.
CANDIDATE_ENDPOINTS = [
    "https://app.joinrunway.io/api/jobs",
    "https://app.joinrunway.io/api/explore",
    "https://app.joinrunway.io/api/roles",
    "https://api.joinrunway.io/jobs",
    "https://api.joinrunway.io/explore",
]

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

# ── Date helpers (identical logic to the Playwright version) ────────────────────

def parse_relative_date(s: str):
    now = datetime.now(timezone.utc)
    s = (s or "").strip().lower()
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
    # ISO-8601 timestamps from a JSON API (e.g. "2026-06-15T04:00:00Z")
    iso = s.replace("z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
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
        # Unknown date → keep it (same behaviour as the original).
        return True
    return posted >= datetime.now(timezone.utc) - timedelta(hours=24)


# ── Location filter (identical logic to the Playwright version) ─────────────────

REMOTE_KW = {"remote", "no location provided", "work from home", "wfh",
             "anywhere", "distributed", "virtual", "worldwide"}
ONSITE_KW = {"onsite", "on-site", "on site", "in-office", "in office",
             "hybrid", "relocation"}


def location_ok(location: str) -> bool:
    loc = (location or "").lower().strip()
    if not loc or "no location" in loc:
        return True
    has_remote = any(k in loc for k in REMOTE_KW)
    has_onsite = any(k in loc for k in ONSITE_KW)
    return has_remote and not has_onsite


# ── Schema-agnostic job extraction ─────────────────────────────────────────────
# The API field names are unknown from this environment, so map a range of common
# aliases onto the canonical schema used by the rest of the pipeline.

_COMPANY_KEYS  = ("company", "companyname", "company_name", "organization", "org", "employer")
_TITLE_KEYS    = ("title", "role", "jobtitle", "job_title", "position", "name")
_LOCATION_KEYS = ("location", "locationname", "location_name", "city", "place")
_DATE_KEYS     = ("date_posted", "dateposted", "postedat", "posted_at", "createdat",
                  "created_at", "posted", "publishedat", "published_at")
_LINK_KEYS     = ("link", "url", "applyurl", "apply_url", "applicationurl",
                  "application_url", "joburl", "job_url", "permalink", "slug")


def _first(d: dict, keys) -> str:
    lower = {k.lower(): v for k, v in d.items()}
    for k in keys:
        v = lower.get(k)
        if isinstance(v, dict):
            # Nested object like {"name": "Twilio"} → take a sensible inner value.
            v = v.get("name") or v.get("title") or v.get("label")
        if v not in (None, ""):
            return str(v).strip()
    return ""


def looks_like_job(d: dict) -> bool:
    if not isinstance(d, dict):
        return False
    has_title = bool(_first(d, _TITLE_KEYS))
    has_company = bool(_first(d, _COMPANY_KEYS))
    return has_title and has_company


def normalize_job(raw: dict) -> dict:
    link = _first(raw, _LINK_KEYS)
    if link.startswith("/"):
        link = "https://app.joinrunway.io" + link
    return {
        "company":     _first(raw, _COMPANY_KEYS),
        "title":       _first(raw, _TITLE_KEYS),
        "location":    _first(raw, _LOCATION_KEYS) or "No Location Provided",
        "date_posted": _first(raw, _DATE_KEYS),
        "link":        link,
    }


def find_job_records(obj) -> list:
    """Recursively search any JSON structure for the largest list of job-shaped dicts."""
    best: list = []

    def walk(node):
        nonlocal best
        if isinstance(node, list):
            jobs = [x for x in node if looks_like_job(x)]
            if len(jobs) > len(best):
                best = jobs
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)

    walk(obj)
    return best


def extract_next_data(html: str):
    """Pull the embedded Next.js __NEXT_DATA__ JSON blob from page HTML, if present."""
    m = re.search(
        r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        html, re.DOTALL,
    )
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


# ── HTTP fetch orchestration ───────────────────────────────────────────────────

def fetch_raw_jobs(session: requests.Session, api_url: str | None) -> list:
    """Return a list of raw job dicts pulled from the site's JSON, or []."""
    endpoints = [api_url] if api_url else CANDIDATE_ENDPOINTS

    # 1. Direct JSON endpoints.
    for url in endpoints:
        try:
            r = session.get(url, headers=BROWSER_HEADERS, timeout=30)
        except requests.RequestException as e:
            print(f"  [-] {url} -> {type(e).__name__}: {e}")
            continue
        if r.status_code != 200:
            print(f"  [-] {url} -> HTTP {r.status_code}")
            continue
        try:
            payload = r.json()
        except ValueError:
            print(f"  [-] {url} -> not JSON")
            continue
        jobs = find_job_records(payload)
        if jobs:
            print(f"  [+] {len(jobs)} records from {url}")
            return jobs

    # 2. Fall back to scraping an embedded __NEXT_DATA__ blob from the page HTML.
    try:
        r = session.get(BASE_URL, headers=BROWSER_HEADERS, timeout=30)
        if r.status_code == 200:
            data = extract_next_data(r.text)
            if data:
                jobs = find_job_records(data)
                if jobs:
                    print(f"  [+] {len(jobs)} records from embedded __NEXT_DATA__")
                    return jobs
        else:
            print(f"  [-] {BASE_URL} -> HTTP {r.status_code}: {r.text[:120]!r}")
    except requests.RequestException as e:
        print(f"  [-] {BASE_URL} -> {type(e).__name__}: {e}")

    return []


def scrape(api_url: str | None = None, skip_filters: bool = False) -> list:
    print(f"[*] Fetching jobs from Runway (HTTP, no browser)...")
    session = requests.Session()
    raw = fetch_raw_jobs(session, api_url)
    jobs = [normalize_job(j) for j in raw]
    jobs = [j for j in jobs if j["title"] or j["company"]]
    print(f"[*] {len(jobs)} raw job(s) parsed")

    if skip_filters:
        return jobs

    filtered = [j for j in jobs if location_ok(j["location"]) and is_within_24h(j["date_posted"])]

    seen, unique = set(), []
    for job in filtered:
        key = (job["company"].lower(), job["title"].lower())
        if key not in seen:
            seen.add(key)
            unique.append(job)
    return unique


# ── Output (identical format to the Playwright version) ─────────────────────────

def print_results(jobs: list):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    div = "=" * 68
    print(f"\n{div}")
    print(f"  RUNWAY - Remote Jobs Posted in Last 24h  |  {now_str}")
    print(div)
    if not jobs:
        print("\n  No matching jobs found.")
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


def save_results(jobs: list, path: str):
    with open(path, "w") as f:
        json.dump(jobs, f, indent=2, default=str)
    print(f"[+] Saved {len(jobs)} jobs -> {path}")


# ── Offline self-test (no network) ──────────────────────────────────────────────

def self_test() -> int:
    """Exercise the parsing/filter/dedup pipeline against a synthetic API payload."""
    now = datetime.now(timezone.utc)
    fresh = now.isoformat()
    old = (now - timedelta(days=3)).isoformat()

    # A deliberately messy, nested payload using varied field names.
    payload = {
        "props": {"pageProps": {"data": {"results": [
            {"companyName": "Twilio", "role": "Software Engineer Intern",
             "locationName": "Remote", "postedAt": fresh, "slug": "/jobs/twilio-swe"},
            {"company": {"name": "Acme"}, "title": "Backend Engineer",
             "location": "No Location Provided", "createdAt": fresh,
             "applyUrl": "https://acme.example/apply"},
            {"company": "OnSiteCo", "title": "Janitor",
             "location": "New York, NY (Onsite)", "posted": fresh},          # dropped: onsite
            {"company": "StaleCorp", "title": "Old Role",
             "location": "Remote", "postedAt": old},                          # dropped: >24h
            {"company": "Twilio", "title": "Software Engineer Intern",
             "location": "Remote", "postedAt": fresh},                        # dropped: dup
        ]}}}
    }

    records = find_job_records(payload)
    assert len(records) == 5, f"expected 5 job-shaped records, got {len(records)}"

    jobs = [normalize_job(r) for r in records]
    assert jobs[0]["company"] == "Twilio"
    assert jobs[0]["link"] == "https://app.joinrunway.io/jobs/twilio-swe", jobs[0]["link"]
    assert jobs[1]["company"] == "Acme", "nested company object not flattened"

    filtered = [j for j in jobs if location_ok(j["location"]) and is_within_24h(j["date_posted"])]
    seen, unique = set(), []
    for j in filtered:
        k = (j["company"].lower(), j["title"].lower())
        if k not in seen:
            seen.add(k)
            unique.append(j)

    titles = sorted(j["title"] for j in unique)
    assert titles == ["Backend Engineer", "Software Engineer Intern"], titles

    # Date-helper spot checks.
    assert is_within_24h("Today") is True
    assert is_within_24h("3 days ago") is False
    assert location_ok("Hybrid - Remote") is False
    assert location_ok("No Location Provided") is True

    print("[self-test] OK — extraction, normalization, 24h + remote filter, dedup all pass.")
    print_results(unique)
    return 0


# ── CLI ─────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Scrape Runway.io for remote 24h jobs over HTTP (no Chromium)."
    )
    parser.add_argument("--output", default="runway_remote_jobs.json",
                        help="Output JSON file (default: runway_remote_jobs.json).")
    parser.add_argument("--api-url", default=None,
                        help="Explicit JSON endpoint to use (overrides candidates).")
    parser.add_argument("--no-filter", action="store_true",
                        help="Skip the remote/24h filter (debugging).")
    parser.add_argument("--self-test", action="store_true",
                        help="Run the offline pipeline self-test and exit.")
    args = parser.parse_args()

    if args.self_test:
        sys.exit(self_test())

    jobs = scrape(api_url=args.api_url, skip_filters=args.no_filter)
    print_results(jobs)
    if jobs:
        save_results(jobs, args.output)
    else:
        print("[!] No jobs retrieved. If the host is blocked you'll see a 403 above;\n"
              "    add app.joinrunway.io to the network egress allowlist, and pass the\n"
              "    real JSON endpoint via --api-url (find it in browser devtools → Network).")


if __name__ == "__main__":
    main()
