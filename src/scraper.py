from curl_cffi import requests
from bs4 import BeautifulSoup
import re
import json
import csv
import sys
import time

# curl_cffi impersonates Chrome's TLS fingerprint
# which is required to access Facebook without being blocked


def normalize_url(page_input):
    """Accept full URL, facebook.com/page, or just username."""
    page_input = page_input.strip().rstrip('/')
    if page_input.startswith("http"):
        return page_input
    if "facebook.com/" in page_input:
        return f"https://www.{page_input}"
    return f"https://www.facebook.com/{page_input}"


def parse_number(text):
    """Strip everything except digits."""
    return re.sub(r'[^\d]', '', text) if text else ""


def get_meta(soup, prop):
    """Get content of a meta tag by property or name."""
    tag = soup.find("meta", property=prop) or soup.find("meta", attrs={"name": prop})
    return tag["content"].strip() if tag and tag.get("content") else ""


def parse_og_description(og_desc):
    """
    Extract likes, talking_about, description from og:description.
    Format: "PageName. 28,644,340 likes · 95,381 talking about this. Bio text."
    """
    if not og_desc:
        return "", "", ""

    og_desc = (og_desc
               .replace("&#039;", "'")
               .replace("&amp;", "&")
               .replace("&#xb7;", "·")
               .replace("&quot;", '"'))

    likes = ""
    for pattern in [
        r'([\d\s,\.]+)\s*(?:people\s+like|likes)',
        r'([\d\s,\.]+)\s*Отметки',
        r'([\d\s,\.]+)\s*gefällt',
        r"([\d\s,\.]+)\s*j'aime",
        r'([\d\s,\.]+)\s*les\s+gusta',
    ]:
        m = re.search(pattern, og_desc, re.IGNORECASE)
        if m:
            likes = parse_number(m.group(1))
            break

    talking = ""
    for pattern in [
        r'([\d\s,\.]+)\s*(?:people\s+are\s+)?talking\s+about',
        r'([\d\s,\.]+)\s*Обсуждают',
        r'([\d\s,\.]+)\s*sprechen',
        r'([\d\s,\.]+)\s*en\s+parlent',
    ]:
        m = re.search(pattern, og_desc, re.IGNORECASE)
        if m:
            talking = parse_number(m.group(1))
            break

    description = ""
    parts = re.split(r'\.\s+', og_desc)
    for part in reversed(parts):
        part = part.strip()
        if len(part) > 15 and not re.match(r'^[\d\s,\.·\-]+$', part):
            description = part
            break

    return likes, talking, description


def extract_field(text, field_type):
    """
    Extract text from Facebook's JSON field structure.
    Pattern: "title":{"text":"VALUE"},"field_type":"FIELD_TYPE"
    """
    pattern = rf'"text":"([^"]+)"\}},{{"field_type":"{re.escape(field_type)}"'
    m = re.search(pattern, text)
    if m:
        return m.group(1)

    # alternate pattern for category and others
    pattern2 = rf'"field_type":"{re.escape(field_type)}"[^}}]{{0,300}}"text":"([^"]+)"'
    m = re.search(pattern2, text, re.DOTALL)
    if m:
        return m.group(1)

    return ""


def scrape_page(page_input, fetch_about=True):
    """
    Scrape a Facebook page.
    - Fetches /about URL for phone, category, website, address
    - Falls back to basic page for og: meta tags
    """
    base_url  = normalize_url(page_input)
    about_url = base_url.rstrip('/') + "/about"

    result = {
        "page_id":       "",
        "username":      "",
        "name":          "",
        "category":      "",
        "description":   "",
        "likes":         "",
        "talking_about": "",
        "phone":         "",
        "website":       "",
        "address":       "",
        "email":         "",
        "profile_pic":   "",
        "url":           base_url,
    }

    # ── fetch /about page (has phone, category, address) ──────────────────────
    try:
        r = requests.get(about_url, impersonate="chrome", timeout=20)
        if r.status_code == 200:
            text = r.text
            soup = BeautifulSoup(text, "html.parser")

            # og: meta tags — name, likes, description, profile pic
            og_title = get_meta(soup, "og:title")
            og_desc  = get_meta(soup, "og:description")
            og_url   = get_meta(soup, "og:url")
            og_image = get_meta(soup, "og:image")

            if og_title:
                result["name"] = og_title.replace("&#039;", "'").replace("&amp;", "&")

            likes, talking, description = parse_og_description(og_desc)
            result["likes"]         = likes
            result["talking_about"] = talking
            result["description"]   = description

            if og_url:
                result["username"] = og_url.rstrip('/').split('/')[-1]
                result["url"]      = og_url

            if og_image:
                result["profile_pic"] = og_image.replace("&amp;", "&")

            # page ID from android deep link
            al_url = get_meta(soup, "al:android:url")
            if al_url:
                m = re.search(r'fb://profile/(\d+)', al_url)
                if m:
                    result["page_id"] = m.group(1)

            # phone — pattern: {"text":"+1 806-445-0333"},"field_type":"profile_phone"
            phone_match = re.search(
                r'"text":"(\+?[\d\s\-\(\)]{7,20})"\}[^}]{0,50}"field_type":"profile_phone"',
                text
            )
            if phone_match:
                result["phone"] = re.sub(r'\s+', ' ', phone_match.group(1)).strip()

            # category — "text":"VALUE" comes BEFORE "field_type":"category"
            cat_match = re.search(
                r'"text":"([^"]+)"\}[^}]{0,50}"field_type":"category"',
                text
            )
            if cat_match:
                result["category"] = cat_match.group(1)

            # website — text comes BEFORE field_type:"website"
            web_match = re.search(
                r'"text":"(https?://[^"]+)"\}[^}]{0,50}"field_type":"website"',
                text
            )
            if web_match:
                result["website"] = web_match.group(1)

            # email
            email_match = re.search(
                r'"field_type":"[^"]*email[^"]*"[^}]{0,300}"text":"([^"@]+@[^"]+)"',
                text, re.DOTALL
            )
            if email_match:
                result["email"] = email_match.group(1)

            # address
            addr_match = re.search(
                r'"field_type":"[^"]*address[^"]*"[^}]{0,300}"text":"([^"]{5,200})"',
                text, re.DOTALL
            )
            if addr_match:
                result["address"] = addr_match.group(1)

    except Exception as e:
        return None, str(e)

    if not result["name"]:
        return None, "Page not found or private"

    return result, None


def scrape_multiple(pages):
    results = []

    for i, page in enumerate(pages):
        print(f"[{i+1}/{len(pages)}] {page}")
        data, error = scrape_page(page)

        if error:
            print(f"  Error: {error}")
        else:
            results.append(data)
            print(f"  Name:        {data['name']}")
            print(f"  Category:    {data['category'] or '—'}")
            print(f"  Likes:       {data['likes'] or '—'}")
            print(f"  Phone:       {data['phone'] or '—'}")
            print(f"  Website:     {data['website'] or '—'}")
            print(f"  Description: {(data['description'] or '—')[:60]}")

        time.sleep(1)

    if not results:
        print("\nNo results scraped.")
        return []

    with open("output.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    with open("output.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "name", "username", "page_id", "category",
            "likes", "talking_about", "phone", "website",
            "email", "address", "description", "profile_pic", "url"
        ])
        writer.writeheader()
        writer.writerows(results)

    print(f"\nSaved {len(results)} page(s) → output.json + output.csv")
    return results


if __name__ == "__main__":

    print("=" * 50)
    print("  Facebook Pages Scraper")
    print("=" * 50)

    if len(sys.argv) > 1:
        pages = sys.argv[1:]
        print(f"\nProcessing {len(pages)} page(s)...\n")
    else:
        print("\nEnter Facebook page URLs or usernames one per line.")
        print("Examples:  nasa   facebook.com/McDonalds   https://www.facebook.com/nasa")
        print("Press Enter twice when done.\n")
        pages = []
        while True:
            line = input().strip()
            if not line:
                break
            pages.append(line)

    if not pages:
        print("No pages provided.")
        sys.exit(1)

    scrape_multiple(pages)
