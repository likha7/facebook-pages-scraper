# Facebook Pages Scraper

Scrapes public Facebook page info without login, cookies, or API keys — using `curl_cffi` to bypass TLS fingerprinting.

## What It Scrapes

- Name, category, description
- Likes count, talking about count
- Phone number
- Website, email, address
- Profile picture URL
- Page ID, username

## How It Works

Standard Python `requests` gets blocked by Facebook because of TLS fingerprinting — Facebook detects the non-browser TLS signature before any data is exchanged. `curl_cffi` impersonates Chrome's exact TLS fingerprint, making requests indistinguishable from a real browser. The scraper fetches `facebook.com/{page}/about` and extracts structured data from the embedded JSON and Open Graph meta tags.

## Installation

```bash
pip install curl_cffi beautifulsoup4
```

## Usage

### Web UI

```bash
cd src
python3 server.py
# open Chrome → localhost:8000
```

### Command Line

```bash
python3 src/scraper.py McDonalds
python3 src/scraper.py McDonalds nasa instagram cocacola
```

## Output

| File | Description |
|------|-------------|
| `output.json` | Full data for all scraped pages |
| `output.csv` | One row per page |

## File Structure

```
facebook-pages-scraper/
  src/
    scraper.py    ← scrapes pages, saves output
    server.py     ← local server for the web UI
    ui.html       ← web interface at localhost:8000
  README.md
  .gitignore
```