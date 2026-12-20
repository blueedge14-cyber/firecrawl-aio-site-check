#!/usr/bin/env python3
"""aio_check.py - AI-search (AIO / GEO) readiness checker powered by Firecrawl.

Given a URL, this tool uses the Firecrawl API to fetch the page, its
robots.txt, its llms.txt and its sitemap.xml, then checks the things that
decide whether AI search engines (ChatGPT, Perplexity, Claude, Google AI
Overviews, Copilot) can find, read and cite the site:

  1. Page is reachable and returns HTTP 200
  2. <title> and meta description are present and reasonably sized
  3. Exactly one H1, and a sane heading outline
  4. JSON-LD structured data is present (Organization / WebSite / Article ...)
  5. robots.txt does not block the major AI search crawlers
  6. llms.txt exists
  7. sitemap.xml exists and lists the checked URL
  8. The page has enough real text, and uses question-style headings
     (the format AI engines quote most often)

It prints a Markdown report with a 0-100 score and a per-check breakdown.

Usage:
    export FIRECRAWL_API_KEY="fc-..."   # free key: https://www.firecrawl.dev
    python3 aio_check.py https://example.com/ --out report.md

    python3 aio_check.py --self-test    # offline demo with bundled fixtures

No third-party packages are required (Python 3.9+ standard library only).
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse

API_BASE = "https://api.firecrawl.dev/v2"

# Crawlers used by AI search / answer engines (retrieval, not just training).
AI_SEARCH_BOTS = [
    "GPTBot",           # OpenAI (ChatGPT search + training controls)
    "OAI-SearchBot",    # OpenAI search crawler
    "ChatGPT-User",     # ChatGPT browsing on behalf of a user
    "ClaudeBot",        # Anthropic (Claude search + training controls)
    "PerplexityBot",    # Perplexity index crawler
    "Perplexity-User",  # Perplexity browsing on behalf of a user
    "Google-Extended",  # Google AI training / grounding control token
    "Applebot-Extended",  # Apple Intelligence control token
    "CCBot",            # Common Crawl (feeds many AI datasets)
    "Meta-ExternalAgent",  # Meta AI crawler
]

GOOD_JSONLD_TYPES = {
    "Organization", "WebSite", "WebPage", "Article", "BlogPosting",
    "NewsArticle", "FAQPage", "HowTo", "Recipe", "Product",
    "LocalBusiness", "BreadcrumbList",
}


# ---------------------------------------------------------------- Firecrawl

class FirecrawlClient:
    def __init__(self, api_key):
        self.api_key = api_key

    def scrape(self, url):
        """Return Firecrawl's scrape payload (dict) for one URL."""
        body = json.dumps({
            "url": url,
            "formats": ["markdown"],
            "onlyMainContent": False,
        }).encode()
        req = urllib.request.Request(
            API_BASE + "/scrape", data=body, method="POST")
        req.add_header("Authorization", "Bearer " + self.api_key)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload = json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"Firecrawl scrape failed for {url}: "
                               f"HTTP {e.code} {detail}")
        if not payload.get("success"):
            raise RuntimeError(f"Firecrawl scrape failed for {url}: {payload}")
        return payload.get("data") or {}


# ---------------------------------------------------------------- robots.txt

def parse_robots(text):
    """Parse robots.txt into {user_agent_lower: [(directive, path), ...]}."""
    groups = {}
    current = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            current = [value.lower()]
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow") and current:
            for agent in current:
                groups.setdefault(agent, []).append((key, value))
    return groups


def bot_access(groups, bot):
    """Return 'allowed', 'blocked' or 'partial' for one crawler."""
    rules = groups.get(bot.lower())
    if rules is None:
        rules = groups.get("*", [])
    blocked = any(d == "disallow" and p == "/" for d, p in rules)
    partial = any(d == "disallow" and p not in ("", "/") for d, p in rules)
    if blocked:
        return "blocked"
    if partial:
        return "partial"
    return "allowed"


# ---------------------------------------------------------------- checks

def run_checks(page_url, page, robots_text, llms_text, sitemap_text):
    """Return (score, [(name, status, points, max_points, detail), ...])."""
    checks = []
    meta = (page or {}).get("metadata") or {}
    markdown = (page or {}).get("markdown") or ""

    # 1. Reachability
    status = meta.get("statusCode")
    ok = status == 200
    checks.append(("Page reachable (HTTP 200)", "pass" if ok else "fail",
                   10 if ok else 0, 10, f"statusCode = {status}"))

    # 2. Title
    title = (meta.get("title") or "").strip()
    ok = 10 <= len(title) <= 70
    checks.append(("Title tag (10-70 chars)", "pass" if ok else "warn",
                   10 if ok else (5 if title else 0), 10,
                   f"{len(title)} chars: {title!r}"))

    # 3. Meta description
    desc = (meta.get("description") or "").strip()
    ok = 50 <= len(desc) <= 170
    checks.append(("Meta description (50-170 chars)", "pass" if ok else "warn",
                   5 if ok else (3 if desc else 0), 5,
                   f"{len(desc)} chars"))

    # 4. Headings: exactly one H1
    headings = meta.get("headings") or []
    if not headings:  # fall back to markdown
        headings = [{"level": len(m.group(1)), "text": m.group(2).strip()}
                    for m in re.finditer(r"^(#{1,6})\s+(.+)$", markdown, re.M)]
    h1s = [h for h in headings if h.get("level") == 1]
    ok = len(h1s) == 1
    checks.append(("Exactly one H1", "pass" if ok else "warn",
                   5 if ok else 2, 5, f"{len(h1s)} H1 heading(s)"))

    # 5. JSON-LD structured data
    types = set()
    for block in meta.get("jsonLd") or []:
        t = block.get("@type")
        if isinstance(t, list):
            types.update(t)
        elif t:
            types.add(t)
    good = types & GOOD_JSONLD_TYPES
    ok = len(good) >= 1
    checks.append(("JSON-LD structured data", "pass" if ok else "fail",
                   15 if ok else 0, 15,
                   "found: " + (", ".join(sorted(types)) if types else "none")))

    # 6. robots.txt vs AI search crawlers
    if robots_text is None:
        checks.append(("robots.txt AI-crawler access", "warn", 8, 20,
                       "robots.txt not found (no rules = everything allowed, "
                       "but nothing is explicitly welcomed either)"))
    else:
        groups = parse_robots(robots_text)
        blocked = [b for b in AI_SEARCH_BOTS
                   if bot_access(groups, b) == "blocked"]
        partial = [b for b in AI_SEARCH_BOTS
                   if bot_access(groups, b) == "partial"]
        if not blocked and not partial:
            checks.append(("robots.txt AI-crawler access", "pass", 20, 20,
                           "all major AI search crawlers allowed"))
        elif not blocked:
            checks.append(("robots.txt AI-crawler access", "warn", 12, 20,
                           "partially restricted: " + ", ".join(partial)))
        else:
            checks.append(("robots.txt AI-crawler access", "fail", 0, 20,
                           "blocked: " + ", ".join(blocked)))

    # 7. llms.txt
    ok = bool(llms_text and llms_text.strip())
    checks.append(("llms.txt present", "pass" if ok else "warn",
                   10 if ok else 0, 10,
                   "found" if ok else "missing (low weight today, cheap to add)"))

    # 8. sitemap.xml lists the URL
    if sitemap_text:
        count = sitemap_text.count("<loc>")
        listed = page_url.rstrip("/") in sitemap_text
        pts = 10 if listed else 6
        checks.append(("sitemap.xml present", "pass", pts, 10,
                       f"{count} URL(s) listed; checked URL "
                       f"{'is' if listed else 'is NOT'} among them"))
    else:
        checks.append(("sitemap.xml present", "fail", 0, 10, "missing"))

    # 9. Content depth + question-style headings
    words = len(markdown.split())
    q_heads = [h for h in headings if h.get("text", "").rstrip().endswith("?")]
    pts = (9 if words >= 300 else 5 if words >= 120 else 0) + \
          (6 if q_heads else 0)
    checks.append(("Content depth & question headings",
                   "pass" if pts >= 12 else "warn", pts, 15,
                   f"~{words} words of main text; "
                   f"{len(q_heads)} question-style heading(s)"))

    score = sum(c[2] for c in checks)
    return score, checks


def render_report(page_url, score, checks):
    lines = [f"# AIO readiness report - {page_url}", "",
             f"**Score: {score} / 100**", "",
             "| Check | Result | Points | Detail |",
             "|---|---|---|---|"]
    for name, status, pts, max_pts, detail in checks:
        mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[status]
        lines.append(f"| {name} | {mark} | {pts}/{max_pts} | {detail} |")
    lines += ["", "_Generated by aio_check.py (Firecrawl + stdlib only)._"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- main

def origin_of(url):
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="?", help="Page URL to check")
    ap.add_argument("--out", help="Write the report to this file too")
    ap.add_argument("--self-test", action="store_true",
                    help="Run offline against bundled example fixtures")
    args = ap.parse_args(argv)

    if args.self_test:
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "examples")
        with open(os.path.join(here, "sample_scrape.json")) as fh:
            page = json.load(fh)["data"]
        texts = {}
        for name in ("robots", "llms", "sitemap"):
            with open(os.path.join(here, f"sample_{name}.txt")) as fh:
                texts[name] = fh.read()
        url = page["metadata"]["sourceURL"]
        score, checks = run_checks(url, page, texts["robots"],
                                   texts["llms"], texts["sitemap"])
        print(render_report(url, score, checks))
        return 0

    if not args.url:
        ap.error("a URL is required (or use --self-test)")
    api_key = os.environ.get("FIRECRAWL_API_KEY")
    if not api_key:
        print("ERROR: set FIRECRAWL_API_KEY first "
              "(free key: https://www.firecrawl.dev)", file=sys.stderr)
        return 2

    client = FirecrawlClient(api_key)
    origin = origin_of(args.url)

    def fetch_text(url):
        try:
            data = client.scrape(url)
            return data.get("markdown") or ""
        except RuntimeError:
            return None

    page = client.scrape(args.url)
    robots = fetch_text(origin + "/robots.txt")
    llms = fetch_text(origin + "/llms.txt")
    sitemap = fetch_text(origin + "/sitemap.xml")

    score, checks = run_checks(args.url, page, robots, llms, sitemap)
    report = render_report(args.url, score, checks)
    print(report)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
