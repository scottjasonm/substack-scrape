"""Substack article scraper for paid subscriptions."""

import argparse
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml
from bs4 import BeautifulSoup


def load_config(config_path: str = "config.yaml") -> dict:
    with open(config_path, "r") as f:
        return yaml.safe_load(f)


def build_session(substack_sid: str) -> requests.Session:
    session = requests.Session()
    session.cookies.set("substack.sid", substack_sid, domain=".substack.com")
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json",
    })
    return session


def get_base_url(author: str) -> str:
    """Return base URL for an author. Supports subdomains and custom domains."""
    if "." in author:
        return f"https://{author}"
    return f"https://{author}.substack.com"


def fetch_posts(session: requests.Session, base_url: str, limit: int = 0) -> list[dict]:
    """Fetch all posts from a Substack publication via the API.

    Args:
        session: Authenticated requests session.
        base_url: Base URL of the Substack publication.
        limit: Maximum number of posts to fetch. 0 means fetch all.
    """
    posts = []
    offset = 0
    page_size = 20

    while True:
        url = f"{base_url}/api/v1/posts?offset={offset}&limit={page_size}"
        resp = session.get(url)
        resp.raise_for_status()
        batch = resp.json()

        if not batch:
            break

        posts.extend(batch)

        if limit and len(posts) >= limit:
            posts = posts[:limit]
            break

        offset += page_size
        time.sleep(10.5)  # be polite

    return posts


def fetch_post_html(session: requests.Session, base_url: str, slug: str) -> str | None:
    """Fetch the full HTML body of a single post."""
    url = f"{base_url}/api/v1/posts/{slug}"
    resp = session.get(url)
    if resp.status_code == 403:
        print(f"    [SKIP] No access to post (may need active subscription): {slug}")
        return None
    resp.raise_for_status()
    data = resp.json()
    return data.get("body_html")


def sanitize_filename(name: str) -> str:
    """Create a filesystem-safe filename."""
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    name = re.sub(r"\s+", "_", name.strip())
    return name[:200]


def wrap_html(title: str, author: str, date: str, url: str, body_html: str) -> str:
    """Wrap article body HTML in a full HTML document with metadata."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        body {{
            font-family: Georgia, 'Times New Roman', serif;
            max-width: 700px;
            margin: 40px auto;
            padding: 0 20px;
            line-height: 1.7;
            color: #333;
        }}
        .metadata {{
            color: #666;
            font-size: 0.9em;
            margin-bottom: 2em;
            border-bottom: 1px solid #eee;
            padding-bottom: 1em;
        }}
        img {{ max-width: 100%; height: auto; }}
        blockquote {{
            border-left: 3px solid #ccc;
            margin-left: 0;
            padding-left: 1em;
            color: #555;
        }}
    </style>
</head>
<body>
    <h1>{title}</h1>
    <div class="metadata">
        <p><strong>Author:</strong> {author}</p>
        <p><strong>Date:</strong> {date}</p>
        <p><strong>Original:</strong> <a href="{url}">{url}</a></p>
    </div>
    <article>
        {body_html}
    </article>
</body>
</html>"""


def scrape_author(session: requests.Session, author: str, output_dir: str, limit: int = 0):
    """Scrape all accessible posts from one author."""
    base_url = get_base_url(author)
    author_dir = Path(output_dir) / sanitize_filename(author)
    author_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n[{author}] Fetching post list from {base_url}...")
    posts = fetch_posts(session, base_url, limit=limit)
    print(f"[{author}] Found {len(posts)} posts")

    saved = 0
    skipped = 0
    for i, post in enumerate(posts, 1):
        title = post.get("title", "Untitled")
        slug = post.get("slug", "")
        date = post.get("post_date", "")[:10]
        canonical_url = post.get("canonical_url", f"{base_url}/p/{slug}")

        filename = f"{date}_{sanitize_filename(title)}.html"
        filepath = author_dir / filename

        if filepath.exists():
            skipped += 1
            continue

        print(f"  [{i}/{len(posts)}] {title}")

        # The post list API often includes body_html for free posts
        body_html = post.get("body_html")
        if not body_html:
            body_html = fetch_post_html(session, base_url, slug)
            time.sleep(0.3)

        if not body_html:
            skipped += 1
            continue

        full_html = wrap_html(
            title=title,
            author=author,
            date=date,
            url=canonical_url,
            body_html=body_html,
        )

        filepath.write_text(full_html, encoding="utf-8")
        saved += 1

    print(f"[{author}] Done: {saved} saved, {skipped} skipped")


def main():
    parser = argparse.ArgumentParser(description="Scrape Substack articles from paid subscriptions")
    parser.add_argument("-c", "--config", default="config.yaml", help="Path to config file")
    parser.add_argument("-l", "--limit", type=int, default=0, help="Max posts per author (0 = all)")
    args = parser.parse_args()

    config = load_config(args.config)

    sid = config.get("substack_sid", "")
    if not sid or sid == "YOUR_SESSION_COOKIE_HERE":
        print("ERROR: Set your substack.sid cookie in config.yaml")
        print("  1. Log into substack.com in your browser")
        print("  2. Open DevTools (F12) -> Application -> Cookies -> substack.com")
        print("  3. Copy the value of 'substack.sid' into config.yaml")
        return

    authors = config.get("authors", [])
    if not authors:
        print("ERROR: No authors configured in config.yaml")
        return

    output_dir = config.get("output_dir", "output")
    session = build_session(sid)

    print(f"Scraping {len(authors)} author(s)...")
    for author in authors:
        try:
            scrape_author(session, author, output_dir, limit=args.limit)
        except requests.HTTPError as e:
            print(f"[{author}] HTTP error: {e}")
        except Exception as e:
            print(f"[{author}] Error: {e}")

    print("\nDone!")


if __name__ == "__main__":
    main()
