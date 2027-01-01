"""Tests for Finnish frequency lookup, Voikko morphological refinement, and lemma cleaning."""

from pathlib import Path

from fi_media.pos_map import FinnishFrequencyIndex, clean_finnish_lemma, get_voikko


def test_clean_finnish_lemma_strips_compound_markers_and_punct():
    assert clean_finnish_lemma("home#talo") == "hometalo"
    assert clean_finnish_lemma(" «Skoolata!» ") == "skoolata"
    assert clean_finnish_lemma("ero|juhlat.") == "erojuhlat"
    assert clean_finnish_lemma('gaala"-sana') == "gaala-sana"


def test_finnish_freq_index_tsv_override_and_wordfreq(tmp_path: Path):
    tsv = tmp_path / "fi_freq.tsv"
    tsv.write_text("lemma\tzipf\nhometalo\t3.40\nskoolata\t2.80\n", encoding="utf-8")
    idx = FinnishFrequencyIndex(tsv, use_wordfreq=False)
    assert idx.lookup("hometalo") == 3.4
    assert idx.lookup("skoolata") == 2.8
    assert idx.lookup("tuntematon") == 0.0
    top = idx.top_lemmas(2)
    assert top == [("hometalo", "ANY"), ("skoolata", "ANY")]


def test_finnish_freq_index_live_wordfreq_and_voikko():
    idx = FinnishFrequencyIndex(use_wordfreq=True)
    assert idx.lookup("kahvila") > 3.5
    assert idx.lookup("ihminen") > 5.0
    assert idx.lookup("zzznonsensewordzzz") == 0.0

    voikko = get_voikko()
    if voikko.available:
        lem, pos = voikko.lemmatize_token("sanotko", "VERB")
        assert lem == "sanoa" and pos == "VERB"
        lem2, _ = voikko.lemmatize_token("firmastasi", "NOUN")
        assert lem2 == "firma"
        lem3, _ = voikko.lemmatize_token("syyllistät", "VERB")
        assert lem3 == "syyllistää"
        lem4, _ = voikko.lemmatize_token("tapailleet", "VERB")
        assert lem4 == "tapailla"
        # Past-active & past-passive participles must resolve to their verb infinitives, not ADJ participles
        for surf, expected in [
            ("luullut", "luulla"),
            ("tapaillut", "tapailla"),
            ("mennyt", "mennä"),
            ("ajatellut", "ajatella"),
            ("sanonut", "sanoa"),
            ("nähnyt", "nähdä"),
            ("päässyt", "päästä"),
            ("tehty", "tehdä"),
            ("otettu", "ottaa"),
            ("-Vihaan", "vihata"),
        ]:
            lem_p, pos_p = voikko.lemmatize_token(surf, "VERB")
            assert (lem_p, pos_p) == (expected, "VERB"), f"{surf}: got {(lem_p, pos_p)}"
        # Productive Finnish compound gets non-zero calibrated Zipf via Voikko compound decomposition
        assert idx.lookup("umpihome") > 2.0
        assert idx.lookup("erojuhla") > 2.0
        # Uninflected pure-English code-switches are flagged while Finnish homographs & slang are preserved
        for en_word in ("perfect", "offline", "somebody", "cool", "sorry"):
            assert idx.is_uninflected_english_loan(en_word), en_word
        for fi_word in ("auto", "tie", "tee", "skoolata", "deittailla", "frendi", "bisse", "törkeä"):
            assert not idx.is_uninflected_english_loan(fi_word), fi_word
        # Mid-sentence capitalized proper names resolve to PROPN while lowercase common words stay content POS
        assert voikko.lemmatize_token("Aatamia", "NOUN", is_mid_sentence_capitalized=True) == ("aatami", "PROPN")
        assert voikko.lemmatize_token("Kuisman", "NOUN", is_mid_sentence_capitalized=True) == ("kuisma", "PROPN")
        assert voikko.lemmatize_token("rento", "ADJ", is_mid_sentence_capitalized=False) == ("rento", "ADJ")
        # Prefer simplex / fewer-stem baseforms over spurious multi-stem compounds (while keeping real compounds)
        assert voikko.lemmatize_token("kahvilasi", "NOUN") == ("kahvila", "NOUN")
        assert voikko.lemmatize_token("neliöitä", "NOUN") == ("neliö", "NOUN")
        assert voikko.lemmatize_token("vuosisatoihin", "NOUN") == ("vuosisata", "NOUN")
        assert voikko.lemmatize_token("työvoimana", "NOUN") == ("työvoima", "NOUN")
        assert voikko.lemmatize_token("ruandalaista", "NOUN") == ("ruandalainen", "ADJ")
        assert voikko.lemmatize_token("hometalossa", "NOUN") == ("hometalo", "NOUN")
        # Break same-class/same-stem Voikko FST ties by contextual spaCy agreement then Finnish Zipf frequency
        assert voikko.lemmatize_token("vuotta", "NOUN") == ("vuosi", "NOUN")
        assert voikko.lemmatize_token("ilmastonmuutokseen", "NOUN") == ("ilmastonmuutos", "NOUN")
        assert voikko.lemmatize_token("kerroista", "NOUN") == ("kerta", "NOUN")
        assert voikko.lemmatize_token("häät", "NOUN") == ("hää", "NOUN")
        assert voikko.lemmatize_token("roskalavalle", "NOUN") == ("roskalava", "NOUN")
        assert voikko.lemmatize_token("pelkäät", "VERB") == ("pelätä", "VERB")
        assert voikko.lemmatize_token("kuulla", "VERB") == ("kuulla", "VERB")
        assert voikko.lemmatize_token("solariumia", "NOUN") == ("solarium", "NOUN")
        assert voikko.lemmatize_token("herätä", "VERB", preferred_lemma="herätä") == ("herätä", "VERB")
        # OOV compounds break same-stem Voikko ties via component Zipf & surface identity
        assert voikko.lemmatize_token("unelmakartta", "NOUN") == ("unelmakartta", "NOUN")
        # Present-active/passive participles in participial VERB clauses resolve to verb infinitive (while ADJ stays ADJ)
        assert voikko.lemmatize_token("saavuttavansa", "VERB") == ("saavuttaa", "VERB")
        assert voikko.lemmatize_token("tulevansa", "VERB") == ("tulla", "VERB")
        assert voikko.lemmatize_token("näkeväni", "VERB") == ("nähdä", "VERB")
        assert voikko.lemmatize_token("saavuttava", "ADJ") == ("saavuttava", "ADJ")
        # Agent participles (-ma/-mä) resolve to their verb infinitive instead of bogus NOUN lemmas
        for surf, expected in [
            ("näkemäni", "nähdä"),
            ("valmistamia", "valmistaa"),
            ("järjestämät", "järjestää"),
            ("kirjoittamansa", "kirjoittaa"),
            ("ottama", "ottaa"),
        ]:
            assert voikko.lemmatize_token(surf, "VERB") == (expected, "VERB"), surf
            assert voikko.lemmatize_token(surf, "NOUN") == (expected, "VERB"), surf
        # Type II monosyllabic -da/-dä present participles (where Voikko omits PARTICIPLE) resolve under VERB while ADJ stays ADJ
        assert voikko.lemmatize_token("käyvä", "VERB") == ("käydä", "VERB")
        assert voikko.lemmatize_token("jäävä", "VERB") == ("jäädä", "VERB")
        assert voikko.lemmatize_token("jäävänsä", "VERB") == ("jäädä", "VERB")
        assert voikko.lemmatize_token("saava", "VERB") == ("saada", "VERB")
        assert voikko.lemmatize_token("käyvä", "ADJ") == ("käyvä", "ADJ")
        assert voikko.lemmatize_token("luova", "ADJ") == ("luova", "ADJ")
        assert voikko.lemmatize_token("kestävä", "ADJ") == ("kestävä", "ADJ")
        assert voikko.lemmatize_token("ymmärrettävä", "ADJ") == ("ymmärrettävä", "ADJ")
        # Partitive singular -mista/-mistä verbal nouns must not collapse into bogus agent participles
        assert voikko.lemmatize_token("johtamista", "NOUN", preferred_lemma="johtaminen") == ("johtaa", "VERB")
        assert voikko.lemmatize_token("tekemistä", "NOUN", preferred_lemma="tekeminen") == ("tehdä", "VERB")
        assert voikko.lemmatize_token("kaupunkitekemistä", "NOUN", preferred_lemma="kaupunkitekeminen") == (
            "kaupunkitekeminen",
            "NOUN",
        )
        # Genuine lexicalized -ma/-mä nouns remain NOUN
        for lex_noun in ("elämä", "kuolema", "sanoma", "tapahtuma", "mittarilukema", "sulkeuma", "rintama"):
            assert voikko.lemmatize_token(lex_noun, "NOUN") == (lex_noun, "NOUN"), lex_noun
