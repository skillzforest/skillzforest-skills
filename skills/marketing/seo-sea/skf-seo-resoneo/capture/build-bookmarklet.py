#!/usr/bin/env python3
"""Print the « javascript: » address of the GEO capture bookmark, from geo-capture.js (comments and indentation
removed, then URL-encoded). Usage: build-bookmarklet.py [> bookmarklet.txt]"""

import os
import re
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(HERE, "geo-capture.js"), encoding="utf-8") as handle:
    lines = [line.strip() for line in handle if not line.strip().startswith("//")]
code = re.sub(r"\s*\n\s*", "\n", "\n".join(l for l in lines if l)).strip()
print("javascript:" + urllib.parse.quote(code, safe="(){}[];,.:=+-*/!?&|<>'\"$_"))
