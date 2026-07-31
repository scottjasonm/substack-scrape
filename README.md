# substack-scrape

Archive your paid Substack subscriptions as PDFs.

## Setup

1. Install Python dependencies:
   ```
   pip install -r requirements.txt markdown
   ```
2. PDF conversion uses WeasyPrint, which needs the GTK3 native runtime on Windows:
   ```
   winget install --id tschoonj.GTKForWindows -e
   ```
   (On macOS/Linux, WeasyPrint's system dependencies are usually available via Homebrew/apt — see the [WeasyPrint install docs](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation).)
3. Create `config.yaml` (gitignored) with your Substack session cookie and the authors to scrape:
   ```yaml
   substack_sid: "YOUR_SESSION_COOKIE_HERE"
   output_dir: "output"
   authors:
     - someauthor
   ```
   To get your cookie: log into substack.com, open DevTools -> Application -> Cookies -> substack.com, and copy the value of `substack.sid`.

## Usage

Run the pipeline in order:

```
python scrape.py [-l N]        # 1. Pull HTML articles into output/<author>/ (-l limits posts per author, 0 = all)
python convert_to_pdf.py       # 2. Convert each HTML file to a PDF
python compress_<author>.py    # 3. (per-author) Dedupe/condense articles into one summary PDF
```

`scrape.py` skips posts it has already saved, so it's safe to re-run.
