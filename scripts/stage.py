#!/usr/bin/env python3
"""Stage only publish:true notes from the Obsidian vault into Quartz content/.

Hard rules:
- Never enter Private/, Daily Notes/, Hermes-Automation/, Templates/, or any dot-folder.
  These are skipped by name before being opened, at every level of the vault.
- Only notes whose frontmatter has publish: true are copied.
- Only files a published note embeds or links to are copied, and only if they
  live outside the blocked folders.
- If anything looks like patient identifiers, the run stops and nothing is staged.
"""
import os, re, sys, shutil, argparse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slides as slidegen

SITE = Path(__file__).resolve().parent.parent
BLOCKED = {"private", "daily notes", "hermes-automation", "templates"}
# Source documents (journal PDFs, Office files, recordings) are never published,
# even if a published note links to them.
NEVER_PUBLISH_EXT = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".epub",
                     ".m4a", ".mp3", ".wav", ".mp4", ".mov", ".zip"}
DEFAULT_VAULT = Path.home() / "SynologyDrive/Academic/Obsidian"

FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
PUB_RE = re.compile(r'^publish:\s*["\']?true["\']?\s*$', re.M | re.I)
WIKI_RE = re.compile(r"!?\[\[([^\]|#^]+)(?:[#^][^\]|]*)?(?:\|[^\]]*)?\]\]")
MDLINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")

PHI_PATTERNS = [
    (re.compile(r"\bMRN\b", re.I), "MRN"),
    (re.compile(r"\bmedical record (number|no)\b", re.I), "medical record number"),
    (re.compile(r"\b(DOB|date of birth)\b", re.I), "DOB"),
    (re.compile(r"\bCSN\b|\bFIN\b|\baccount number\b", re.I), "encounter/account number"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "SSN-like number"),
    (re.compile(r"(?<![\d.])\d{8,10}(?![\d.])"), "8-10 digit number (possible MRN)"),
    (re.compile(r"\b(room|bed)\s*#?\s*\d+[A-Z]?\b", re.I), "room/bed number"),
]

def blocked(part: str) -> bool:
    return part.startswith(".") or part.lower() in BLOCKED

def walk(vault: Path):
    """Yield every file outside blocked folders. Blocked folders are never entered."""
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if not blocked(d)]
        for f in files:
            if not f.startswith("."):
                yield Path(root) / f

def base_path() -> str:
    """'/teaching' from baseUrl 'nescionesum.github.io/teaching' in quartz.config.yaml."""
    cfg = (SITE / "quartz.config.yaml").read_text()
    m = re.search(r"^\s*baseUrl:\s*([^\s#]+)", cfg, re.M)
    url = m.group(1).strip("\"'") if m else ""
    path = url.split("/", 1)[1] if "/" in url else ""
    return ("/" + path.strip("/")) if path else ""

def collapse_teach(text: str) -> str:
    """On the topic page, show the Teach section as a callout that starts closed.
    Works whether the note writes it as a heading or already as a callout.
    The vault note is unchanged; the slide deck is built from the original text."""
    t = slidegen.find_teach(text)
    if not t:
        return text
    if t["kind"] == "callout":
        seg = text[t["start"]:t["end"]]
        first, _, rest = seg.partition("\n")
        first = f"> [!{t['ctype']}]- {t['title']}"
        return text[: t["start"]] + first + "\n" + rest + text[t["end"]:]
    lines = t["body"].strip("\n").splitlines()
    callout = "> [!abstract]- Teaching slides (outline)\n" + "\n".join(
        ("> " + ln) if ln.strip() else ">" for ln in lines)
    return text[: t["start"]] + callout + "\n\n" + text[t["end"]:]


def site_url() -> str:
    """'https://nescionesum.github.io/teaching' from baseUrl in quartz.config.yaml."""
    cfg = (SITE / "quartz.config.yaml").read_text()
    m = re.search(r"^\s*baseUrl:\s*([^\s#]+)", cfg, re.M)
    url = m.group(1).strip("\"'").rstrip("/") if m else ""
    return url if url.startswith("http") else "https://" + url

def is_published(text: str) -> bool:
    m = FM_RE.match(text)
    return bool(m and PUB_RE.search(m.group(1)))

URL_RE = re.compile(r"https?://[^\s)\]>]+", re.I)

def strip_code(text: str) -> str:
    """Remove code blocks and URLs before the identifier scan.
    Digits inside URLs (PubMed IDs, DOIs, guideline IDs) are not patient data."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = URL_RE.sub("URL", text)
    # File names inside [[links]] and ![[embeds]] (e.g. a downloaded GIF named
    # with a date) are not patient data.
    text = re.sub(r"!?\[\[[^\]]*\]\]", "LINK", text)
    # DOIs written as text (doi:10.1097/aap.0b013e3182030648) are citations, not patient data.
    return re.sub(r"(?i)\b(doi:\s*)?10\.\d{4,9}/\S+", "DOI", text)

def unlink_unpublished(text: str, published: set) -> str:
    """Turn [[links]] to notes that are not published into plain text,
    so residents never hit a dead link. Embeds (![[...]]) are left alone."""
    def repl(m):
        target, alias = m.group(1).strip(), m.group(2)
        if Path(target).stem.lower() in published or Path(target).suffix:
            return m.group(0)
        return alias[1:] if alias else target
    return re.sub(r"(?<!!)\[\[([^\]|#^]+)(?:[#^][^\]|]*)?(\|[^\]]*)?\]\]", repl, text)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", default=os.environ.get("VAULT", str(DEFAULT_VAULT)))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    vault = Path(args.vault).expanduser().resolve()
    if not vault.is_dir():
        sys.exit(f"Vault not found: {vault}")

    notes, by_name = [], {}
    for p in walk(vault):
        by_name.setdefault(p.name.lower(), []).append(p)
        if p.suffix.lower() != ".md":
            by_name.setdefault(p.stem.lower(), []).append(p)
        if p.suffix.lower() == ".md":
            try:
                t = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if is_published(t):
                notes.append((p, t))

    problems, assets, warnings = [], set(), []
    html_pages = set()  # standalone HTML (infographics): published as their own pages
    published_names = {p.stem.lower() for p, _ in notes}
    for p, t in notes:
        rel = p.relative_to(vault)
        body = strip_code(t)
        for rx, label in PHI_PATTERNS:
            for m in rx.finditer(body):
                line = body[:m.start()].count("\n") + 1
                problems.append(f"{rel}:{line}: {label}: '{m.group(0)}'")
        for target in WIKI_RE.findall(t) + MDLINK_RE.findall(t):
            target = target.strip()
            if re.match(r"^[a-z]+://", target, re.I) or target.startswith("#"):
                continue
            name = Path(target.replace("%20", " ")).name.lower()
            # A link with no extension means a note: prefer "<name>.md" over an
            # infographic or image that happens to share the name.
            if Path(name).suffix:
                cands = by_name.get(name) or []
            else:
                cands = by_name.get(name + ".md") or by_name.get(name) or []
            if not cands:
                warnings.append(f"{rel}: link/embed not found outside blocked folders: {target}")
                continue
            md = [x for x in cands if x.suffix.lower() == ".md"]
            c = md[0] if md else cands[0]
            if not Path(target).suffix and c.suffix.lower() != ".md":
                # [[Adductor Canal Block]] with no note of that name only matches an
                # infographic by filename. Treat it as an unpublished note, not an asset.
                warnings.append(f"{rel}: links to unpublished note (shown as plain text): {target}")
                continue
            if c.suffix.lower() == ".md":
                if c.stem.lower() not in published_names:
                    # Excalidraw drawings: publish the exported image if one exists.
                    for ext in (".svg", ".png"):
                        img = c.with_suffix(ext)
                        if img.exists():
                            assets.add(img)
                            break
                    else:
                        warnings.append(f"{rel}: links to unpublished note (shown as plain text): {c.stem}")
            elif c.suffix.lower() in (".html", ".htm"):
                html_pages.add(c)
            elif c.suffix.lower() in NEVER_PUBLISH_EXT:
                warnings.append(f"{rel}: not publishing {c.suffix} file (source documents stay private): {c.name}")
            else:
                assets.add(c)

    for h in sorted(html_pages):
        raw = h.read_text(encoding="utf-8", errors="replace")
        txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
        txt = strip_code(re.sub(r"<[^>]+>", " ", txt))
        for rx, label in PHI_PATTERNS:
            for m in rx.finditer(txt):
                problems.append(f"{h.relative_to(vault)}: {label}: '{m.group(0)}'")

    for f in [p for p, _ in notes] + sorted(assets) + sorted(html_pages):
        if any(blocked(part) for part in f.relative_to(vault).parts[:-1]):
            sys.exit(f"STOP: blocked path reached staging list: {f}")

    print(f"Published notes: {len(notes)}")
    for p, _ in notes:
        print("  +", p.relative_to(vault))
    for h in sorted(html_pages):
        print("  + page:", h.relative_to(vault))
    print(f"Assets: {len(assets)}")
    for a in sorted(assets):
        print("  +", a.relative_to(vault))
    for w in warnings:
        print("WARN:", w)
    if problems:
        print("\nPossible patient identifiers found. Nothing was staged:")
        for x in problems:
            print("  !", x)
        print("Fix the note, or if it is a false alarm, reword it.")
        sys.exit(1)
    if args.dry_run:
        print("\nDry run only. content/ not changed.")
        return

    content = SITE / "content"
    if content.exists():
        shutil.rmtree(content)
    shutil.copytree(SITE / "site-pages", content)
    # Fill the home page topic list automatically from the published notes.
    idx = content / "index.md"
    if idx.exists():
        items = []
        for p, t in sorted(notes, key=lambda x: x[0].stem.lower()):
            m = FM_RE.match(t)
            desc = ""
            if m:
                d = re.search(r'^description:\s*["\']?(.+?)["\']?\s*$', m.group(1), re.M)
                desc = d.group(1) if d else ""
            items.append(f"- [[{p.stem}]]" + (f": {desc}" if desc else ""))
        idx.write_text(idx.read_text().replace("<!-- TOPICS -->", "\n".join(items) or "No topics published yet."))
    # Slide decks from each note's "## Teach" section.
    base = base_path()
    deck_root = SITE / "quartz" / "static" / "slides"
    if deck_root.exists():
        shutil.rmtree(deck_root)
    deck_root.mkdir(parents=True)
    safe_index = {k: [c for c in v if c in assets or c.suffix.lower() != ".md"] for k, v in by_name.items()}
    page_root = SITE / "quartz" / "static" / "pages"
    if page_root.exists():
        shutil.rmtree(page_root)
    page_root.mkdir(parents=True)
    page_urls = {}
    for h in sorted(html_pages):
        fname = slidegen.slugify(h.stem) + ".html"
        shutil.copy2(h, page_root / fname)
        page_urls[h.name.lower()] = f"{site_url()}/static/pages/{fname}"

    def html_buttons(text: str) -> str:
        def repl(m):
            name = Path(m.group(1).strip()).name.lower()
            url = page_urls.get(name)
            if not url:
                return m.group(0)
            label = Path(m.group(1).strip()).stem
            return (f'<a class="present-btn alt" href="{url}" data-router-ignore data-no-popover>'
                    f'Open infographic: {label}</a>')
        return re.sub(r"!?\[\[([^\]|#]+\.html?)(?:\|[^\]]*)?\]\]", repl, text, flags=re.I)

    allowed_embeds = {a.name.lower() for a in assets} | {a.stem.lower() for a in assets}

    def drop_unpublished_embeds(text: str, allowed: set) -> str:
        """Remove ![[embeds]] of anything not being published (images in blocked
        folders, blocks from unpublished notes), so the page shows no broken embeds."""
        def repl(m):
            target = m.group(1).strip()
            nm = Path(target).name.lower()
            return m.group(0) if (nm in allowed or Path(nm).stem in allowed) else ""
        return re.sub(r"!\[\[([^\]|#^]+)(?:[#^][^\]|]*)?(?:\|[^\]]*)?\]\]", repl, text)

    for p, t in notes:
        rel = p.relative_to(vault)
        slug = slidegen.build_deck(p, t, safe_index, deck_root, back_url=f"{base}/{slidegen.quartz_slug(rel)}")
        out = unlink_unpublished(t, published_names)
        if slug:
            # Full https URL so Quartz does not rewrite it as an internal note link,
            # and data-router-ignore so Quartz's in-page navigation lets the browser load it.
            btn = (f'<a class="present-btn" href="{site_url()}/static/slides/{slug}/" '
                   f'data-router-ignore data-no-popover>&#9654; Present slides</a>\n\n')
            tt = slidegen.find_teach(out)
            if tt:
                out = out[: tt["start"]] + btn + out[tt["start"]:]
            print(f"  slides: {rel} -> /static/slides/{slug}/")
        out = collapse_teach(out)
        out = html_buttons(out)
        out = drop_unpublished_embeds(out, allowed_embeds)
        dest = content / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(out, encoding="utf-8")
    for f in sorted(assets):
        dest = content / f.relative_to(vault)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)

    for f in content.rglob("*"):
        if any(blocked(part) for part in f.relative_to(content).parts):
            sys.exit(f"STOP: blocked path found in content/: {f}")
    print(f"\nStaged into {content}")

if __name__ == "__main__":
    main()
