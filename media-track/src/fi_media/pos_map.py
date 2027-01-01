"""Finnish frequency index (wordfreq Zipf + compound scoring) and Voikko + spaCy lemmatizer."""

from __future__ import annotations

import csv
import ctypes
import ctypes.util
from functools import lru_cache
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


SKIP_UD_POS = {"PUNCT", "SPACE", "SYM", "NUM", "X", "PROPN"}

COMPOUND_HASH_RE = re.compile(r"[#|«»\"”“]")
VALID_FI_TOKEN_RE = re.compile(r"^[a-zäöåéšž-]+$", flags=re.IGNORECASE)
VALID_FI_LEMMA_RE = re.compile(r"^[a-zäöåéšž0-9-]+$", flags=re.IGNORECASE)

PROPN_VOIKKO_CLASSES = {"etunimi", "sukunimi", "paikannimi", "nimi"}

VOIKKO_CLASS_TO_UD: dict[str, str] = {
    "teonsana": "VERB",
    "nimisana": "NOUN",
    "laatusana": "ADJ",
    "nimisana_laatusana": "ADJ",
    "seikkasana": "ADV",
    "asemosana": "PRON",
    "suhdesana": "ADP",
    "sidesana": "CCONJ",
    "huudahdussana": "INTJ",
    "lukusana": "NUM",
    "kieltosana": "AUX",
    "etunimi": "PROPN",
    "sukunimi": "PROPN",
    "paikannimi": "PROPN",
    "nimi": "PROPN",
}

UD_TO_VOIKKO_CLASSES: dict[str, set[str]] = {
    "VERB": {"teonsana", "kieltosana"},
    "AUX": {"teonsana", "kieltosana"},
    "NOUN": {"nimisana", "nimisana_laatusana"},
    "ADJ": {"laatusana", "nimisana_laatusana"},
    "ADV": {"seikkasana"},
    "PRON": {"asemosana"},
    "ADP": {"suhdesana"},
    "CCONJ": {"sidesana"},
    "SCONJ": {"sidesana"},
    "INTJ": {"huudahdussana"},
}

# High-frequency Finnish function words & discourse fillers that are never standalone unknown targets
TRIVIAL_FI_FUNCTION_WORDS = {
    "ei", "ja", "tai", "vai", "mutta", "että", "kun", "jos", "koska", "vaikka", "kuin",
    "niin", "siis", "eli", "joten", "vaan", "kyllä", "joo", "no", "hei", "moi", "okei",
    "ihan", "tosi", "aika", "hyvin", "paljon", "vähän", "myös", "vain", "jo", "vielä",
    "aina", "koskaan", "nyt", "sitten", "täällä", "siellä", "tuolla", "tänne", "sinne",
    "tässä", "siinä", "missä", "mistä", "mihin", "miten", "miksi", "milloin", "kuka",
    "mikä", "joka", "minä", "sinä", "hän", "me", "te", "he", "se", "ne", "tämä", "tuo",
    "nämä", "nuo", "olla", "aivan", "kylläkin", "niinpä", "juuri", "varsinkin", "tosin",
    "ehkä", "varmaan", "varmasti", "tietysti", "todella", "oikeasti", "melkein", "enää",
    "edes", "vasta", "kohta", "heti", "taas", "jo", "ihan", "lisää", "muuten", "ainakin",
}


@dataclass(frozen=True)
class TokenLemma:
    surface: str
    lemma: str
    pos: str
    is_stop: bool = False


def clean_finnish_lemma(raw: str) -> str:
    """Normalize a Finnish lemma from Voikko, spaCy, or Anki decks."""
    s = (raw or "").strip().lower()
    s = COMPOUND_HASH_RE.sub("", s)
    s = s.strip("«»\"'’.,!?;:()[]—–- ")
    return s


@lru_cache(maxsize=8192)
def _fi_zipf(lemma: str) -> float:
    """Cached Finnish wordfreq Zipf lookup for breaking Voikko same-class/same-stem ties."""
    if not lemma:
        return 0.0
    try:
        from wordfreq import zipf_frequency

        return float(zipf_frequency(lemma, "fi"))
    except Exception:
        return 0.0


class VoikkoAnalyzer:
    """
    Zero-dependency ctypes wrapper around Homebrew/system `libvoikko` for deterministic
    Finnish morphological lemmatization and compound decomposition.
    Gracefully disables itself when `libvoikko` is not installed.
    """

    def __init__(self) -> None:
        self._lib: ctypes.CDLL | None = None
        self._handle: Any = None
        self._available: bool = False
        self._init_lib()

    def _init_lib(self) -> None:
        candidates = [
            "/opt/homebrew/lib/libvoikko.dylib",
            "/usr/local/lib/libvoikko.dylib",
            ctypes.util.find_library("voikko") or "",
        ]
        for path in candidates:
            if not path:
                continue
            try:
                lib = ctypes.CDLL(path)
                lib.voikkoInit.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_char_p, ctypes.c_char_p]
                lib.voikkoInit.restype = ctypes.c_void_p
                lib.voikkoAnalyzeWordCstr.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
                lib.voikkoAnalyzeWordCstr.restype = ctypes.POINTER(ctypes.c_void_p)
                lib.voikko_mor_analysis_value_cstr.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
                lib.voikko_mor_analysis_value_cstr.restype = ctypes.c_char_p
                lib.voikko_free_mor_analysis.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
                lib.voikkoTerminate.argtypes = [ctypes.c_void_p]

                err = ctypes.c_char_p()
                handle = lib.voikkoInit(ctypes.byref(err), b"fi", None)
                if handle:
                    self._lib = lib
                    self._handle = handle
                    self._available = True
                    return
            except OSError:
                continue

    @property
    def available(self) -> bool:
        return self._available

    def analyze(self, word: str) -> list[dict[str, str]]:
        if not self._available or not self._lib or not self._handle:
            return []
        clean = (word or "").strip()
        if not clean:
            return []
        res = self._lib.voikkoAnalyzeWordCstr(self._handle, clean.encode("utf-8"))
        if not res:
            return []
        analyses: list[dict[str, str]] = []
        try:
            i = 0
            while res[i]:
                rec: dict[str, str] = {}
                for key in (b"BASEFORM", b"CLASS", b"WORDBASES", b"PARTICIPLE"):
                    val = self._lib.voikko_mor_analysis_value_cstr(res[i], key)
                    if val:
                        rec[key.decode("ascii")] = val.decode("utf-8", errors="ignore")
                if rec.get("BASEFORM"):
                    analyses.append(rec)
                i += 1
        finally:
            self._lib.voikko_free_mor_analysis(res)
        return analyses

    def lemmatize_token(
        self,
        surface: str,
        ud_pos: str,
        *,
        is_mid_sentence_capitalized: bool = False,
        preferred_lemma: str | None = None,
    ) -> tuple[str | None, str | None]:
        """Return (baseform, refined_ud_pos) matching spaCy's UD POS when Voikko recognizes `surface`."""
        clean_surface = (surface or "").strip("-–—«»\"'’ ")
        analyses = self.analyze(clean_surface)
        if not analyses:
            return None, None
        if all(a.get("CLASS") in PROPN_VOIKKO_CLASSES for a in analyses):
            bf = clean_finnish_lemma(analyses[0].get("BASEFORM", ""))
            return (bf or None), "PROPN"
        if is_mid_sentence_capitalized:
            for a in analyses:
                raw_bf = a.get("BASEFORM", "")
                if a.get("CLASS") in PROPN_VOIKKO_CLASSES and raw_bf[:1].isupper():
                    bf = clean_finnish_lemma(raw_bf)
                    return (bf or None), "PROPN"
        up_pos = ud_pos.upper()
        preferred_classes = UD_TO_VOIKKO_CLASSES.get(up_pos, set())
        norm_pref = clean_finnish_lemma(preferred_lemma or "")
        norm_surface = clean_finnish_lemma(clean_surface)

        def _stem_count(ana: dict[str, str]) -> int:
            wb = ana.get("WORDBASES", "")
            stems = re.findall(r"\+[A-Za-zÄÖÅäöå-]+\([A-Za-zÄÖÅäöå][^)]*\)", wb)
            return max(1, len(stems))

        def _component_zipf(ana: dict[str, str]) -> float:
            wb = ana.get("WORDBASES", "")
            parts = [
                clean_finnish_lemma(paren_lem or raw_seg)
                for raw_seg, paren_lem in re.findall(r"\+([a-zäöå-]+)(?:\(([a-zäöå-]+)\))?", wb)
            ]
            parts = [p for p in parts if len(p) >= 2]
            if len(parts) >= 2:
                return sum(_fi_zipf(p) for p in parts) / len(parts)
            return 0.0

        def _rank_analysis(ana: dict[str, str]) -> tuple[int, int, float, float, int]:
            cand_bf = clean_finnish_lemma(ana.get("BASEFORM", ""))
            pref_miss = 0 if (norm_pref and cand_bf == norm_pref) else 1
            surf_miss = 0 if (norm_surface and cand_bf == norm_surface) else 1
            return (_stem_count(ana), pref_miss, -_fi_zipf(cand_bf), -_component_zipf(ana), surf_miss)

        preferred_matches = [
            a
            for a in analyses
            if a.get("CLASS") in preferred_classes
            and not (up_pos == "NOUN" and a.get("PARTICIPLE") == "agent")
        ]
        chosen = min(preferred_matches, key=_rank_analysis) if preferred_matches else None
        # Partitive singular of -minen verbal nouns (-mista/-mistä, e.g. johtamista, tekemistä)
        # triggers a spurious Voikko agent-participle elative-plural analysis (johtama + -ista)
        # alongside the true teonsana analysis. Match simplex -minen to its verb infinitive
        # consistently with all other -minen cases, while preserving multi-stem compounds.
        if chosen is None and up_pos == "NOUN" and norm_pref.endswith("minen"):
            simplex_verbs = [
                a for a in analyses if a.get("CLASS") == "teonsana" and _stem_count(a) == 1
            ]
            if simplex_verbs:
                chosen = min(simplex_verbs, key=_rank_analysis)
            else:
                return norm_pref, "NOUN"
        # Voikko sometimes lists spurious multi-stem compounds before simplex stems (e.g.
        # "kahvilasi" -> kahvi+lasi before kahvila, "ruandalaista" -> ruanda+laki before ruandalainen).
        if (
            chosen is not None
            and chosen.get("CLASS") in {"nimisana", "laatusana", "nimisana_laatusana"}
            and _stem_count(chosen) >= 2
        ):
            simplex_na = [
                a
                for a in analyses
                if a.get("CLASS") in {"nimisana", "laatusana", "nimisana_laatusana"}
                and _stem_count(a) == 1
                and not (up_pos == "NOUN" and a.get("PARTICIPLE") == "agent")
            ]
            if simplex_na:
                chosen = min(simplex_na, key=_rank_analysis)
        # Finnish participles (-nut/-nyt past, -va/-vä present, -ma/-mä agent in participial clauses
        # like "toivoo saavuttavansa", "minun näkemäni valo", "syvälle käyvä matka") are returned by
        # Voikko as CLASS="laatusana" (with passive before active, and Type II -da/-dä verbs omitting
        # PARTICIPLE) or CLASS="nimisana" with PARTICIPLE="agent".
        if chosen is None and up_pos in {"VERB", "AUX"}:
            for p_type in ("past_active", "past_passive", "present_active", "present_passive"):
                for a in analyses:
                    if a.get("CLASS") == "laatusana" and a.get("PARTICIPLE") == p_type:
                        chosen = a
                        break
                if chosen is not None:
                    break
        if chosen is None and up_pos in {"VERB", "AUX"}:
            for a in analyses:
                if a.get("CLASS") == "nimisana" and a.get("PARTICIPLE") == "agent":
                    chosen = a
                    break
        if chosen is None and up_pos in {"VERB", "AUX"}:
            for a in analyses:
                if a.get("CLASS") == "laatusana" and re.search(
                    r"\+v\+[aä]\(\+[aä]\)", a.get("WORDBASES", "")
                ):
                    chosen = a
                    break
        if chosen is None:
            # Prefer non-proper-noun lexical analysis (fewest stems, spaCy match, highest Zipf)
            lexical_matches = [
                a
                for a in analyses
                if a.get("CLASS") in {"teonsana", "nimisana", "laatusana", "seikkasana", "nimisana_laatusana"}
            ]
            if lexical_matches:
                chosen = min(lexical_matches, key=_rank_analysis)
        if chosen is None:
            chosen = analyses[0]

        bf = clean_finnish_lemma(chosen.get("BASEFORM", ""))
        v_cls = chosen.get("CLASS", "")
        participle_kind = chosen.get("PARTICIPLE", "")
        is_type2_pres_part = (
            up_pos in {"VERB", "AUX"}
            and v_cls == "laatusana"
            and bool(re.search(r"\+v\+[aä]\(\+[aä]\)", chosen.get("WORDBASES", "")))
        )
        is_agent_part = v_cls == "nimisana" and participle_kind == "agent" and _stem_count(chosen) == 1
        if (
            (
                up_pos in {"VERB", "AUX"}
                and v_cls == "laatusana"
                and (
                    participle_kind in {"past_active", "past_passive", "present_active", "present_passive"}
                    or is_type2_pres_part
                )
            )
            or is_agent_part
        ):
            resolved_verb: str | None = None
            if participle_kind == "past_active":
                resolved_verb = self._participle_to_verb_infinitive(bf) or self._verb_infinitive_from_wordbases(
                    chosen.get("WORDBASES", "")
                )
            else:
                resolved_verb = self._verb_infinitive_from_wordbases(chosen.get("WORDBASES", ""))
            if resolved_verb:
                bf = resolved_verb
                v_cls = "teonsana"

        mapped_pos = VOIKKO_CLASS_TO_UD.get(v_cls, ud_pos)
        return (bf or None), mapped_pos

    def _verb_infinitive_from_wordbases(self, wordbases: str) -> str | None:
        """Extract a verified verb infinitive from Voikko WORDBASES (e.g. '+teh(tehdä)+ty(+ty)' -> 'tehdä')."""
        if not wordbases or "(+" in wordbases.split("+tu")[0].split("+ty")[0].split("+ut")[0].split("+yt")[0]:
            # Avoid collapsing derived frequentative stems like '+tapail(tavata)(+la)+tu(+tu)'
            if "(+la)" in wordbases or "(+lä)" in wordbases or "(+ella)" in wordbases or "(+ellä)" in wordbases:
                return None
        matches = re.findall(r"\+[a-zäöå-]+\(([a-zäöå-]+)\)", wordbases)
        if not matches:
            return None
        cand = clean_finnish_lemma(matches[0])
        if not cand or cand.startswith("+"):
            return None
        for a in self.analyze(cand):
            if a.get("CLASS") == "teonsana" and clean_finnish_lemma(a.get("BASEFORM", "")) == cand:
                return cand
        return None

    def _participle_to_verb_infinitive(self, participle: str) -> str | None:
        """Map a Finnish -nut/-nyt/-lut/-lyt/-sut/-syt/-rut/-ryt participle to its verified verb infinitive."""
        candidates: list[str] = []
        rules = (
            ("llut", ("lla",)),
            ("llyt", ("llä",)),
            ("nnut", ("nna", "ta", "taa")),
            ("nnyt", ("nnä", "tä", "tää")),
            ("ssut", ("sta", "ta")),
            ("ssyt", ("stä", "tä")),
            ("rrut", ("rra",)),
            ("rryt", ("rrä",)),
            ("nut", ("a", "da", "ta", "oa", "ua")),
            ("nyt", ("ä", "dä", "tä", "öä", "yä")),
        )
        for suf, repls in rules:
            if participle.endswith(suf) and len(participle) > len(suf) + 1:
                stem = participle[: -len(suf)]
                for rep in repls:
                    candidates.append(stem + rep)
                break
        for cand in candidates:
            for a in self.analyze(cand):
                if a.get("CLASS") == "teonsana" and clean_finnish_lemma(a.get("BASEFORM", "")) == cand:
                    return cand
        return None

    def compound_parts(self, lemma: str) -> list[str]:
        """Split a Finnish compound word into its lexical head/modifier lemmas via Voikko WORDBASES."""
        analyses = self.analyze(lemma)
        if not analyses:
            return []
        wb = analyses[0].get("WORDBASES", "")
        # Example WORDBASES: "+umpi+home(home)" or "+ero(ero)+juhla(juhla)"
        parts: list[str] = []
        for raw_seg, paren_lem in re.findall(r"\+([a-zäöå-]+)(?:\(([a-zäöå-]+)\))?", wb):
            part = clean_finnish_lemma(paren_lem or raw_seg)
            if len(part) >= 2:
                parts.append(part)
        return parts


_SHARED_VOIKKO: VoikkoAnalyzer | None = None


def get_voikko() -> VoikkoAnalyzer:
    global _SHARED_VOIKKO
    if _SHARED_VOIKKO is None:
        _SHARED_VOIKKO = VoikkoAnalyzer()
    return _SHARED_VOIKKO


class FinnishFrequencyIndex:
    """
    Finnish Zipf frequency index (0.0-8.0 scale).
    - Loads optional TSV overrides first.
    - Uses Luminoso `wordfreq` ("fi") with Finnish compound decomposition via Voikko so
      productive Finnish compounds (e.g. `umpihome`, `erojuhla`, `nahkakenkä`) receive
      realistic calibrated Zipf scores rather than 0.0.
    """

    def __init__(self, cache_tsv: Path | None = None, *, use_wordfreq: bool = True):
        self.cache_tsv = cache_tsv
        self.use_wordfreq = use_wordfreq
        self._overrides: dict[str, float] = {}
        self._rows_sorted: list[tuple[str, float]] = []
        if cache_tsv is not None and cache_tsv.exists():
            self._load_tsv(cache_tsv)

    def _load_tsv(self, path: Path) -> None:
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh, delimiter="\t")
            for row in reader:
                lem = clean_finnish_lemma(row.get("lemma") or row.get("word") or "")
                if not lem:
                    continue
                try:
                    zipf = float(row.get("zipf") or row.get("freq_zipf") or 0.0)
                except ValueError:
                    zipf = 0.0
                prev = self._overrides.get(lem)
                if prev is None or zipf > prev:
                    self._overrides[lem] = zipf
        self._rows_sorted = sorted(self._overrides.items(), key=lambda kv: (-kv[1], kv[0]))

    def lookup(self, lemma: str, ud_pos: str = "") -> float:
        """Return Finnish Zipf frequency (0.0-8.0) with hyphenated & Voikko compound fallbacks."""
        clean = clean_finnish_lemma(lemma)
        if not clean:
            return 0.0
        if clean in self._overrides:
            return self._overrides[clean]
        if not self.use_wordfreq:
            return 0.0
        from wordfreq import zipf_frequency

        score = float(zipf_frequency(clean, "fi"))
        if score > 0.0:
            return round(score, 3)

        # Fallback 1: hyphenated compounds (e.g. "kahvila-asia")
        if "-" in clean:
            parts = [p for p in clean.split("-") if len(p) >= 2]
            if len(parts) >= 2:
                part_scores = [float(zipf_frequency(p, "fi")) for p in parts]
                nonzero = [s for s in part_scores if s > 0.0]
                if len(nonzero) == len(parts):
                    return round(max(1.5, min(nonzero) - 1.2), 3)

        # Fallback 2: Voikko morphological compound decomposition (e.g. "umpihome", "erojuhla", "nahkakenkä")
        voikko = get_voikko()
        if voikko.available:
            cparts = voikko.compound_parts(clean)
            if len(cparts) >= 2:
                part_scores = [float(zipf_frequency(p, "fi")) for p in cparts]
                if all(s > 0.0 for s in part_scores):
                    avg_z = sum(part_scores) / len(part_scores)
                    return round(max(1.8, avg_z - 0.7), 3)
        return 0.0

    def is_uninflected_english_loan(self, lemma: str) -> bool:
        """
        Return True for uninflected pure-English code-switches (e.g. 'perfect', 'offline',
        'somebody', 'cool', 'sorry') that Voikko does not recognize as Finnish words and whose
        English Zipf frequency clearly dominates Finnish. Preserves Finnish homographs ('auto',
        'tie', 'tee') via Voikko and integrated Finnish slang ('skoolata', 'deittailla', 'frendi',
        'bisse') via English Zipf threshold.
        """
        clean = clean_finnish_lemma(lemma)
        if not clean or not self.use_wordfreq or clean in self._overrides:
            return False
        if any(ch in clean for ch in ("ä", "ö", "å")):
            return False
        voikko = get_voikko()
        if not voikko.available or voikko.analyze(clean):
            return False
        from wordfreq import zipf_frequency

        z_en = float(zipf_frequency(clean, "en"))
        z_fi = float(zipf_frequency(clean, "fi"))
        return z_en >= 3.5 and z_en >= z_fi + 0.8

    def top_lemmas(
        self,
        n: int,
        lemmatizer: "FinnishLemmatizer | None" = None,
    ) -> list[tuple[str, str]]:
        """Return up to top-N frequent Finnish (lemma, UD_POS) entries for seeding `known_lemmas`."""
        if n <= 0:
            return []
        if self._rows_sorted and not self.use_wordfreq:
            return [(lem, "ANY") for lem, _z in self._rows_sorted[:n]]

        from wordfreq import top_n_list

        raw_pool = top_n_list("fi", min(max(n * 4, n + 1000), 30000))
        filtered_words = [
            w for w in raw_pool if len(w) >= 2 and VALID_FI_TOKEN_RE.match(w) and not w.isdigit()
        ]

        seen: set[str] = set()
        out: list[tuple[str, str]] = []
        if lemmatizer is not None:
            tok_lists = lemmatizer.lemmatize_batch(filtered_words, batch_size=256)
            for raw_w, toks in zip(filtered_words, tok_lists):
                if toks:
                    lem = toks[0].lemma
                    pos = toks[0].pos
                else:
                    lem = clean_finnish_lemma(raw_w)
                    pos = "ANY"
                if not lem or lem in seen:
                    continue
                seen.add(lem)
                out.append((lem, pos))
                if len(out) >= n:
                    break
        else:
            for w in filtered_words:
                lem = clean_finnish_lemma(w)
                if not lem or lem in seen:
                    continue
                seen.add(lem)
                out.append((lem, "ANY"))
                if len(out) >= n:
                    break
        return out


class FinnishLemmatizer:
    """
    Finnish sentence lemmatizer combining spaCy `fi_core_news_lg` (contextual UD POS)
    with `libvoikko` deterministic FST morphological baseform refinement.
    """

    def __init__(self, model_name: str = "fi_core_news_lg"):
        self.model_name = model_name
        self._nlp: Any = None

    def _ensure_loaded(self) -> Any:
        if self._nlp is None:
            import spacy

            try:
                self._nlp = spacy.load(self.model_name)
            except OSError as exc:
                raise RuntimeError(
                    f"spaCy model '{self.model_name}' is not installed. "
                    f"Run `uv sync` inside media-track/."
                ) from exc
        return self._nlp

    def lemmatize(self, text: str) -> list[TokenLemma]:
        nlp = self._ensure_loaded()
        doc = nlp(text)
        return self._extract_tokens(doc)

    def lemmatize_batch(self, texts: list[str], batch_size: int = 64) -> list[list[TokenLemma]]:
        if not texts:
            return []
        nlp = self._ensure_loaded()
        return [self._extract_tokens(doc) for doc in nlp.pipe(texts, batch_size=batch_size)]

    @staticmethod
    def _extract_tokens(doc: Any) -> list[TokenLemma]:
        voikko = get_voikko()
        out: list[TokenLemma] = []
        for tok in doc:
            if tok.is_space or tok.is_punct or tok.like_num:
                continue
            pos = tok.pos_.upper()
            if pos in SKIP_UD_POS:
                continue
            raw_lemma = clean_finnish_lemma(tok.lemma_ or tok.text)
            if voikko.available:
                is_mid_cap = (
                    not bool(tok.is_sent_start)
                    and tok.i > 0
                    and tok.text[:1].isupper()
                    and not tok.text.isupper()
                )
                v_lem, v_pos = voikko.lemmatize_token(
                    tok.text,
                    pos,
                    is_mid_sentence_capitalized=is_mid_cap,
                    preferred_lemma=raw_lemma,
                )
                if v_pos in SKIP_UD_POS:
                    continue
                if v_lem:
                    raw_lemma = v_lem
                    if v_pos:
                        pos = v_pos
            if not raw_lemma or len(raw_lemma) < 2:
                continue
            if not any(ch.isalpha() for ch in raw_lemma) or not VALID_FI_LEMMA_RE.match(raw_lemma):
                continue
            out.append(
                TokenLemma(
                    surface=tok.text,
                    lemma=raw_lemma,
                    pos=pos,
                    is_stop=bool(tok.is_stop),
                )
            )
        return out
