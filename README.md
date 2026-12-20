# firecrawl-aio-site-check

**Is your website ready to be found and cited by AI search?**

A small, dependency-free command-line tool that uses the
[Firecrawl](https://www.firecrawl.dev) API to audit any web page for
AI-search (AIO / GEO) readiness — the things that decide whether ChatGPT,
Perplexity, Claude, Google AI Overviews and Copilot can find, read and
quote your site.

Built by [TK Select](https://github.com/blueedge14-cyber) while running
AI-search readiness audits for small-business websites.

## What it checks

Given one URL, the tool fetches four things through Firecrawl — the page
itself, `/robots.txt`, `/llms.txt` and `/sitemap.xml` — and scores them:

| # | Check | Why it matters |
|---|-------|----------------|
| 1 | Page returns HTTP 200 | Nothing else matters if the page cannot be fetched |
| 2 | Title tag, 10–70 chars | The headline AI engines attach to your page |
| 3 | Meta description, 50–170 chars | The summary shown and quoted next to your link |
| 4 | Exactly one H1 | A clear single topic per page |
| 5 | JSON-LD structured data | Machine-readable facts (Organization, Article, FAQPage, Recipe…) |
| 6 | robots.txt AI-crawler access | Whether GPTBot, ClaudeBot, PerplexityBot and 7 other AI search crawlers are blocked, partially restricted or allowed |
| 7 | llms.txt present | A cheap, emerging convention for telling LLMs what your site is |
| 8 | sitemap.xml present, URL listed | How crawlers discover the rest of your pages |
| 9 | Content depth + question-style headings | AI answers quote self-contained passages under question headings most often |

The result is a Markdown report with a 0–100 score and a per-check
breakdown you can act on.

## Requirements

- Python 3.9+ (standard library only — nothing to `pip install`)
- A Firecrawl API key — a free key from
  [firecrawl.dev](https://www.firecrawl.dev) is enough for occasional checks

## Usage

```bash
export FIRECRAWL_API_KEY="fc-..."

# Print the report to stdout
python3 aio_check.py https://your-site.example/

# ...and also save it to a file
python3 aio_check.py https://your-site.example/ --out report.md
```

## Try it offline first

No API key yet? The repository ships with a fictional example site
(`examples/`) so you can see exactly what the tool does:

```bash
python3 aio_check.py --self-test
```

Real output of the self-test:

```markdown
# AIO readiness report - https://bakery.example.com/

**Score: 96 / 100**

| Check | Result | Points | Detail |
|---|---|---|---|
| Page reachable (HTTP 200) | PASS | 10/10 | statusCode = 200 |
| Title tag (10-70 chars) | PASS | 10/10 | 44 chars: 'Hikari Bakery - Slow bread, baked at sunrise' |
| Meta description (50-170 chars) | PASS | 5/5 | 125 chars |
| Exactly one H1 | PASS | 5/5 | 1 H1 heading(s) |
| JSON-LD structured data | PASS | 15/15 | found: Bakery, BreadcrumbList |
| robots.txt AI-crawler access | PASS | 20/20 | all major AI search crawlers allowed |
| llms.txt present | PASS | 10/10 | found |
| sitemap.xml present | PASS | 10/10 | 3 URL(s) listed; checked URL is among them |
| Content depth & question headings | WARN | 11/15 | ~227 words of main text; 3 question-style heading(s) |
```

## How it works

- `aio_check.py` calls Firecrawl's `POST /v2/scrape` endpoint for the page
  and reads `metadata` (status code, title, description, headings,
  JSON-LD) plus the extracted Markdown.
- `robots.txt` is parsed into user-agent groups, and each AI search
  crawler is classified as *allowed*, *partially restricted* or
  *blocked*. A named group wins over the `*` group, matching how
  crawlers actually interpret the file.
- Everything runs locally; the only network calls are to Firecrawl and,
  through it, to the site you are checking.

## Notes and limits

- Scores are a practical checklist, not a guarantee of being cited.
  Being reachable and readable is the entry ticket; citations also
  depend on content quality and off-site mentions.
- The `llms.txt` check is deliberately low-weight: as of late 2026 the
  measured effect is small, but the file costs almost nothing to add.
- One run uses 4 Firecrawl credits (page + robots + llms + sitemap).

## Roadmap

- `--urls` batch mode for checking a whole sitemap
- A companion guide: fixing the five most common FAILs this tool reports
- Optional `/v2/search`-based check of whether the page already appears
  in web search results

## License

MIT — see [LICENSE](LICENSE).
