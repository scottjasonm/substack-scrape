"""Compress all adhdweasel articles by eliminating cross-article redundancy.

Extracts key claims, frameworks, and action items from each article,
groups by topic, deduplicates aggressively, and produces a focused
compressed document with images, then generates a PDF.
"""

import re
from collections import defaultdict
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString

ARTICLES_DIR = Path("output/adhdweasel")
OUTPUT_MD = ARTICLES_DIR / "COMPRESSED_all_articles.md"
OUTPUT_PDF = ARTICLES_DIR / "COMPRESSED_all_articles.pdf"

# ---------------------------------------------------------------------------
# Topic classification
# ---------------------------------------------------------------------------
TOPIC_KEYWORDS = {
    "Executive Dysfunction & Task Initiation": [
        "task initiation", "can't start", "won't start", "avoidance",
        "executive function", "executive dysfunction", "procrastinat",
        "breaking down", "big task", "getting started", "paralysis",
        "stuck", "overwhelm", "breaking it down", "flip the script",
        "10-minute rule", "micro-task", "activation energy",
    ],
    "Time Blindness & Time Management": [
        "time blind", "time blindness", "what time", "warp",
        "late again", "running late", "deadline", "time manage",
        "power up at 10", "midnight", "urgency", "last minute",
        "waiting mode", "now vs not now",
    ],
    "Emotional Dysregulation & RSD": [
        "emotional dysregulation", "rsd", "rejection sensit",
        "shame spiral", "shame", "spiraling", "emotional",
        "why can't i", "self-criticism", "analyzing that conversation",
        "one word sends you", "feelings", "on or off",
        "nervous system", "survival mode", "meltdown",
        "dysregulat", "regulate", "control emotion",
    ],
    "Self-Worth, Identity & Diagnosis": [
        "broken", "lazy", "diagnosis", "late diagnosis",
        "toxic belief", "reframing", "lies adhd makes",
        "imposter", "self-worth", "identity", "unmasking",
        "explaining my brain", "never broken", "self-acceptance",
        "you were never", "every failure gets filed",
        "label", "who am i",
    ],
    "Burnout & Energy Management": [
        "burnout", "adhd burnout", "empty", "energy",
        "depleted", "exhausted", "recovery", "recharge",
        "battery", "masking", "linear productivity",
        "rest", "can't keep up", "fatigue",
    ],
    "Attention, Focus & Hyperfocus": [
        "attention", "focus", "hyperfocus", "distract",
        "flow state", "doomscroll", "phone", "social media",
        "hijack", "app", "novelty", "dopamine",
        "second scroll", "read the same paragraph",
        "digital", "notification", "screen",
    ],
    "Sleep & Evening Routines": [
        "sleep", "insomnia", "awake at midnight", "still awake",
        "night routine", "bedtime", "evening", "morning",
        "waking up", "mornings feel heavy", "quicksand",
        "morning routine", "rest",
    ],
    "Food, Nutrition & Self-Care": [
        "food", "meal", "eating", "nutrition", "feeding yourself",
        "meal plan", "cooking", "self-care", "hygiene",
        "drink water", "shower", "teeth", "basic needs",
    ],
    "Habits & Systems": [
        "habit", "routine", "system", "one habit",
        "everyone else makes habits", "micro-habit",
        "body doubling", "accountability", "autopilot",
        "automation", "structure", "external",
        "boring tasks", "bearable", "implementation",
    ],
    "Relationships & Social Life": [
        "relationship", "marriage", "partner", "loved ones",
        "hanging out", "social", "connection", "caring",
        "disappearing on people", "double-adhd",
        "conversation", "present for", "friend",
        "understand your adhd", "communication",
    ],
    "Sensory Processing & Environment": [
        "sensory", "overload", "overstimulat", "loud",
        "noise", "light", "texture", "environment",
        "space", "setting up", "everything everywhere",
        "spring cleaning", "clutter", "organize",
        "hypersensitiv", "hyposensitiv",
    ],
    "Memory & Information Processing": [
        "memory", "forgot", "forgetting", "remember",
        "working memory", "writing things down",
        "note", "list", "brain dump", "mind",
        "information", "processing", "cognitive load",
    ],
    "Money & Financial Management": [
        "money", "financial", "impulse buy", "spending",
        "budget", "saving", "purchase", "cost",
        "decision fatigue", "money manage",
    ],
    "ADHD Strengths & Workplace": [
        "strength", "thrive", "startup", "creative",
        "curiosity", "adaptab", "resilien",
        "what your adhd brain does well", "nobody mentions",
        "perk", "paradox", "superpower", "advantage",
        "workplace", "career", "job",
    ],
    "Neuroscience & Medication": [
        "neuroplasticity", "rewire", "neuroscience", "brain",
        "dopamine", "norepinephrine", "cortisol", "neuron",
        "medication", "medicated", "treatment", "stimulant",
        "fire together wire together",
    ],
}

BOILERPLATE_PHRASES = [
    "subscribe", "click here", "click the link", "leave a comment",
    "subscribe now", "sign up", "join us", "share this",
    "7-day free trial", "get your 7-day",
    "check it out here", "link below",
    "sign up now", "join the community",
    "start here", "read this first",
    "paid subscribers", "free subscribers",
    "download the worksheet", "worksheet",
    "weekly challenge", "this week's challenge",
    "adhdweasel", "substack",
    "become a paid", "upgrade to paid",
]


def is_boilerplate(text: str) -> bool:
    lower = text.lower()
    return any(bp in lower for bp in BOILERPLATE_PHRASES)


def extract_article(html_path: Path) -> dict | None:
    """Extract structured data from an HTML article."""
    text = html_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(text, "html.parser")

    title_tag = soup.find("title")
    title = title_tag.get_text(strip=True) if title_tag else html_path.stem

    date = ""
    meta_div = soup.find("div", class_="metadata")
    if meta_div:
        for p in meta_div.find_all("p"):
            t = p.get_text()
            if "Date:" in t:
                date = t.replace("Date:", "").strip()
                break

    article = soup.find("article")
    if not article:
        return None

    # Remove junk elements
    for tag in article.find_all("div", class_=["paywall-jump", "pullquote"]):
        tag.decompose()
    for tag in article.find_all("p", class_="button-wrapper"):
        tag.decompose()
    for tag in article.find_all("div", attrs={"data-component-name": True}):
        if tag.get("data-component-name") in ["AudioPlaceholder", "ButtonCreateButton"]:
            tag.decompose()

    # Extract images
    images = []
    seen_urls = set()
    for img in article.find_all("img"):
        src = img.get("src", "")
        if not src or "substackcdn.com" not in src:
            continue
        width = img.get("width")
        if width and width.isdigit() and int(width) < 100:
            continue
        base_url = src.split("?")[0]
        if base_url in seen_urls:
            continue
        seen_urls.add(base_url)
        images.append({"src": src, "alt": img.get("alt", "")})

    # Extract structured content
    headings = []
    bold_claims = []
    list_items = []
    blockquotes = []
    key_paragraphs = []

    for elem in article.descendants:
        if isinstance(elem, NavigableString):
            continue
        txt = elem.get_text(strip=True)
        if not txt or len(txt) < 20 or is_boilerplate(txt):
            continue

        if elem.name and elem.name.startswith("h") and elem.name != "html":
            headings.append(txt)
        elif elem.name == "blockquote":
            blockquotes.append(txt)
        elif elem.name == "li":
            list_items.append(txt)
        elif elem.name == "strong" and len(txt) > 40:
            bold_claims.append(txt)
        elif elem.name == "p":
            has_bold = elem.find("strong")
            if has_bold and len(txt) > 50:
                key_paragraphs.append(txt)

    # Body paragraphs with numbered steps or italic emphasis
    body_paragraphs = []
    for elem in article.find_all("p"):
        txt = elem.get_text(strip=True)
        if txt and len(txt) > 80 and not is_boilerplate(txt):
            if re.match(r'^(step\s+\d|#?\d[\.\)]\s|first,|second,|third,)', txt.lower()):
                body_paragraphs.append(txt)
            elif elem.find("strong") is None and elem.find("em"):
                if len(txt) < 300:
                    body_paragraphs.append(txt)

    all_text = " ".join(
        headings + bold_claims + list_items + blockquotes + key_paragraphs + body_paragraphs
    )
    if len(all_text) < 150:
        return None

    return {
        "title": title,
        "date": date,
        "filename": html_path.name,
        "headings": headings,
        "bold_claims": bold_claims,
        "list_items": list_items,
        "blockquotes": blockquotes,
        "key_paragraphs": key_paragraphs,
        "body_paragraphs": body_paragraphs,
        "images": images,
    }


def classify_topic(article: dict) -> str:
    title_lower = article["title"].lower()
    content_sample = " ".join(article["bold_claims"][:5] + article["headings"]).lower()
    search_text = title_lower + " " + content_sample

    best_topic = "Other Insights"
    best_score = 0

    for topic, keywords in TOPIC_KEYWORDS.items():
        score = 0
        for kw in keywords:
            kw_lower = kw.lower()
            if kw_lower in title_lower:
                score += 3
            elif kw_lower in search_text:
                score += 1
        if score > best_score:
            best_score = score
            best_topic = topic

    return best_topic


def normalize_for_dedup(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r'[^\w\s]', '', t)
    t = re.sub(r'\s+', ' ', t)
    return t[:120]


def deduplicate(items: list[str]) -> list[str]:
    seen = set()
    unique = []
    for item in items:
        key = normalize_for_dedup(item)
        if key not in seen and len(key) > 10:
            seen.add(key)
            unique.append(item)
    return unique


def merge_topic(topic: str, articles: list[dict]) -> str:
    articles.sort(key=lambda a: a.get("date", ""))

    all_headings = []
    all_bold = []
    all_lists = []
    all_quotes = []
    all_key_paras = []
    all_body = []
    source_titles = []

    for art in articles:
        source_titles.append(f"{art['title']} ({art['date']})")
        all_headings.extend(art["headings"])
        all_bold.extend(art["bold_claims"])
        all_lists.extend(art["list_items"])
        all_quotes.extend(art["blockquotes"])
        all_key_paras.extend(art["key_paragraphs"])
        all_body.extend(art["body_paragraphs"])

    headings = deduplicate(all_headings)
    bold_claims = deduplicate(all_bold)
    list_items = deduplicate(all_lists)
    blockquotes = deduplicate(all_quotes)
    key_paras = deduplicate(all_key_paras)
    body_paras = deduplicate(all_body)

    parts = []

    if len(source_titles) <= 3:
        parts.append(f"*Synthesized from: {'; '.join(source_titles)}*")
    else:
        parts.append(
            f"*Synthesized from {len(source_titles)} articles including: "
            f"{'; '.join(source_titles[:3])}; and {len(source_titles) - 3} more.*"
        )
    parts.append("")

    if bold_claims:
        parts.append("### Core Principles")
        parts.append("")
        for claim in bold_claims[:25]:
            parts.append(f"**{claim}**")
            parts.append("")

    if headings:
        parts.append("### Key Frameworks & Concepts")
        parts.append("")
        for h in headings[:15]:
            parts.append(f"- {h}")
        parts.append("")

    bold_set = {normalize_for_dedup(b) for b in bold_claims}
    filtered_paras = [p for p in key_paras if normalize_for_dedup(p) not in bold_set]
    if filtered_paras:
        parts.append("### Detailed Insights")
        parts.append("")
        for para in filtered_paras[:15]:
            parts.append(para)
            parts.append("")

    if list_items:
        parts.append("### Action Items & Strategies")
        parts.append("")
        for item in list_items[:20]:
            parts.append(f"- {item}")
        parts.append("")

    if blockquotes:
        parts.append("### Notable Quotes")
        parts.append("")
        for q in blockquotes[:10]:
            parts.append(f"> {q}")
            parts.append("")

    if body_paras:
        parts.append("### Supporting Insights")
        parts.append("")
        for para in body_paras[:10]:
            parts.append(para)
            parts.append("")

    return "\n".join(parts)


def build_markdown(topic_groups: dict[str, list[dict]]) -> str:
    total_articles = sum(len(arts) for arts in topic_groups.values())
    parts = []
    parts.append("# The ADHD Weasel — Compressed Edition")
    parts.append("")
    parts.append(
        f"*All unique insights from {total_articles} articles, organized by topic. "
        f"Redundant material across articles has been eliminated.*"
    )
    parts.append("")
    parts.append("---")
    parts.append("")

    # TOC
    parts.append("## Table of Contents")
    parts.append("")
    idx = 1
    for topic in topic_groups:
        if topic_groups[topic]:
            count = len(topic_groups[topic])
            parts.append(f"{idx}. {topic} ({count} articles)")
            idx += 1
    parts.append("")
    parts.append("---")
    parts.append("")

    # Topic sections
    idx = 1
    for topic, articles in topic_groups.items():
        if not articles:
            continue
        parts.append(f"## {idx}. {topic}")
        parts.append("")
        parts.append(merge_topic(topic, articles))
        parts.append("")
        parts.append("---")
        parts.append("")
        idx += 1

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# PDF generation
# ---------------------------------------------------------------------------

def collect_topic_images(
    topic_groups: dict[str, list[dict]],
) -> dict[str, list[dict]]:
    topic_images = {}
    global_seen = set()

    for topic, articles in topic_groups.items():
        imgs = []
        for article in articles:
            for img in article.get("images", []):
                match = re.search(r'images%2F([a-f0-9-]+)', img["src"])
                url_key = match.group(1) if match else img["src"][-80:]
                if url_key not in global_seen:
                    global_seen.add(url_key)
                    imgs.append(img)
        topic_images[topic] = imgs

    return topic_images


def md_to_html_body(md_text: str) -> str:
    import markdown
    return markdown.markdown(
        md_text,
        extensions=["tables", "fenced_code", "nl2br", "toc"],
    )


def build_image_html(images: list[dict], max_images: int = 3) -> str:
    if not images:
        return ""
    imgs = images[:max_images]
    parts = ['<div class="image-grid">']
    for img in imgs:
        alt = img.get("alt") or "Article illustration"
        parts.append(
            f'<figure class="article-image">'
            f'<img src="{img["src"]}" alt="{alt}" />'
            f"</figure>"
        )
    parts.append("</div>")
    return "\n".join(parts)


def inject_images(html_body: str, topic_images: dict, topic_order: list) -> str:
    for i, topic in enumerate(topic_order, 1):
        images = topic_images.get(topic, [])
        if not images:
            continue
        image_html = build_image_html(images)
        escaped_num = re.escape(str(i))
        escaped_topic = re.escape(topic)
        pattern = rf"(<h2>{escaped_num}\.\s*{escaped_topic}</h2>)"
        match = re.search(pattern, html_body)
        if match:
            insert_pos = match.end()
            next_p = re.search(r"</p>", html_body[insert_pos:])
            if next_p:
                insert_pos += next_p.end()
            html_body = html_body[:insert_pos] + "\n" + image_html + "\n" + html_body[insert_pos:]
    return html_body


FULL_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
    @page {{ size: A4; margin: 2cm 2cm 2.5cm 2cm; }}
    body {{
        font-family: Georgia, 'Times New Roman', serif;
        font-size: 11pt; line-height: 1.6; color: #1a1a1a;
    }}
    h1 {{
        font-size: 22pt; text-align: center; margin-bottom: 0.3em;
        color: #111; border-bottom: 3px solid #333; padding-bottom: 0.4em;
    }}
    h2 {{
        font-size: 16pt; color: #222; margin-top: 1.8em; margin-bottom: 0.5em;
        border-bottom: 1.5px solid #999; padding-bottom: 0.2em;
        page-break-after: avoid;
    }}
    h3 {{
        font-size: 13pt; color: #333; margin-top: 1.2em; margin-bottom: 0.3em;
        page-break-after: avoid;
    }}
    p {{ margin: 0.5em 0; text-align: justify; }}
    strong {{ color: #111; }}
    em {{ font-style: italic; color: #444; }}
    ul, ol {{ margin: 0.4em 0 0.4em 1.5em; padding: 0; }}
    li {{ margin: 0.25em 0; }}
    hr {{ border: none; border-top: 2px solid #ccc; margin: 2em 0; }}
    blockquote {{
        border-left: 3px solid #999; margin: 0.8em 0;
        padding: 0.3em 0 0.3em 1em; color: #444; font-style: italic;
    }}
    .image-grid {{
        display: flex; flex-wrap: wrap; gap: 10px;
        justify-content: center; margin: 1em 0;
        page-break-inside: avoid;
    }}
    .article-image {{
        margin: 0; flex: 1 1 30%; max-width: 32%; text-align: center;
    }}
    .article-image img {{
        max-width: 100%; max-height: 250px; object-fit: contain;
        border: 1px solid #ddd; border-radius: 4px;
    }}
    h2 + p, h3 + p, h3 + ul {{ page-break-before: avoid; }}
</style>
</head>
<body>
{body}
</body>
</html>"""


def main():
    html_files = sorted(ARTICLES_DIR.glob("*.html"))
    html_files = [f for f in html_files if "COMPRESSED" not in f.name]
    print(f"Found {len(html_files)} HTML files")

    # Step 1: Extract
    print("\n--- Extracting articles ---")
    articles = []
    skipped = 0

    for html_file in html_files:
        article = extract_article(html_file)
        if article is None:
            skipped += 1
            continue
        articles.append(article)

    print(f"  Extracted: {len(articles)}")
    print(f"  Skipped: {skipped}")

    # Step 2: Classify
    print("\n--- Classifying by topic ---")
    topic_groups = defaultdict(list)
    for article in articles:
        topic = classify_topic(article)
        topic_groups[topic].append(article)

    ordered = {}
    for topic in TOPIC_KEYWORDS:
        if topic in topic_groups and topic_groups[topic]:
            ordered[topic] = topic_groups[topic]
    if "Other Insights" in topic_groups:
        ordered["Other Insights"] = topic_groups["Other Insights"]

    for topic, arts in ordered.items():
        print(f"  {topic}: {len(arts)} articles")

    # Step 3: Build markdown
    print("\n--- Building compressed markdown ---")
    md_text = build_markdown(ordered)
    OUTPUT_MD.write_text(md_text, encoding="utf-8")
    print(f"  Saved: {OUTPUT_MD} ({len(md_text):,} chars, {md_text.count(chr(10)):,} lines)")

    # Step 4: Build PDF
    print("\n--- Building PDF ---")
    body_html = md_to_html_body(md_text)

    topic_images = collect_topic_images(ordered)
    total_imgs = sum(len(v) for v in topic_images.values())
    print(f"  Images: {total_imgs} across {len(topic_images)} topics")

    topic_order = list(ordered.keys())
    body_html = inject_images(body_html, topic_images, topic_order)

    full_html = FULL_HTML_TEMPLATE.format(body=body_html)

    html_out = ARTICLES_DIR / "COMPRESSED_all_articles.html"
    html_out.write_text(full_html, encoding="utf-8")

    print("  Generating PDF...")
    from weasyprint import HTML as WeasyprintHTML
    WeasyprintHTML(string=full_html).write_pdf(str(OUTPUT_PDF))

    size_mb = OUTPUT_PDF.stat().st_size / (1024 * 1024)
    print(f"\nDone! PDF: {OUTPUT_PDF} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
