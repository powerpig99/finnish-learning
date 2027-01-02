#!/usr/bin/env python3
"""
Build the cross-site search index used by the hub (index.html).

The output is generated at deploy time and is not committed. Media guides are
read defensively: an unreadable or unexpectedly shaped guide is skipped with a
warning. `scripts/check_site.py` confirms in CI that every guide is covered.
Locally the hub builds the same index in the browser.

Usage: python3 scripts/build_search_index.py [--root DIR] [--out FILE]
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_REL = Path("media-notes/assets/search-index.js")
TAG_RE = re.compile(r"<[^>]+>")


def load_js(path: Path):
    text = path.read_text(encoding="utf-8")
    start = text.index("=", text.index("window.")) + 1
    value, _ = json.JSONDecoder().raw_decode(text[start:].lstrip())
    return value


def clean(value, limit: int = 220) -> str:
    if not isinstance(value, str):
        return ""
    text = re.sub(r"\s+", " ", html.unescape(TAG_RE.sub("", value))).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def first(item: dict, *keys: str, limit: int = 220) -> str:
    for k in keys:
        text = clean(item.get(k), limit)
        if text:
            return text
    return ""


def items(data: dict, key: str) -> list[dict]:
    value = data.get(key)
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def warn(msg: str) -> None:
    print(f"[search-index] warning: {msg}", file=sys.stderr)


class Index:
    def __init__(self):
        self.sources: list[dict] = []
        self.rows: list[list] = []

    def source(self, kind: str, label: str, href: str) -> int:
        self.sources.append({"kind": kind, "label": label, "href": href})
        return len(self.sources) - 1

    def add(self, src: int, kind: str, fi: str, en: str = "", extra: str = "", level: str = "", std: str = "") -> None:
        """Row layout: [source, kind, finnish, english, example, level, standard]."""
        if not fi:
            return
        extra = "" if extra == fi else extra
        std = "" if std in (fi, extra) else std
        row = [src, kind, fi, en, extra, level, std]
        while len(row) > 4 and not row[-1]:
            row.pop()
        self.rows.append(row)


def standard_of(item: dict, spoken: str = "spoken", standard: str = "standard") -> str:
    """Kirjakieli form, only when the guide itself shows it."""
    flag = item.get("show_standard", item.get("has_reduction", True))
    std = first(item, standard)
    return std if flag and std != first(item, spoken) else ""


def add_media(index: Index, path: Path, root: Path, catalog: dict) -> None:
    data = load_js(path)
    if not isinstance(data, dict):
        raise ValueError("payload is not an object")
    slug = path.parent.name
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    entry = {**meta, **catalog.get(slug, {})}
    label = first(entry, "short_title", "badge", "card_title") or slug
    src = index.source("media", label, (path.parent / "index.html").relative_to(root).as_posix())

    found = 0
    for key, kind in (("vocab", "vocab"), ("cultural", "culture")):
        for v in items(data, key):
            fi = first(v, "term", "finnish", "spoken")
            en = first(v, "meaning", "english", "translation")
            index.add(src, kind, fi, en, first(v, "spoken", "finnish", "standard"),
                      first(v, "level", limit=8), standard_of(v))
            found += bool(fi)
    for g in items(data, "grammar"):
        index.add(src, "grammar", first(g, "title", "term"), first(g, "summary", "tip", limit=160),
                  level=first(g, "level", limit=8))
    for d in items(data, "situational_drills"):
        index.add(src, "phrase", first(d, "model_spoken", "model_standard", "finnish"), first(d, "english"),
                  std=standard_of(d, "model_spoken", "model_standard"))
    if not found:
        for r in items(data, "reference_index"):
            index.add(src, "phrase", first(r, "term", "finnish"), first(r, "english"), first(r, "finnish"),
                      first(r, "level", limit=8), standard_of(r, "finnish"))


def build(root: Path) -> dict:
    index = Index()
    catalog: dict[str, dict] = {}
    try:
        raw = load_js(root / "media-notes" / "catalog.js")
        catalog = {str(e.get("slug")): e for e in raw if isinstance(e, dict)}
    except Exception as exc:  # noqa: BLE001
        warn(f"media catalog unavailable: {exc}")

    order = {slug: i for i, slug in enumerate(catalog)}
    paths = sorted(root.glob("media-notes/*/data.js"), key=lambda p: (order.get(p.parent.name, 10**6), p.parent.name))
    for path in paths:
        if not (path.parent / "index.html").exists():
            continue
        try:
            add_media(index, path, root, catalog)
        except Exception as exc:  # noqa: BLE001
            warn(f"skipped {path}: {exc}")
    return {"version": 1, "sources": index.sources, "rows": index.rows}


def render(root: Path) -> str:
    data = build(root)
    return "window.FINNISH_SEARCH_INDEX = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    out = args.out or args.root / OUT_REL
    data = build(args.root)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "window.FINNISH_SEARCH_INDEX = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    print(f"Search index: {len(data['rows'])} entries from {len(data['sources'])} sources -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
