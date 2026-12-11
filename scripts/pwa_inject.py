#!/usr/bin/env python3
"""After `npx quartz build`: make the site installable.

- Copies the manifest and service worker to the site root (public/), because a
  service worker only controls pages at or below its own folder.
- Adds the manifest link, icons and service worker registration to every page.
Run from the repo root. Safe to run more than once.
"""
import os, re, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUB = ROOT / "public"
PWA = ROOT / "quartz" / "static" / "pwa"

cfg = (ROOT / "quartz.config.yaml").read_text()
m = re.search(r"^\s*baseUrl:\s*([^\s#]+)", cfg, re.M)
url = m.group(1).strip("\"'") if m else ""
base = "/" + url.split("/", 1)[1].strip("/") if "/" in url else ""

version = (os.environ.get("GITHUB_SHA") or "local")[:12]
(PUB / "sw.js").write_text((PWA / "sw.js").read_text().replace("__VERSION__", version))
shutil.copy2(PWA / "manifest.webmanifest", PUB / "manifest.webmanifest")

MARK = "<!-- pwa -->"
HEAD = f"""{MARK}
<link rel="manifest" href="{base}/manifest.webmanifest">
<meta name="theme-color" content="#0e6b6b">
<link rel="apple-touch-icon" href="{base}/static/pwa/apple-touch-icon.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="ED Teaching">
<script>if("serviceWorker" in navigator){{window.addEventListener("load",function(){{navigator.serviceWorker.register("{base}/sw.js",{{scope:"{base}/"}});}});}}</script>
"""

n = 0
for f in PUB.rglob("*.html"):
    s = f.read_text(encoding="utf-8", errors="replace")
    if MARK in s or "</head>" not in s:
        continue
    f.write_text(s.replace("</head>", HEAD + "</head>", 1), encoding="utf-8")
    n += 1
print(f"PWA: added to {n} pages, sw version {version}")
