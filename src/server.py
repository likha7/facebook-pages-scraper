from http.server import HTTPServer, BaseHTTPRequestHandler
from curl_cffi import requests
from bs4 import BeautifulSoup
import json
import re

def normalize_url(page_input):
    page_input = page_input.strip().rstrip('/')
    if page_input.startswith("http"):
        return page_input
    if "facebook.com/" in page_input:
        return f"https://www.{page_input}"
    return f"https://www.facebook.com/{page_input}"

def parse_number(text):
    return re.sub(r'[^\d]', '', text) if text else ""

def get_meta(soup, prop):
    tag = soup.find("meta", property=prop) or soup.find("meta", attrs={"name": prop})
    return tag["content"].strip() if tag and tag.get("content") else ""

def parse_og_description(og_desc):
    if not og_desc:
        return "", "", ""
    og_desc = (og_desc
               .replace("&#039;", "'").replace("&amp;", "&")
               .replace("&#xb7;", "·").replace("&quot;", '"'))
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

def scrape_page(page_input):
    base_url  = normalize_url(page_input)
    about_url = base_url.rstrip('/') + "/about"

    result = {
        "page_id": "", "username": "", "name": "", "category": "",
        "description": "", "likes": "", "talking_about": "",
        "phone": "", "website": "", "address": "", "email": "",
        "profile_pic": "", "url": base_url,
    }

    try:
        r = requests.get(about_url, impersonate="chrome", timeout=20)
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}"

        text = r.text
        soup = BeautifulSoup(text, "html.parser")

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

        al_url = get_meta(soup, "al:android:url")
        if al_url:
            m = re.search(r'fb://profile/(\d+)', al_url)
            if m:
                result["page_id"] = m.group(1)

        # phone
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


class Handler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass

    def send_cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_cors()
        self.end_headers()

    def do_GET(self):
        if self.path in ('/', '/index.html'):
            try:
                with open('ui.html', 'rb') as f:
                    content = f.read()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', len(content))
                self.send_cors()
                self.end_headers()
                self.wfile.write(content)
            except FileNotFoundError:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b'ui.html not found')
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path != '/scrape':
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get('Content-Length', 0))
        body   = json.loads(self.rfile.read(length))
        page   = body.get('page', '').strip()
        result = {"error": None, "data": None}
        if not page:
            result["error"] = "Please enter a Facebook page URL or username."
        else:
            print(f"-> {page}")
            data, error = scrape_page(page)
            if error:
                result["error"] = error
            else:
                result["data"] = data
                print(f"OK {data['name']} -- {data['likes']} likes -- {data['phone']}")
        body_bytes = json.dumps(result).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', len(body_bytes))
        self.send_cors()
        self.end_headers()
        self.wfile.write(body_bytes)


if __name__ == "__main__":
    port = 8000
    print("=" * 50)
    print("  Facebook Pages Scraper -- Server")
    print("=" * 50)
    print(f"\n  Running at http://localhost:{port}")
    print("  Open Chrome and go to that URL")
    print("  Press Ctrl+C to stop\n")
    HTTPServer(('', port), Handler).serve_forever()
