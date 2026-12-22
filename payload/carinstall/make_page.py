#!/usr/bin/env python3
"""page.html -> page.h (a C string literal main.c includes). Run after editing page.html:
  python payload/carinstall/make_page.py"""
from pathlib import Path

here = Path(__file__).resolve().parent
html = (here / "page.html").read_text(encoding="utf-8")
lines = ['"' + line.replace("\\", "\\\\").replace('"', '\\"') + '\\n"' for line in html.splitlines()]
(here / "page.h").write_text("/* generated from page.html by make_page.py */\n" + "\n".join(lines) + "\n",
                             encoding="utf-8", newline="\n")
print(f"page.h: {len(html):,} bytes of HTML")
