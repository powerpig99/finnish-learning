#!/usr/bin/env python3
"""
Quality helpers for `build_media_notes.py`:

- Ear-drill option length balance and audio-leak checks (hard validation).
- The additive `show_standard` flag: the kirjakieli line is shown whenever the spoken
  line has a real puhekieli form and hidden only for pure paraphrases.
- CEFR-style level tags (B1 / B2 / C1) for an intermediate learner, stored in
  `media_levels.json` so builds and CI need only the standard library.
- Advisories for vocab volume, rare words, cross-guide near-duplicates and
  words that fi-FI-NooraNeural tends to mispronounce.

Refresh stored levels after adding or editing vocab terms (uses media-track's
Voikko + wordfreq frequency data):
  uv run --directory media-track python ../scripts/media_notes_quality.py
"""

from __future__ import annotations

import argparse
import difflib
import importlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent
LEVELS_PATH = SCRIPTS_DIR / "media_levels.json"
LEVELS = ("B1", "B2", "C1")

# ---------------------------------------------------------------- ear drills

MAX_LONGEST_SHARE = 0.6
MAX_MEAN_LENGTH_RATIO = 1.25
MIN_DRILLS_FOR_BALANCE = 4


def option_length_stats(drills: list[dict]) -> dict:
    """How often the correct option is strictly the longest, and its mean length ratio."""
    total = longest = 0
    ratios: list[float] = []
    for d in drills:
        opts, corr = d.get("options"), d.get("correct")
        if not isinstance(opts, list) or len(opts) < 2 or not isinstance(corr, int) or not 0 <= corr < len(opts):
            continue
        lens = [len(str(o).strip()) for o in opts]
        others = [n for i, n in enumerate(lens) if i != corr]
        total += 1
        longest += lens[corr] > max(others)
        ratios.append(lens[corr] / max(1.0, sum(others) / len(others)))
    return {
        "total": total,
        "longest": longest,
        "share": longest / total if total else 0.0,
        "ratio": sum(ratios) / total if total else 1.0,
    }


def check_option_balance(drills: list[dict]) -> list[str]:
    s = option_length_stats(drills)
    if s["total"] < MIN_DRILLS_FOR_BALANCE:
        return []
    errors = []
    hint = "shorten correct answers, move detail into 'explain', and give distractors similar length"
    if s["share"] > MAX_LONGEST_SHARE:
        errors.append(
            f"EAR_DRILLS: correct option is strictly the longest in {s['longest']}/{s['total']} drills "
            f"(max {MAX_LONGEST_SHARE:.0%}); {hint}"
        )
    if s["ratio"] > MAX_MEAN_LENGTH_RATIO:
        errors.append(
            f"EAR_DRILLS: correct options average {s['ratio']:.2f}x the distractor length "
            f"(max {MAX_MEAN_LENGTH_RATIO}); {hint}"
        )
    return errors


_TOK_RE = re.compile(r"[a-zäöåéšž]+|\d+")


def _norm(text: str) -> str:
    return (text or "").replace("’", "'").lower().strip()


def _toks(text: str) -> list[str]:
    return _TOK_RE.findall(_norm(text))


def question_leaks(drill: dict) -> list[str]:
    """Finnish words from the audio that the question quotes before the learner answers."""
    heard = {w for w in _toks(f"{drill.get('spoken', '')} {drill.get('standard', '')}") if len(w) > 2}
    question = (drill.get("question") or "").replace("’", "'")
    quoted = {w for q in re.findall(r"(?:^|[\s(])['\"‘“]([^\"“”]+?)['\"”](?=$|[\s.,?!:;)])", question) for w in _toks(q)}
    return [w for w in _toks(question) if w in heard and (w in quoted or re.search("[äö]", w))]


def check_question_leaks(drills: list[dict]) -> list[str]:
    return [f"EAR_DRILLS {d.get('id')}: question quotes the audio ({', '.join(hit)})"
            for d in drills if (hit := question_leaks(d))]


# ------------------------------------------------------- puhekieli / kirjakieli

# Swaps between two neutral words. A `standard` line that differs only by these
# (or by punctuation and word order) is a paraphrase and adds nothing for the learner.
_NEUTRAL_SWAPS = {
    "ihan": {"aivan", "täysin", "todella", "oikein", "hyvin", "melko"},
    "aivan": {"ihan", "täysin"},
    "aika": {"melko", "varsin", "kohtalaisen", "suhteellisen"},
    "vähän": {"hieman", "hiukan", "jonkin"},
    "hiukan": {"hieman", "vähän"},
    "yhtään": {"lainkaan", "ollenkaan"},
    "ollenkaan": {"lainkaan"},
    "iso": {"suuri"}, "isot": {"suuret"}, "ison": {"suuren"}, "isoa": {"suurta"},
    "isoja": {"suuria"}, "isossa": {"suuressa"}, "isoista": {"suurista"}, "isompi": {"suurempi"},
    "kun": {"koska"},
    "koska": {"kun"},
    "jottei": {"ettei"},
    "ikinä": {"koskaan"},
    "tasan": {"täsmälleen", "tarkalleen"},
    "äkkiä": {"nopeasti"},
    "menee": {"kulkee"},
    "päälle": {"mielelle"},
    "hurjasti": {"suuresti"},
    "ihmeempää": {"kummempaa"},
    "sekunnin": {"hetken"},
    "sekunti": {"hetki"},
    "mahtava": {"hieno"},
}


def is_paraphrase(spoken: str, standard: str) -> bool:
    """True when the two lines differ only in punctuation, word order or neutral synonyms.

    Everything else counts as a genuine puhekieli/kirjakieli contrast: reduced forms
    (mä, oon, ollu), spoken grammar (me mennään, ne tulee) and colloquial vocabulary
    (ratikka, biisi).
    """
    a, b = _toks(spoken), _toks(standard)
    if Counter(a) == Counter(b):
        return True
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag != "replace" or i2 - i1 != j2 - j1:
            return False
        if any(y not in _NEUTRAL_SWAPS.get(x, ()) for x, y in zip(a[i1:i2], b[j1:j2])):
            return False
    return True


def show_standard(item: dict, spoken_key: str = "spoken", standard_key: str = "standard") -> bool:
    """Explicit `show_standard` in the source wins; otherwise hide only pure paraphrases."""
    spoken, standard = item.get(spoken_key) or "", item.get(standard_key) or ""
    if not standard.strip() or spoken.strip() == standard.strip():
        return False
    if "show_standard" in item:
        return bool(item["show_standard"])
    return not is_paraphrase(spoken, standard)


# ------------------------------------------------------------- term handling

_PLACEHOLDERS = {
    "joku", "jokin", "jonkun", "jonkin", "jotakuta", "jotakin", "jotain", "johonkin", "johonkuhun",
    "jossakin", "jossain", "jostakin", "jostain", "joltakulta", "jollekin", "jollekulle", "jollakin",
    "jollain", "joltakin", "joksikin", "jonakuna", "jonakin", "ketä", "x", "y",
}
_LIGHT = {
    "olla", "on", "oli", "ei", "ja", "tai", "vai", "että", "kun", "kuin", "niin", "se", "sen", "sitä",
    "siinä", "siitä", "siihen", "sillä", "tämä", "minä", "minun", "mun", "mä", "sä", "ihan", "tehdä",
    "ottaa", "saada", "mennä", "tulla", "pitää", "antaa", "panna", "laittaa", "inf", "px", "colloq",
    "pl", "vs", "ill", "ela", "ine", "ade", "abl", "all", "gen", "ptv", "tra", "ess", "obj", "nom",
}


def _strip_parens(term: str) -> str:
    t = _norm(term)
    out = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", t)
    out = re.sub(r"\s\+\s.*$", " ", out)
    return out if _toks(out) else re.sub(r"[()\[\]]", " ", t)


def term_variants(term: str) -> list[str]:
    parts = re.split(r"\s*/\s*|\s+&\s+|\s+vs\.?\s+|\s*=\s*|\s*;\s*|\s+→\s+", _strip_parens(term))
    return [p.strip() for p in parts if _toks(p)] or [_norm(term)]


def normalize_term(variant: str) -> str:
    """Key for near-duplicate detection: no rection placeholders or punctuation."""
    toks = _toks(variant)
    kept = [t for t in toks if t not in _PLACEHOLDERS]
    return " ".join(kept or toks)


def term_keys(term: str) -> set[str]:
    variants = term_variants(term)
    # "kiva / hyvä meininki": a bare word beside a phrase is not a separate expression.
    multi = any(len(_toks(v)) > 1 for v in variants)
    if multi:
        variants = [v for v in variants if len(_toks(v)) > 1]
    return {k for k in (normalize_term(v) for v in variants) if k}


# ------------------------------------------------------------------- levels

# Lemma-level Zipf (surface frequencies of all inflected forms summed).
B1_MIN_ZIPF = 4.4    # roughly the 3,000 most common lemmas, the same size as media-track's seed
B2_MIN_ZIPF = 3.5    # roughly the 10,000 most common lemmas
RARE_ZIPF = 2.2      # media-track's strict_i_plus_1 floor
VOCAB_CEILING = 60
_FORMAL_RE = re.compile(r"literary|elevated|formal|academic|legal|admin|philosoph|bookish|archaic|c1", re.I)
_CORE_RE = re.compile(r"essential|core|universal|high-roi|high-frequency|must-know", re.I)
_IDIOM_RE = re.compile(r"idiom|proverb|saying|figurative", re.I)


class FreqIndex:
    """Lemma frequencies from wordfreq, with inflected forms summed through Voikko."""

    def __init__(self):
        sys.path.insert(0, str(ROOT / "media-track" / "src"))
        from wordfreq import top_n_list, zipf_frequency
        from fi_media.pos_map import clean_finnish_lemma, get_voikko

        self._zipf, self._clean, self._v = zipf_frequency, clean_finnish_lemma, get_voikko()
        agg: Counter = Counter()
        for w in top_n_list("fi", 150000):
            z = zipf_frequency(w, "fi")
            bases = self._bases(w)
            if w in bases:
                bases = {w}
            for b in bases:
                agg[b] += 10 ** (z - 9) / len(bases)
        self.agg = {k: math.log10(f) + 9 for k, f in agg.items()}

    def _bases(self, w: str) -> set[str]:
        anas = self._v.analyze(w) or self._v.analyze(w.capitalize())
        return {self._clean(a["BASEFORM"]) for a in anas
                if a.get("CLASS") not in ("etunimi", "sukunimi", "paikannimi", "nimi", "lyhenne")}

    def lookup(self, w: str) -> float:
        surface = float(self._zipf(w, "fi"))
        bases = self._bases(w)
        if w in bases:
            bases = {w}
        lemma = max(bases, key=lambda b: (self.agg.get(b, 0.0), b)) if bases else w
        score = max(surface, self.agg.get(lemma, 0.0))
        if score >= 4.3:
            return score
        # Transparent compounds and derivations are easier than their own frequency suggests.
        for parts in self._splits(lemma):
            scores = [self._part(p) for p in parts]
            if scores and all(x > 0 for x in scores):
                score = max(score, min(min(scores) - 1.0 - 0.2 * max(0, len(scores) - 2), 4.3))
        return score

    def _part(self, cands: tuple[str, ...]) -> float:
        best = 0.0
        for p in cands:
            forms = {p, *self._bases(p)}
            if p.endswith("s"):
                forms.add(p[:-1] + "nen")  # irtisanoutumis- → irtisanoutuminen
            best = max([best, *(max(self.agg.get(c, 0.0), float(self._zipf(c, "fi"))) for c in forms)])
        return best

    def _splits(self, lemma: str) -> list[list[tuple[str, ...]]]:
        """Candidate decompositions; each component lists the forms worth looking up."""
        if "-" in lemma:
            return [[(p,) for p in lemma.split("-") if len(p) > 1]]
        anas = self._v.analyze(lemma)
        out = [compound_components(lemma, a.get("WORDBASES", "")) for a in anas]
        if not anas:
            for pre in ("yli", "ali", "jälki", "esi", "promo", "super", "mega"):
                if lemma.startswith(pre) and self._bases(lemma[len(pre):]):
                    out.append([(lemma[len(pre):],)])
        return out


def compound_components(lemma: str, wordbases: str) -> list[tuple[str, ...]]:
    """Components of a Voikko WORDBASES string, with derivational suffixes kept attached.

    "+yrit(yrittää)+ys(+ys)+sala(sala)+isu(+inen)+us(+us)" gives two components.
    A bare prefix such as "+epä" is ignored.
    """
    comps: list[list] = []  # [start, end, base]
    pos = 0
    for seg, base in re.findall(r"\+([^+()]+)(?:\(([^)]*)\))?", wordbases):
        if comps and (base.startswith("+") or (not base and comps[-1][2] and seg in ("lli", "ma", "mä", "i", "n"))):
            comps[-1][1] = pos + len(seg)
        else:
            comps.append([pos, pos + len(seg), base])
        pos += len(seg)
    if comps:
        comps[-1][1] = len(lemma)
    out: list[tuple[str, ...]] = []
    for i, (a, b, base) in enumerate(comps):
        surface = lemma[a:b]
        if "=" in base:
            out += [(x,) for x in base.split("=")]
        elif base:
            out.append((surface, base))
        elif len(surface) > 4 or i == len(comps) - 1:
            out.append((surface,))
    return [] if out == [(lemma, lemma)] else out


def term_frequency(term: str, lex) -> tuple[float | None, str, int]:
    """(Zipf of the rarest content word, that word, number of content words)."""
    variants = term_variants(term)
    # "kantsi (= ei kannata)": the gloss in parentheses can reveal a common equivalent.
    glosses = re.findall(r"\(=\s*([^)]+)\)", _norm(term))
    paired = "&" in term
    best = None
    for variant in variants + glosses:
        words = [w for w in re.findall(r"[a-zäöåéšž]+(?:'[a-zäöå]+)?(?:-[a-zäöåéšž]+)*", variant)
                 if w not in _PLACEHOLDERS and len(w) > 1]
        content = [w for w in words if w not in _LIGHT] or words
        if not content:
            continue
        z, w = min((lex.lookup(w), w) for w in content)
        if variant in glosses:
            z = min(z, B1_MIN_ZIPF - 0.1)  # a common equivalent helps, but the slang form is still new
        if best is None or (z < best[0] if paired and variant not in glosses else z > best[0]):
            best = (z, w, len(content))
    return best or (None, "", 0)


def vocab_level(item: dict, lex) -> dict:
    z, word, n = term_frequency(item.get("term", ""), lex)
    register, pos = item.get("register", ""), item.get("pos", "")
    z = z or 0.0
    idx = 0 if z >= B1_MIN_ZIPF else 1 if z >= B2_MIN_ZIPF else 2
    idiom = bool(_IDIOM_RE.search(pos) or _IDIOM_RE.search(register))
    if idiom or n >= 2:
        # Multiword expressions are harder than their commonest parts suggest,
        # and rare fixed forms (kutinsa) overstate difficulty.
        if idx == 0 and (idiom or z < 5.2):
            idx = 1
        elif idx == 2 and idiom and z >= 2.8:
            idx = 1
    if _CORE_RE.search(register) and idx > 0 and z >= (B1_MIN_ZIPF, B2_MIN_ZIPF)[idx - 1] - 0.4:
        idx -= 1
    if _FORMAL_RE.search(register) and idx < 2:
        idx += 1
    rec: dict = {"term": item.get("term", ""), "level": LEVELS[idx]}
    if word:
        rec["zipf"] = round(z, 2)
        rec["word"] = word
    return rec


_GRAMMAR_RULES = (
    ("C1", r"participial|participle (construction|modifier)|agent participle|necessive|referatiivi|concessive|"
           r"instructive|final[- ](clause|infinitive)|purpose clause|-akseen|temporal clause|lauseenvastike|"
           r"potential mood|zero-person|nollapersoona|-maton|passive (present |past )?participle|"
           r"-ttava|-tavissa|2nd infinitive|formal necessity|saati sitten|dialect|momentane|outsourcing"),
    ("B1", r"1st-person plural|passive (verb form |form )?(for|with|as) '?me|spoken pronouns|short(ened)? pronouns|"
           r"singular verb|plural subjects|plural agreement|dropped possessive|without suffixes|question clitic|"
           r"clipped question|yes/no question|question contraction|fused|colloquial question|spoken question|"
           r"vowel assimilation|truncated past participle|discourse marker|pragmatic glue|verb contraction|"
           r"reductions|finglish|soft conditional|clipped conditional|passive 'me'|me \+ passive|dropped final -i|"
           r"'i'-drop|spoken plural partitive|partitive plural contraction|clipped case|colloquial 'että'|"
           r"short(ened)? 3rd|3rd-infinitive (shortcut|shortening|contraction)|truncated 3rd|quotative|"
           r"small-talk|'-päin'|experiencer adessive"),
)


def grammar_level(grp: dict) -> str:
    """Fallback guess from the title; set `level` on the pattern to override it."""
    text = _norm(grp.get("title", ""))
    for level, pattern in _GRAMMAR_RULES:
        if re.search(pattern, text):
            return level
    return "B2"


_LEVELS_CACHE: dict | None = None


def load_levels() -> dict:
    global _LEVELS_CACHE
    if _LEVELS_CACHE is None:
        _LEVELS_CACHE = json.loads(LEVELS_PATH.read_text(encoding="utf-8")) if LEVELS_PATH.exists() else {}
    return _LEVELS_CACHE


_FREQ_CACHE = None


def _local_freq():
    """Frequency index when media-track's dependencies are importable, else None."""
    global _FREQ_CACHE
    if _FREQ_CACHE is None:
        try:
            _FREQ_CACHE = FreqIndex()
        except Exception as exc:  # noqa: BLE001 - missing deps or Voikko must not break a build
            if not isinstance(exc, ImportError):
                print(f"  [levels] frequency data unavailable: {exc}", file=sys.stderr)
            _FREQ_CACHE = False
    return _FREQ_CACHE or None


def grammar_key(grp: dict, idx: int) -> str:
    return str(grp.get("id") or f"g{idx + 1:02d}")


def resolve_vocab(slug: str, item: dict) -> dict:
    stored = load_levels().get(slug, {}).get("vocab", {}).get(item.get("id", ""))
    if stored and stored.get("term") == item.get("term"):
        rec = dict(stored)
    else:
        rec = {}
    if item.get("level") in LEVELS:
        rec["level"] = item["level"]
    return rec


def resolve_grammar(slug: str, grp: dict, idx: int) -> str:
    if grp.get("level") in LEVELS:
        return grp["level"]
    stored = load_levels().get(slug, {}).get("grammar", {}).get(grammar_key(grp, idx))
    return stored if stored in LEVELS else grammar_level(grp)


# ---------------------------------------------------------------- advisories


def guide_modules() -> list[str]:
    return sorted(p.stem for p in SCRIPTS_DIR.glob("media_*_data.py"))


_INDEX_CACHE: list | None = None


def _vocab_index() -> list[tuple[int, str, str, str, set[str]]]:
    global _INDEX_CACHE
    if _INDEX_CACHE is None:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        _INDEX_CACHE = []
        for name in guide_modules():
            mod = importlib.import_module(name)
            meta = getattr(mod, "META", {})
            for it in getattr(mod, "VOCAB_ITEMS", []):
                _INDEX_CACHE.append((int(meta.get("order", 0)), meta.get("slug", name), it.get("id", ""),
                                     it.get("term", ""), term_keys(it.get("term", ""))))
    return _INDEX_CACHE


def near_duplicates(mod) -> list[str]:
    meta = getattr(mod, "META", {}) or {}
    order, slug = int(meta.get("order", 0)), meta.get("slug", "")
    earlier: dict[str, str] = {}
    for o, s, i, term, keys in sorted(_vocab_index(), key=lambda r: (r[0], r[1])):
        if s == slug or o > order:
            continue
        for k in keys:
            earlier.setdefault(k, f"{term!r} ({s} {i})")
    out = []
    for it in getattr(mod, "VOCAB_ITEMS", []):
        hits = sorted({earlier[k] for k in term_keys(it.get("term", "")) if k in earlier})
        if hits:
            out.append(f"{it.get('id')}: {it.get('term')!r} ≈ {hits[0]}")
    return out


# fi-FI-NooraNeural sometimes misreads back-vowel -mattom- stems.
_MATTOM_RE = re.compile(r"[a-zäöå]+mattom[aeiouyäö][a-zäöå]*")


def spoken_lines(mod):
    for it in getattr(mod, "VOCAB_ITEMS", []):
        yield it.get("id"), it.get("tts_spoken") or it.get("spoken", "")
    for grp in getattr(mod, "GRAMMAR_PATTERNS", []):
        for ex in grp.get("examples") or []:
            yield ex.get("id"), ex.get("tts_spoken") or ex.get("spoken", "")
    for it in getattr(mod, "CULTURAL_NOTES", []):
        yield it.get("id"), it.get("tts_finnish") or it.get("finnish", "")
    for it in getattr(mod, "EAR_DRILLS", []):
        yield it.get("id"), it.get("tts_spoken") or it.get("spoken", "")
    for it in getattr(mod, "SITUATIONAL_DRILLS", []):
        yield it.get("id"), it.get("tts_spoken") or it.get("model_spoken", "")


def advisories(mod, slug: str) -> dict[str, list[str]]:
    vocab = getattr(mod, "VOCAB_ITEMS", [])
    out: dict[str, list[str]] = {}
    if len(vocab) > VOCAB_CEILING:
        out["vocab ceiling"] = [f"{len(vocab)} vocab items; {VOCAB_CEILING} is a ceiling, so trim to the most useful"]
    rare, missing = [], []
    for it in vocab:
        rec = resolve_vocab(slug, it)
        if "level" not in rec:
            missing.append(f"{it.get('id')}: {it.get('term')!r}")
        elif "zipf" in rec and rec["zipf"] < RARE_ZIPF:
            rare.append(f"{it.get('id')}: {it.get('term')!r} ('{rec['word']}' Zipf {rec['zipf']})")
    if rare:
        out["rare words"] = rare
    if missing:
        out["untagged levels (run scripts/media_notes_quality.py in the media-track env)"] = missing
    dups = near_duplicates(mod)
    if dups:
        out["near-duplicates of earlier guides"] = dups
    risky = [f"{i}: {', '.join(hits)}" for i, text in spoken_lines(mod) if (hits := _MATTOM_RE.findall(_norm(text)))]
    if risky:
        out["check TTS pronunciation of -mattom- stems"] = risky
    return out


def write_levels(data: dict) -> None:
    lines = ["{"]
    slugs = sorted(data)
    for n, slug in enumerate(slugs):
        lines.append(f"  {json.dumps(slug)}: {{")
        lines.append(f'    "grammar": {json.dumps(data[slug]["grammar"], ensure_ascii=False, sort_keys=True)},')
        lines.append('    "vocab": {')
        items = sorted(data[slug]["vocab"].items())
        lines.append(",\n".join(f"      {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in items))
        lines.append("    }")
        lines.append("  }" + ("," if n < len(slugs) - 1 else ""))
    lines.append("}")
    LEVELS_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def store_missing_levels(mod, slug: str) -> bool:
    """Tag new or edited vocab during a local build so CI can rebuild the same data."""
    entry = load_levels().get(slug, {})
    stored = entry.get("vocab", {})
    todo = [it for it in mod.VOCAB_ITEMS if stored.get(it["id"], {}).get("term") != it["term"]]
    grammar = {grammar_key(g, i): resolve_grammar(slug, g, i) for i, g in enumerate(mod.GRAMMAR_PATTERNS)}
    if not todo and grammar == entry.get("grammar"):
        return False
    lex = _local_freq() if todo else None
    if todo and lex is None:
        return False
    vocab = {it["id"]: (vocab_level(it, lex) if it in todo else stored[it["id"]]) for it in mod.VOCAB_ITEMS}
    data = dict(load_levels())
    data[slug] = {"grammar": grammar, "vocab": vocab}
    write_levels(data)
    global _LEVELS_CACHE
    _LEVELS_CACHE = data
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description="Refresh CEFR-style level tags in scripts/media_levels.json.")
    ap.add_argument("--recompute", action="store_true", help="Recompute levels even when already stored.")
    args = ap.parse_args()
    lex = _local_freq()
    if lex is None:
        raise SystemExit("wordfreq is missing; run via `uv run --directory media-track python ../scripts/media_notes_quality.py`.")
    sys.path.insert(0, str(SCRIPTS_DIR))
    old, new = load_levels(), {}
    for name in guide_modules():
        mod = importlib.import_module(name)
        slug = mod.META["slug"]
        prev = old.get(slug, {})
        vocab = {}
        for it in mod.VOCAB_ITEMS:
            rec = prev.get("vocab", {}).get(it["id"])
            keep = rec and rec.get("term") == it["term"] and not args.recompute
            vocab[it["id"]] = rec if keep else vocab_level(it, lex)
        grammar = {grammar_key(g, i): (prev.get("grammar", {}).get(grammar_key(g, i)) if not args.recompute else None) or grammar_level(g)
                   for i, g in enumerate(mod.GRAMMAR_PATTERNS)}
        new[slug] = {"grammar": grammar, "vocab": vocab}
    write_levels(new)
    print(f"Wrote levels for {len(new)} guides to {LEVELS_PATH}")


if __name__ == "__main__":
    main()
