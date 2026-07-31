"""Compress all drgurner articles by eliminating cross-article redundancy.

Extracts key claims, frameworks, and action items from each article,
groups by topic, deduplicates aggressively, and produces a focused
compressed document with images.
"""

import re
from collections import defaultdict
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString

ARTICLES_DIR = Path("output/drgurner")
OUTPUT_MD = ARTICLES_DIR / "COMPRESSED_all_articles.md"
OUTPUT_PDF = ARTICLES_DIR / "COMPRESSED_all_articles.pdf"

# ---------------------------------------------------------------------------
# Topic classification
# ---------------------------------------------------------------------------
TOPIC_KEYWORDS = {
    "Mindset & Mental Frameworks": [
        "mindset", "mental", "brain", "psychology", "theories",
        "cognitive", "self-talk", "optimism", "rework your brain",
        "internal scorecard", "internal positioning", "calibrate",
        "expect the best", "what you contain", "malleable",
        "imagination", "locus", "no plan b",
    ],
    "Speed, Execution & Momentum": [
        "speed", "fast", "momentum", "execution", "violent execution",
        "moving fast", "traction", "build mode", "velocity",
        "make them catch up", "get moving", "cadence",
        "playing big", "big energy", "force", "accelerat",
    ],
    "Leadership & Team Management": [
        "lead", "leader", "leadership", "team", "manage", "ceo",
        "company drag", "smart people", "how to lead",
        "meeting guy", "exceptional #2", "master the dial",
        "emotions as a leader", "trust your team",
    ],
    "Resilience, Pressure & Recovery": [
        "resilient", "resilience", "pressure", "setback", "tough",
        "built tough", "stress", "burnout", "thrive under",
        "unconquerable", "overcoming", "spirals", "doom loop",
        "dragons", "fire back", "unstick", "recovery",
    ],
    "Confidence & Self-Belief": [
        "confidence", "compound confidence", "doubt", "imposter",
        "crowning yourself", "self-respect", "square one",
        "not done yet", "go for it", "you're not built",
        "laid back", "all you've got",
    ],
    "Risk, Boldness & Aggression": [
        "risk", "audacity", "unreasonable", "aggressive",
        "bold", "force", "walls", "brakes", "uncompromising",
        "lethal", "sharks", "swimming with",
        "midas touch", "take what you want",
    ],
    "Focus, Simplicity & Productivity": [
        "focus", "simplify", "complexity", "overwhelm", "clarity",
        "single hurdle", "efficiency", "sacred cows",
        "obsess over the right", "boring", "decision fatigue",
        "hurdle focus", "cut complexity",
    ],
    "Communication & Influence": [
        "communication", "influence", "framing", "charisma",
        "assertive", "straight shooter", "vocabulary",
        "reputation", "presence", "executive presence",
        "personally", "convincing",
    ],
    "Relationships & Social Capital": [
        "circle", "networking", "rooms you belong",
        "relationship", "divorced", "people pleasing",
        "naysayers", "unrelatable", "loneliness",
        "mountaintop", "respect", "eq", "emotional intelligence",
    ],
    "Strategy & Long-Term Thinking": [
        "long game", "decades", "strategy", "strategic",
        "architecture", "deliberate", "path", "flywheel",
        "leverage", "positioning", "world builder",
        "competition", "play bigger", "games you could win",
    ],
    "Growth, Ambition & Scaling": [
        "growth", "scaling", "ambition", "ambitious",
        "level up", "taste", "bigger", "one step bigger",
        "class hurdles", "anti-career", "promotion",
        "beginning", "chasers vs builders", "talent",
    ],
    "Self-Awareness & Identity": [
        "self-made", "identity", "label", "uniqueness",
        "running from yourself", "avoidance", "brutal truth",
        "ego", "frustrations", "fault", "committed",
        "false constraints", "imaginary rules",
    ],
    "Discipline, Consistency & Systems": [
        "discipline", "consistency", "habit", "systems",
        "routine", "accountability", "resolve", "iron will",
        "tenacity", "commitment", "hard work",
        "staying excited", "pivotal moments",
    ],
    "Learning & Adaptation": [
        "learning", "adapt", "axe", "sharpen",
        "gut", "instinct", "observation", "rapid learning",
        "ai", "undisruptable", "technology",
        "change now", "rewriting",
    ],
    "Priorities & Decision-Making": [
        "prioritize", "decision", "16 hours", "16 bets",
        "critical moments", "nailing", "choose the right",
        "trade-offs", "control freak",
        "hunger", "what you want",
    ],
}

SKIP_PATTERNS = [
    "Four_Minute_Focus",
    "From_the_Archive",
    "Best_of_Ultra_Successful",
    "Welcome_to_Ultra_Successful",
    "Dr._G's_Gift_Guide",
]

BOILERPLATE_PHRASES = [
    "subscribe", "click here", "tune in", "listen to",
    "ready to start your week", "7-day free trial",
    "love this week", "don't forget to tweet",
    "voiceover", "up next:", "want to listen",
    "check it out here", "get your 7-day",
    "tweet about it", "full story",
    "sign up now", "join us", "icymi",
    "book club", "masterclass", "must-read",
    "start here", "read this", "check out",
    "this edition", "reframe on", "start by reading",
    "@", "byu/", "r/", "sub ", "/subscribe",
]


def is_weekly_noise(text: str) -> bool:
    """Filter out weekly items that are just article promotions or links."""
    lower = text.lower().strip()
    # Skip social media / community references
    if any(s in lower for s in ["@", "byu/", "reddit", "twitter", "masterclass",
                                  "watch this", "minutes watch", "steve jobs",
                                  "michael phelps", "anna wintour", "sara blakely"]):
        return True
    # Skip numbered recommendations
    if re.match(r'^\d+\.\s', lower):
        return True
    # Skip article title promotions (Title.Description pattern with no space after period)
    if re.search(r'\.[A-Z][a-z]', text):  # Period followed by capital letter (no space)
        return True
    # Skip article title promotions with space
    if re.search(r'\.\s*(give this|learn |take some|prepare for|'
                 r'this edition|if you want|you know what|no matter where|'
                 r'the story you|the bar you|this isn\'t about|the ability to|'
                 r'too many|give this a read|explore |use this|do you|'
                 r'while |here\'s how|want to|everything you)', lower):
        return True
    # Skip items starting with fragments (missing context)
    if re.match(r'^(and |your |to |, |the |or |a |in |of |just |but )', lower) and len(text) < 140:
        return True
    # Skip very short or fragmentary items
    if len(text) < 70:
        return True
    # Skip items that end with promotional patterns
    if any(p in lower for p in ["start here", "read this", "check it out",
                                 "give this a read", "click here"]):
        return True
    return False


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

    fname = html_path.name
    if any(p in fname for p in SKIP_PATTERNS):
        return None

    is_weekly = "Thoughts_of_the_Week" in fname or "Tweets_of_the_Week" in fname

    article = soup.find("article")
    if not article:
        return None

    # Remove junk
    for tag in article.find_all("div", class_=["paywall-jump", "pullquote"]):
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

    # Extract structured content elements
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
            # Bold claims are key assertions
            bold_claims.append(txt)

        elif elem.name == "p":
            # Keep paragraphs that contain bold text (key points)
            has_bold = elem.find("strong")
            if has_bold and len(txt) > 50:
                key_paragraphs.append(txt)

    # For non-key paragraphs, just keep the first substantial one per heading section
    # as context, plus any with numbered steps or frameworks
    body_paragraphs = []
    for elem in article.find_all("p"):
        txt = elem.get_text(strip=True)
        if txt and len(txt) > 80 and not is_boilerplate(txt):
            # Check for numbered steps, frameworks, key definitions
            if re.match(r'^(step\s+\d|#?\d[\.\)]\s|first,|second,|third,)', txt.lower()):
                body_paragraphs.append(txt)
            elif elem.find("strong") is None and elem.find("em"):
                # Italic emphasis often marks important distinctions
                if len(txt) < 300:
                    body_paragraphs.append(txt)

    # Build total content length to check if article is substantial
    all_text = " ".join(
        headings + bold_claims + list_items + blockquotes + key_paragraphs + body_paragraphs
    )
    if len(all_text) < 150:
        return None

    return {
        "title": title,
        "date": date,
        "filename": fname,
        "is_weekly": is_weekly,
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
    """Create a normalized version for deduplication comparison."""
    t = text.lower().strip()
    t = re.sub(r'[^\w\s]', '', t)
    t = re.sub(r'\s+', ' ', t)
    return t[:120]


def deduplicate(items: list[str]) -> list[str]:
    """Remove near-duplicate strings."""
    seen = set()
    unique = []
    for item in items:
        key = normalize_for_dedup(item)
        if key not in seen and len(key) > 10:
            seen.add(key)
            unique.append(item)
    return unique


def merge_topic(topic: str, articles: list[dict]) -> str:
    """Merge articles on the same topic into a compressed section."""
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

    # Deduplicate each category
    headings = deduplicate(all_headings)
    bold_claims = deduplicate(all_bold)
    list_items = deduplicate(all_lists)
    blockquotes = deduplicate(all_quotes)
    key_paras = deduplicate(all_key_paras)
    body_paras = deduplicate(all_body)

    parts = []

    # Source attribution
    if len(source_titles) <= 3:
        parts.append(f"*Synthesized from: {'; '.join(source_titles)}*")
    else:
        parts.append(
            f"*Synthesized from {len(source_titles)} articles including: "
            f"{'; '.join(source_titles[:3])}; and {len(source_titles) - 3} more.*"
        )
    parts.append("")

    # Key claims and principles
    if bold_claims:
        parts.append("### Core Principles")
        parts.append("")
        for claim in bold_claims[:25]:  # Cap at 25 per topic
            parts.append(f"**{claim}**")
            parts.append("")

    # Frameworks and mental models (from headings)
    if headings:
        parts.append("### Key Frameworks & Concepts")
        parts.append("")
        for h in headings[:15]:
            parts.append(f"- {h}")
        parts.append("")

    # Key paragraphs with context - exclude those already in bold_claims
    bold_set = {normalize_for_dedup(b) for b in bold_claims}
    filtered_paras = [p for p in key_paras if normalize_for_dedup(p) not in bold_set]
    if filtered_paras:
        parts.append("### Detailed Insights")
        parts.append("")
        for para in filtered_paras[:15]:  # Cap
            parts.append(para)
            parts.append("")

    # Action items and advice
    if list_items:
        parts.append("### Action Items & Advice")
        parts.append("")
        for item in list_items[:20]:
            parts.append(f"- {item}")
        parts.append("")

    # Blockquotes / key quotes
    if blockquotes:
        parts.append("### Notable Quotes & Rules")
        parts.append("")
        for q in blockquotes[:10]:
            parts.append(f"> {q}")
            parts.append("")

    # Supporting context (limited)
    if body_paras:
        parts.append("### Supporting Insights")
        parts.append("")
        for para in body_paras[:10]:
            parts.append(para)
            parts.append("")

    return "\n".join(parts)


def extract_weekly_insights(articles: list[dict]) -> list[str]:
    """Extract unique, substantive items from weekly roundup posts."""
    all_items = []
    for art in articles:
        # Weekly posts: use bold claims and key paragraphs
        items = art["bold_claims"] + art["blockquotes"]
        for item in items:
            if len(item) > 60 and not is_boilerplate(item) and not is_weekly_noise(item):
                all_items.append(item)

        # Also get list items - but be more selective
        for item in art["list_items"]:
            if len(item) > 80 and not is_boilerplate(item) and not is_weekly_noise(item):
                all_items.append(item)

    return deduplicate(all_items)


def build_markdown(
    topic_groups: dict[str, list[dict]],
    weekly_insights: list[str],
) -> str:
    parts = []
    parts.append("# Ultra Successful by Dr. Julie Gurner — Compressed Edition")
    parts.append("")
    parts.append(
        "*All unique insights from 405 articles, organized by topic. "
        "Redundant material across articles has been eliminated.*"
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
            parts.append(f"{idx}. {topic}")
            idx += 1
    if weekly_insights:
        parts.append(f"{idx}. Weekly Insights Collection")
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

    # Weekly insights
    if weekly_insights:
        parts.append(f"## {idx}. Weekly Insights Collection")
        parts.append("")
        parts.append(
            f"*{len(weekly_insights)} unique insights from weekly roundup posts.*"
        )
        parts.append("")
        for item in weekly_insights[:200]:  # Cap at 200
            parts.append(f"- {item}")
            parts.append("")
        parts.append("---")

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
        # Find section heading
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
    # Exclude any prior compressed output
    html_files = [f for f in html_files if "COMPRESSED" not in f.name]
    print(f"Found {len(html_files)} HTML files")

    # Step 1: Extract
    print("\n--- Extracting articles ---")
    main_articles = []
    weekly_articles = []
    skipped = 0

    for html_file in html_files:
        article = extract_article(html_file)
        if article is None:
            skipped += 1
            continue
        if article["is_weekly"]:
            weekly_articles.append(article)
        else:
            main_articles.append(article)

    print(f"  Main articles: {len(main_articles)}")
    print(f"  Weekly roundups: {len(weekly_articles)}")
    print(f"  Skipped: {skipped}")

    # Step 2: Classify
    print("\n--- Classifying by topic ---")
    topic_groups = defaultdict(list)
    for article in main_articles:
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

    # Step 3: Weekly insights
    print("\n--- Processing weekly roundups ---")
    weekly_insights = extract_weekly_insights(weekly_articles)
    print(f"  Unique weekly insights: {len(weekly_insights)}")

    # Step 4: Build markdown
    print("\n--- Building compressed markdown ---")
    md_text = build_markdown(ordered, weekly_insights)
    OUTPUT_MD.write_text(md_text, encoding="utf-8")
    print(f"  Saved: {OUTPUT_MD} ({len(md_text):,} chars, {md_text.count(chr(10)):,} lines)")

    # Step 5: Build PDF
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
