"""Convert scraped Substack HTML articles to PDF."""

import argparse
from pathlib import Path

from weasyprint import HTML


def convert_file(html_path: Path, pdf_path: Path):
    """Convert a single HTML file to PDF."""
    HTML(filename=str(html_path)).write_pdf(str(pdf_path))


def convert_all(output_dir: str):
    """Find all HTML files in the output directory and convert to PDF."""
    output = Path(output_dir)
    html_files = sorted(output.rglob("*.html"))

    if not html_files:
        print(f"No HTML files found in {output_dir}/")
        return

    print(f"Found {len(html_files)} HTML files")

    converted = 0
    skipped = 0
    for html_path in html_files:
        pdf_path = html_path.with_suffix(".pdf")

        if pdf_path.exists():
            skipped += 1
            continue

        print(f"  Converting: {html_path.relative_to(output)}")
        try:
            convert_file(html_path, pdf_path)
            converted += 1
        except Exception as e:
            print(f"  [ERROR] {html_path.name}: {e}")

    print(f"\nDone: {converted} converted, {skipped} skipped (already exist)")


def main():
    parser = argparse.ArgumentParser(description="Convert scraped HTML articles to PDF")
    parser.add_argument("-d", "--dir", default="output", help="Output directory containing HTML files")
    args = parser.parse_args()

    convert_all(args.dir)


if __name__ == "__main__":
    main()
