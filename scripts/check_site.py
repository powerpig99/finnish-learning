#!/usr/bin/env python3
"""
Read-only checks for the hub and media guides (stdlib only).

Confirms that generated data.js, index.html and catalog.js match their sources,
that every audio clip and asset exists, and that the search index covers every guide.
Content and copyright validation lives in `build_media_notes.py --verify-only`.
"""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_media_notes as build  # noqa: E402
import build_search_index  # noqa: E402
import media_notes_quality as quality  # noqa: E402

ROOT = build.ROOT


def check_page(page: Path, errors: list[str]) -> None:
    html = page.read_text(encoding="utf-8")
    for ref in re.findall(r'<(?:script|link)[^>]+(?:src|href)="([^"]+)"', html):
        if re.match(r"(https?:|data:)", ref):
            continue
        if not (page.parent / ref).exists():
            errors.append(f"{page.relative_to(ROOT)}: missing asset {ref}")


def same(path: Path, expected: str) -> bool:
    return path.exists() and path.read_text(encoding="utf-8") == expected


def main() -> int:
    errors: list[str] = []
    keys: set[str] = set()
    slugs: set[str] = set()
    clips = 0
    for name in quality.guide_modules():
        mod = importlib.import_module(name)
        slug = mod.META["slug"]
        slugs.add(slug)
        hint = f"run `uv run --directory media-track python ../scripts/build_media_notes.py {slug}`"
        try:
            jobs, payload = build.build_audio_and_payload(mod)
        except (AssertionError, KeyError) as exc:
            errors.append(f"{slug}: cannot build ({exc!r})")
            continue
        out = ROOT / "media-notes" / slug
        if not same(out / "data.js", build.render_data_js(payload)):
            errors.append(f"{slug}: data.js is out of date; {hint}")
        if not same(out / "index.html", build.render_shell_html(payload["meta"])):
            errors.append(f"{slug}: index.html is out of date; {hint}")
        missing = build.missing_audio_clips(jobs, out / "audio")
        if missing:
            errors.append(f"{slug}: {len(missing)} missing audio file(s), e.g. {missing[:3]}")
        clips += len(jobs)
        key = mod.META.get("storage_key", "")
        if not re.fullmatch(r"finnish_media_[\w.-]{1,100}", key, re.ASCII):
            errors.append(f"{slug}: storage_key {key!r} must look like finnish_media_<name>")
        if key in keys:
            errors.append(f"{slug}: duplicate storage key {key}")
        keys.add(key)

    if not slugs:
        errors.append("no scripts/media_*_data.py found")
    for data_js in (ROOT / "media-notes").glob("*/data.js"):
        if data_js.parent.name not in slugs:
            errors.append(f"{data_js.parent.name}: published guide has no source module")
    if not errors and not same(ROOT / "media-notes" / "catalog.js", build.render_catalog()):
        errors.append("media-notes/catalog.js is out of date; run `python3 scripts/build_media_notes.py --catalog-only`")
    check_page(ROOT / "index.html", errors)
    for asset in ("app.js", "hub.js", "styles.css"):
        if not (ROOT / "media-notes" / "assets" / asset).exists():
            errors.append(f"missing media-notes/assets/{asset}")

    covered = len(build_search_index.build(ROOT)["sources"])
    if covered != len(slugs):
        errors.append(f"search index covers {covered} of {len(slugs)} guides")

    for e in errors:
        print(f"ERROR: {e}", file=sys.stderr)
    print("FAILED" if errors else f"All site checks passed: {len(slugs)} guides, {clips} audio clips.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
