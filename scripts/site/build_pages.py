#!/usr/bin/env python3
"""Standalone copy of the website for GitHub Pages (2026-12-04).

site/index.html is written as page content (the Claude artifact preview
adds the document skeleton). This wraps it in a full HTML document with
the same base reset and copies site/data/ next to it, plus .nojekyll so
GitHub serves the files as they are.

Usage: python scripts/site/build_pages.py [OUT_DIR]   (default site_dist/)
Then publish OUT_DIR to the gh-pages branch (scripts/site/publish_pages.sh).
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "site_dist"
page = (ROOT / "site/index.html").read_text()
head = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>:root{color-scheme:light;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}
body{margin:0;font:14px system-ui,sans-serif}img{max-width:100%}[hidden]{display:none!important}</style>
</head>
<body>
"""
if out.exists():
    shutil.rmtree(out)
out.mkdir(parents=True)
(out / "index.html").write_text(head + page + "\n</body>\n</html>\n")
shutil.copytree(ROOT / "site/data", out / "data")
(out / ".nojekyll").write_text("")
size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
print(f"wrote {out} ({size / 1e6:.1f} MB)")
