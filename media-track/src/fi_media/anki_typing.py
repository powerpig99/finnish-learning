"""
Letter bar and typing scripts for Anki dictation and production cards.

Keep this module stdlib-only and free of fi_media imports so other builders can
load it by file path. Anki card scripts must be IIFEs that use `var`.
"""

from __future__ import annotations

# Every non-ASCII character in a typed answer must be covered here.
TYPING_BAR_LETTERS: list[tuple[str, str]] = [
    ("ä", "Ä"),
    ("ö", "Ö"),
    ("å", "Å"),
    ("š", "Š"),
    ("ž", "Ž"),
    ("'", "'"),
]
TYPING_BAR_SYMBOLS: list[tuple[str, str]] = [
    ("«", "Opening quote «"),
    ("»", "Closing quote »"),
    ("—", "Em dash —"),
    ("→", "Arrow →"),
]
TYPING_BAR_CHARS: set[str] = {ch for pair in TYPING_BAR_LETTERS for ch in pair} | {
    sym for sym, _ in TYPING_BAR_SYMBOLS
}

ACCENT_BAR_HTML = (
    '\n  <div class="accent-bar" id="fiAccentBar">\n'
    '    <span class="accent-label">Letters:</span>\n'
    '    <button type="button" class="accent-key accent-shift" data-shift="1" title="Toggle uppercase (or Shift+click any letter)">⇧</button>\n'
    + "".join(
        f'    <button type="button" class="accent-key" data-lower="{lo}" data-upper="{up}">{lo}</button>\n'
        for lo, up in TYPING_BAR_LETTERS
    )
    + '    <span class="accent-sep" aria-hidden="true"></span>\n'
    + "".join(
        f'    <button type="button" class="accent-key" data-lower="{sym}" data-upper="{sym}" title="{title}">{sym}</button>\n'
        for sym, title in TYPING_BAR_SYMBOLS
    )
    + "  </div>\n"
)

TYPING_FRONT_SCRIPT = """
<script>
  (function() {
    var bar = document.getElementById('fiAccentBar');
    var inp = document.querySelector('input#typeans');
    if (bar && !inp) {
      bar.style.display = 'none';
    }
    var hintBtn = document.getElementById('hintToggleBtn');
    var hintBox = document.getElementById('dictHint');
    if (hintBtn && hintBox) {
      var openLbl = hintBtn.getAttribute('data-open-label') || '🙈 Hide Hint';
      var closedLbl = hintBtn.getAttribute('data-closed-label') || '💡 English Hint';
      hintBtn.addEventListener('mousedown', function(e) { e.preventDefault(); });
      hintBtn.addEventListener('click', function() {
        var open = hintBox.style.display !== 'none';
        hintBox.style.display = open ? 'none' : 'block';
        hintBtn.textContent = open ? closedLbl : openLbl;
        if (inp) inp.focus();
      });
    }
    if (!bar || !inp) return;
    inp.setAttribute('autocomplete', 'off');
    inp.setAttribute('autocorrect', 'off');
    inp.setAttribute('autocapitalize', 'off');
    inp.setAttribute('spellcheck', 'false');
    if (!inp.getAttribute('placeholder')) {
      inp.setAttribute('placeholder', 'Type the Finnish sentence…');
    }
    var shifted = false;
    var shiftBtn = bar.querySelector('[data-shift="1"]');
    var charBtns = bar.querySelectorAll('.accent-key[data-lower]');
    function syncCase() {
      if (shiftBtn) shiftBtn.classList.toggle('active', shifted);
      for (var i = 0; i < charBtns.length; i++) {
        var b = charBtns[i];
        b.textContent = shifted ? b.getAttribute('data-upper') : b.getAttribute('data-lower');
      }
    }
    if (shiftBtn) {
      shiftBtn.addEventListener('mousedown', function(e) { e.preventDefault(); });
      shiftBtn.addEventListener('click', function() {
        shifted = !shifted;
        syncCase();
        inp.focus();
      });
    }
    for (var i = 0; i < charBtns.length; i++) {
      (function(btn) {
        btn.addEventListener('mousedown', function(e) { e.preventDefault(); });
        btn.addEventListener('click', function(e) {
          var useUpper = shifted || e.shiftKey;
          var ch = useUpper ? btn.getAttribute('data-upper') : btn.getAttribute('data-lower');
          var s = (typeof inp.selectionStart === 'number') ? inp.selectionStart : inp.value.length;
          var end = (typeof inp.selectionEnd === 'number') ? inp.selectionEnd : inp.value.length;
          inp.value = inp.value.slice(0, s) + ch + inp.value.slice(end);
          inp.focus();
          var pos = s + ch.length;
          if (typeof inp.setSelectionRange === 'function') {
            inp.setSelectionRange(pos, pos);
          }
          inp.dispatchEvent(new Event('input', { bubbles: true }));
          if (shifted) {
            shifted = false;
            syncCase();
          }
        });
      })(charBtns[i]);
    }
  })();
</script>
"""

TYPING_BACK_SCRIPT = r"""
<script>
  (function() {
    var selectors = ['.prompt-label', '#fiAccentBar', '#hintToggleBtn', '#dictHint'];
    for (var i = 0; i < selectors.length; i++) {
      var el = document.querySelector(selectors[i]);
      if (el) el.style.display = 'none';
    }
    // Lenient check: ignore capitalization, punctuation, arrows, dashes, quote
    // styles and spacing. A hyphen equals a space. Letters are never folded:
    // ä, ö and å stay distinct, and so does vowel and consonant length
    // (tuli / tulli / tuuli). Any missing, extra or wrong letter keeps Anki's
    // own diff untouched.
    function fiLenient(s) {
      s = String(s || '').toLowerCase();
      if (s.normalize) s = s.normalize('NFC');
      return s
        .replace(/['\u2018\u2019\u201a\u201b\u02bc\u2032`\u00b4]/g, '')
        .replace(/->|=>/g, ' ')
        .replace(/[.,;:!?\/\u2026\u00ab\u00bb\u2039\u203a"\u201c\u201d\u201e\u201f()\[\]\u2010-\u2015\u2212\u2190-\u21ff\u2794\u27a1-]/g, ' ')
        .replace(/\s+/g, ' ')
        .replace(/^ | $/g, '');
    }
    function fiForgivePunctuation(box) {
      var arrow = box.querySelector('#typearrow');
      if (!arrow) return false;
      var typed = '', expected = '', after = false;
      for (var n = arrow.parentNode.firstChild; n; n = n.nextSibling) {
        if (n === arrow) { after = true; continue; }
        if (after) expected += n.textContent;
        // Anki marks each missing character on the typed line with a '-' placeholder.
        else if (!/(^|\s)typeMissed(\s|$)/.test(n.className || '')) typed += n.textContent;
      }
      var want = fiLenient(expected);
      if (!want || fiLenient(typed) !== want) return false;
      var good = document.createElement('span');
      good.className = 'typeGood';
      good.textContent = expected;
      box.innerHTML = '';
      box.appendChild(good);
      return true;
    }
    var ta = document.getElementById('typeans');
    var dl = document.getElementById('typeDiffLabel');
    if (ta && ta.tagName !== 'INPUT') {
      var forgiven = false;
      try { forgiven = fiForgivePunctuation(ta); } catch (err) { /* keep Anki's own diff */ }
      if (dl && ta.textContent.trim()) dl.style.display = 'block';
      if (dl && forgiven) dl.textContent = 'Correct (case and punctuation ignored)';
    }
  })();
</script>
"""
