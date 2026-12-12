"""Build reveal.js slide decks from the '## Teach' section of published notes.

Each deck is self-contained: quartz/static/slides/<slug>/index.html plus copies
of the images it uses. Images are resolved only from the staged, unblocked asset
index passed in by stage.py, so blocked folders can never reach a deck.
"""
import re, shutil, html
from pathlib import Path

TEACH_RE = re.compile(r"^(#{1,2})\s+Teach\s*$", re.M | re.I)
REFS_RE = re.compile(r"^(#{1,3})\s+References\s*$", re.M | re.I)
EMBED_RE = re.compile(r"!\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]")
LINK_RE = re.compile(r"(?<!!)\[\[([^\]|#^]+)(?:[#^][^\]|]*)?(?:\|([^\]]*))?\]\]")


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def section_after(text: str, start_re) -> str | None:
    """Text under a heading, up to the next heading of the same or higher level,
    or up to a References heading (so references never land inside the deck body)."""
    m = start_re.search(text)
    if not m:
        return None
    level = len(re.match(r"#+", m.group(0)).group(0))
    rest = text[m.end():]
    end = re.search(r"^(#{1,%d}\s|#{1,3}\s+References\s*$)" % level, rest, re.M | re.I)
    return rest[: end.start()] if end else rest


def quartz_slug(rel_path) -> str:
    """Approximate Quartz's page slug for a note path, e.g.
    'Topics/Lower Extremity X.md' -> 'topics/lower-extremity-x'."""
    parts = list(Path(rel_path).with_suffix("").parts)
    return "/".join(re.sub(r"[?#%&'\"]", "", x).replace(" ", "-").lower() for x in parts)


CALLOUT_TEACH_RE = re.compile(r"^>\s*\[!([\w-]+)\]([+-]?)[ \t]*(Teach[^\n]*)$", re.M | re.I)


def find_teach(text: str):
    """Locate the Teach section, written either as a heading ('# Teach' / '## Teach')
    or as a callout ('> [!abstract]- Teaching slides'). Returns a dict with
    start, end (character offsets in text), body (plain markdown), kind, or None."""
    c = CALLOUT_TEACH_RE.search(text)
    h = TEACH_RE.search(text)
    if c and (not h or c.start() < h.start()):
        end = c.end()
        body_lines = []
        rest = text[c.end():].split("\n")
        consumed = 0
        for i, ln in enumerate(rest):
            if i == 0 and ln == "":
                consumed += 1
                continue
            if ln.startswith(">"):
                body_lines.append(re.sub(r"^> ?", "", ln))
                consumed += 1
            else:
                break
        end = c.end() + sum(len(x) + 1 for x in rest[:consumed])
        return {"start": c.start(), "end": min(end, len(text)), "body": "\n".join(body_lines),
                "kind": "callout", "ctype": c.group(1), "title": c.group(3).strip()}
    if h:
        level = len(h.group(1))
        rest = text[h.end():]
        e = re.search(r"^(#{1,%d}\s|#{1,3}\s+References\s*$)" % level, rest, re.M | re.I)
        body = rest[: e.start()] if e else rest
        return {"start": h.start(), "end": h.end() + len(body), "body": body, "kind": "heading"}
    return None


STEP_RE = re.compile(r"^\s*%%\s*step\s*%%\s*$", re.M | re.I)
FRAG = ' <!-- .element: class="fragment" -->'


def apply_steps(slide: str) -> str:
    """A slide containing a line '%% step %%' (an Obsidian comment, hidden in reading
    view) reveals its bullets and images one at a time instead of all at once."""
    if not STEP_RE.search(slide):
        return slide
    out = []
    for ln in STEP_RE.sub("", slide).splitlines():
        if re.match(r"^\s*([-*+]|\d+\.)\s+\S", ln) or re.match(r"^\s*!\[", ln):
            ln = ln.rstrip() + FRAG
        out.append(ln)
    return "\n".join(out)


def split_slides(teach: str) -> list[str]:
    parts = re.split(r"^\s*---\s*$", teach, flags=re.M)
    return [p.strip() for p in parts if p.strip()]


def build_deck(note_path: Path, text: str, by_name: dict, out_root: Path, back_url: str) -> str | None:
    t = find_teach(text)
    if not t or not t["body"].strip():
        return None
    slides = split_slides(t["body"])
    # References stay on the topic page only; no references slide in the deck.

    title = note_path.stem
    slug = slugify(title)
    deck_dir = out_root / slug
    deck_dir.mkdir(parents=True, exist_ok=True)

    def embed(m):
        name = Path(m.group(1).strip()).name.lower()
        cands = by_name.get(name) or []
        if not cands:
            return ""
        src = cands[0]
        safe = slugify(src.stem) + src.suffix.lower()
        shutil.copy2(src, deck_dir / safe)
        return f"![]({safe})"

    sections = []
    for s in slides:
        s = EMBED_RE.sub(embed, s)
        s = LINK_RE.sub(lambda m: (m.group(2) or m.group(1)).strip(), s)
        # Citation markers like [1] or [1][2] mean nothing without a references slide.
        s = re.sub(r"[ \t]?(?:\[\d+(?:\s*[,\-–]\s*\d+)*\](?!\())+", "", s)
        s = apply_steps(s)
        s = s.replace("</textarea>", "&lt;/textarea&gt;")
        sections.append(
            '<section data-markdown><textarea data-template>\n' + s + '\n</textarea></section>'
        )

    page = TEMPLATE.replace("{{TITLE}}", html.escape(title)) \
                   .replace("{{BACK}}", html.escape(back_url)) \
                   .replace("{{SLIDES}}", "\n".join(sections))
    (deck_dir / "index.html").write_text(page, encoding="utf-8")
    return slug


TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>{{TITLE}} · Slides</title>
<link rel="stylesheet" href="../../reveal/reset.css">
<link rel="stylesheet" href="../../reveal/reveal.css">
<style>
  :root {
    --bg: #fbfbf9; --text: #18212b; --muted: #3d4752; --accent: #0e6b6b;
    --accent2: #c2560c; --line: #e4e7eb; --soft: rgba(14,107,107,0.08);
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #111417; --text: #eef1f4; --muted: #cfd6dd; --accent: #5cc8c2;
            --accent2: #f0a04b; --line: #2a3038; --soft: rgba(92,200,194,0.10); }
  }
  html, body, .reveal-viewport { background: var(--bg); }
  .reveal {
    font-family: Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    font-size: 34px; color: var(--text); line-height: 1.4;
  }
  .reveal .slides { text-align: left; }
  .reveal .slides section { padding: 0 1rem; }
  .reveal h1, .reveal h2, .reveal h3 {
    color: var(--accent); font-weight: 700; letter-spacing: -0.01em;
    margin: 0 0 0.6em; line-height: 1.15;
  }
  .reveal h3 { font-size: 1.45em; padding-bottom: 0.25em; border-bottom: 3px solid var(--accent); display: inline-block; }
  .reveal p, .reveal li { color: var(--text); }
  .reveal ul, .reveal ol { margin-left: 1.1em; }
  .reveal li { margin: 0.35em 0; }
  .reveal strong { color: var(--accent2); }
  .reveal a { color: var(--accent); }
  .reveal img {
    display: block; max-height: 40vh; max-width: 100%; margin: 0.4em 0;
    border-radius: 12px; border: 1px solid var(--line); background: #fff;
  }
  .reveal table { border-collapse: collapse; font-size: 0.72em; width: 100%; margin: 0.3em 0; }
  .reveal th { background: var(--soft); text-align: left; }
  .reveal th, .reveal td { padding: 0.45em 0.7em; border-bottom: 1px solid var(--line); vertical-align: top; }
  .reveal .controls { color: var(--accent); }
  .reveal .progress { color: var(--accent); height: 4px; }
  .reveal .slide-number { background: transparent; color: var(--muted); font-size: 16px; }
  .topbar {
    position: fixed; top: 0; left: 0; right: 0; z-index: 30;
    display: flex; justify-content: space-between; align-items: center;
    padding: 10px 16px; font: 15px/1.2 Inter, system-ui, sans-serif; color: var(--muted);
    pointer-events: none;
  }
  .topbar a {
    pointer-events: auto; color: var(--accent); text-decoration: none;
    padding: 6px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg);
  }
  .topbar .t { opacity: 0.8; max-width: 60vw; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  /* Landscape screens: a slide with an image and bullets goes side by side,
     image left, bullets right, so tall images are not shrunk to a thumbnail. */
  @media (min-aspect-ratio: 1/1) {
    .reveal .slides section:has(> p > img):has(> ul) {
      display: grid !important; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
      column-gap: 1.2em; align-content: start;
    }
    .reveal .slides section:has(> p > img):has(> ul) > h3 { grid-column: 1 / -1; justify-self: start; }
    .reveal .slides section:has(> p > img):has(> ul) > p:has(> img) { grid-column: 1; grid-row: 2 / span 3; margin: 0; }
    .reveal .slides section:has(> p > img):has(> ul) > :not(h3):not(p:has(> img)) { grid-column: 2; }
    .reveal .slides section:has(> p > img):has(> ul) img { max-height: 62vh; }
  }
  @media (max-width: 640px) {
    .reveal { font-size: 30px; }
    .reveal img { max-height: 38vh; }
    .reveal .slides section { padding-top: 2.2rem; }
    .topbar .t { display: none; }
  }
</style>
</head>
<body>
<div class="topbar"><a href="{{BACK}}">&larr; Full note</a><span class="t">{{TITLE}}</span></div>
<div class="reveal"><div class="slides">
{{SLIDES}}
</div></div>
<script src="../../reveal/reveal.js"></script>
<script src="../../reveal/plugin/markdown.js"></script>
<script>
  // Portrait phones get a tall canvas so text stays readable.
  const portrait = window.innerWidth < 700 && window.innerHeight > window.innerWidth;
  Reveal.initialize({
    hash: true, slideNumber: "c/t", progress: true, controls: true,
    center: false, transition: "slide",
    width: portrait ? 540 : 1000, height: portrait ? 960 : 720, margin: 0.06,
    scrollActivationWidth: null,  // keep real slides (swipe) on phones
    plugins: [ RevealMarkdown ]
  });
</script>
</body>
</html>
"""
