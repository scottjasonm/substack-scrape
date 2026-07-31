"""Build a PDF of the compressed FixYourPosture articles with images from originals."""

import re
from pathlib import Path
from bs4 import BeautifulSoup
from weasyprint import HTML

ARTICLES_DIR = Path("output/fixyourposture")
COMPRESSED_MD = ARTICLES_DIR / "COMPRESSED_all_articles.md"
OUTPUT_PDF = ARTICLES_DIR / "COMPRESSED_all_articles.pdf"

# Map compressed doc sections to source articles (by filename substring) for image sourcing.
# Each section gets images from the most relevant original articles.
SECTION_IMAGE_SOURCES = {
    "1. The Core Problem": [
        "2026-02-12_Lower_back",       # glute anatomy diagrams
        "2026-01-08_Your_back_pain",    # hip flexor / glute diagrams
        "2026-03-26_Your_lower_back_won't_stop_arching",  # APT diagrams
        "2026-02-07_8_Hours",           # joint diagrams
        "2026-04-02_Your_chair_switched",  # glute inhibition
        "2025-11-26_Do_you_sit",        # ergonomic diagrams
        "2026-02-05_Your_chair_locked",  # pelvis diagrams
    ],
    "2. Personal Story": [
        "2025-08-29_At_age_16",
    ],
    "3. Anterior Pelvic Tilt": [
        "2025-09-12_If_you_spend",
        "2026-02-05_Your_chair_locked",
        "2026-03-26_Your_lower_back_won't_stop_arching",
    ],
    "4. Glute Activation": [
        "2026-02-12_Lower_back",
        "2026-04-02_Your_chair_switched",
        "2026-01-08_Your_back_pain",
    ],
    "5. Hip Mobility": [
        "2026-02-17_Your_chair_is_destroying_your_hips",
        "2026-03-18_8_moves",
    ],
    "6. Spine Health": [
        "2026-03-12_Your_back_hurts",
        "2025-10-10_Your_spine",
        "2026-02-10_5_Thoracic",
    ],
    "7. Neck Pain": [
        "2026-01-29_Your_neck",
        "2026-02-19_The_real_reason",
    ],
    "8. Afternoon Lockup": [
        "2026-03-28_Your_lower_back_locks",
    ],
    "9. Joint Health": [
        "2026-02-07_8_Hours",
        "2025-11-26_Do_you_sit",
        "2026-03-18_8_moves",
    ],
    "10. Core Strengthening": [
        "2025-08-29_At_age_16",
        "2025-12-20_Your_back_pain",
    ],
}


def extract_images_from_html(html_path: Path) -> list[dict]:
    """Extract image URLs and context from an HTML article."""
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    images = []
    seen_urls = set()

    for img in soup.find_all("img"):
        src = img.get("src", "")
        if not src or "substackcdn.com" not in src:
            continue
        # Skip tiny icons / buttons
        width = img.get("width")
        if width and width.isdigit() and int(width) < 100:
            continue
        # Deduplicate
        # Normalize URL to avoid duplicates from srcset variations
        base_url = src.split("?")[0]
        if base_url in seen_urls:
            continue
        seen_urls.add(base_url)

        # Get surrounding text context
        parent = img.find_parent("div") or img.find_parent("figure")
        context = ""
        if parent:
            # Look for caption or nearby text
            caption = parent.find("figcaption")
            if caption:
                context = caption.get_text(strip=True)
            else:
                prev_sib = parent.find_previous_sibling()
                if prev_sib:
                    context = prev_sib.get_text(strip=True)[:200]

        images.append({
            "src": src,
            "alt": img.get("alt", ""),
            "width": width,
            "height": img.get("height"),
            "context": context,
        })

    return images


def find_articles_for_section(section_key: str) -> list[Path]:
    """Find HTML files matching the source patterns for a section."""
    patterns = SECTION_IMAGE_SOURCES.get(section_key, [])
    matches = []
    for pattern in patterns:
        for html_file in ARTICLES_DIR.glob("*.html"):
            if pattern in html_file.name:
                matches.append(html_file)
                break
    return matches


def collect_section_images() -> dict[str, list[dict]]:
    """Collect images for each section from source articles."""
    section_images = {}
    global_seen = set()

    for section_key in SECTION_IMAGE_SOURCES:
        section_imgs = []
        articles = find_articles_for_section(section_key)
        for article_path in articles:
            imgs = extract_images_from_html(article_path)
            for img in imgs:
                # Global dedup by the S3 image ID (last path segment before dimensions)
                src = img["src"]
                # Extract the unique S3 image UUID from the URL
                import re as _re
                match = _re.search(r'images%2F([a-f0-9-]+)', src)
                if match:
                    url_key = match.group(1)
                else:
                    url_key = src[-80:]
                if url_key not in global_seen:
                    global_seen.add(url_key)
                    section_imgs.append(img)
        section_images[section_key] = section_imgs

    return section_images


def md_to_html_body(md_text: str) -> str:
    """Convert markdown to HTML body, section by section."""
    import markdown
    return markdown.markdown(
        md_text,
        extensions=["tables", "fenced_code", "nl2br"],
    )


def build_image_html(images: list[dict], max_images: int = 6) -> str:
    """Build HTML for a set of images (grid layout)."""
    if not images:
        return ""
    # Limit images per section to keep PDF reasonable
    imgs = images[:max_images]
    parts = ['<div class="image-grid">']
    for img in imgs:
        alt = img["alt"] or img["context"][:80] if img["context"] else "Exercise illustration"
        parts.append(
            f'<figure class="article-image">'
            f'<img src="{img["src"]}" alt="{alt}" />'
            f'</figure>'
        )
    parts.append("</div>")
    return "\n".join(parts)


def inject_images_into_html(html_body: str, section_images: dict[str, list[dict]]) -> str:
    """Insert image blocks after each section heading in the HTML."""
    for section_key, images in section_images.items():
        if not images:
            continue
        image_html = build_image_html(images)
        # Find the section heading (h2) and insert images after the first paragraph
        # Section keys like "1. The Core Problem" -> heading text contains the number
        section_num = section_key.split(".")[0].strip()
        # Find the h2 tag for this section
        pattern = rf'(<h2>[^<]*{re.escape(section_num)}\.[^<]*</h2>)'
        match = re.search(pattern, html_body)
        if match:
            # Insert images right after the heading
            insert_pos = match.end()
            # Skip forward past the first paragraph or two
            next_paras = list(re.finditer(r'</p>', html_body[insert_pos:]))
            if len(next_paras) >= 2:
                insert_pos = insert_pos + next_paras[1].end()
            elif next_paras:
                insert_pos = insert_pos + next_paras[0].end()
            html_body = html_body[:insert_pos] + "\n" + image_html + "\n" + html_body[insert_pos:]

    return html_body


def build_full_html(body_html: str) -> str:
    """Wrap body HTML in a full document with styling."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
    @page {{
        size: A4;
        margin: 2cm 2cm 2.5cm 2cm;
    }}
    body {{
        font-family: Georgia, 'Times New Roman', serif;
        font-size: 11pt;
        line-height: 1.6;
        color: #1a1a1a;
        max-width: 100%;
    }}
    h1 {{
        font-size: 22pt;
        text-align: center;
        margin-bottom: 0.3em;
        color: #111;
        border-bottom: 3px solid #333;
        padding-bottom: 0.4em;
    }}
    h2 {{
        font-size: 16pt;
        color: #222;
        margin-top: 1.8em;
        margin-bottom: 0.5em;
        border-bottom: 1.5px solid #999;
        padding-bottom: 0.2em;
        page-break-after: avoid;
    }}
    h3 {{
        font-size: 13pt;
        color: #333;
        margin-top: 1.2em;
        margin-bottom: 0.3em;
        page-break-after: avoid;
    }}
    p {{
        margin: 0.5em 0;
        text-align: justify;
    }}
    strong {{
        color: #111;
    }}
    ul, ol {{
        margin: 0.4em 0 0.4em 1.5em;
        padding: 0;
    }}
    li {{
        margin: 0.25em 0;
    }}
    hr {{
        border: none;
        border-top: 2px solid #ccc;
        margin: 2em 0;
    }}
    em {{
        font-style: italic;
        color: #444;
    }}
    table {{
        border-collapse: collapse;
        width: 100%;
        margin: 1em 0;
        font-size: 10pt;
    }}
    th, td {{
        border: 1px solid #999;
        padding: 6px 10px;
        text-align: left;
    }}
    th {{
        background: #f0f0f0;
        font-weight: bold;
    }}
    .image-grid {{
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
        justify-content: center;
        margin: 1em 0;
        page-break-inside: avoid;
    }}
    .article-image {{
        margin: 0;
        flex: 1 1 45%;
        max-width: 48%;
        text-align: center;
    }}
    .article-image img {{
        max-width: 100%;
        max-height: 280px;
        object-fit: contain;
        border: 1px solid #ddd;
        border-radius: 4px;
    }}
    /* Keep lists and headings together */
    h2 + p, h3 + p, h3 + ul, h3 + ol {{
        page-break-before: avoid;
    }}
</style>
</head>
<body>
{body_html}
</body>
</html>"""


def main():
    print("Reading compressed markdown...")
    md_text = COMPRESSED_MD.read_text(encoding="utf-8")

    print("Converting markdown to HTML...")
    body_html = md_to_html_body(md_text)

    print("Extracting images from source articles...")
    section_images = collect_section_images()
    total_images = sum(len(imgs) for imgs in section_images.values())
    print(f"  Found {total_images} images across {len(section_images)} sections")

    print("Injecting images into document...")
    body_html = inject_images_into_html(body_html, section_images)

    print("Building full HTML document...")
    full_html = build_full_html(body_html)

    # Save intermediate HTML for debugging
    html_out = ARTICLES_DIR / "COMPRESSED_all_articles.html"
    html_out.write_text(full_html, encoding="utf-8")
    print(f"  Saved HTML: {html_out}")

    print("Generating PDF (downloading images from Substack CDN)...")
    HTML(string=full_html).write_pdf(str(OUTPUT_PDF))
    print(f"  Saved PDF: {OUTPUT_PDF}")

    # File size
    size_mb = OUTPUT_PDF.stat().st_size / (1024 * 1024)
    print(f"\nDone! PDF size: {size_mb:.1f} MB")


if __name__ == "__main__":
    main()
