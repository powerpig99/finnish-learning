"""Tests for the preview server, reader fixes, typing fairness and documentation."""

from __future__ import annotations

import http.client
import inspect
import json
import re
import shutil
import socket
import subprocess
import threading
from pathlib import Path

import pytest

from fi_media.config import PipelineConfig
from fi_media.server import PreviewServer, host_allowed
from fi_media.stage6_anki import ANKI_3MODE_TEMPLATES, NOTE_FIELDS_3MODE

HARNESS = Path(__file__).with_name("js_harness.js")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


@pytest.fixture
def server(tmp_path: Path):
    root = tmp_path / "repo"
    files = {
        "index.html": "hub", "private.mp3": "m", "README.md": "r", ".git/config": "g", "scripts/x.py": "s",
        "media-notes/a/index.html": "class", "media-notes/.env": "secret", "media-notes/assets/c.js": "c",
        "assets/app.css": "css", "glossary/g.html": "g", "extra/e.html": "e",
        ".github/workflows/deploy.yml": "  run: |\n    cp -r glossary _site/\n    cp -r scripts _site/\n",
        "media-track/.env": "secret", "media-track/data/k.sqlite": "db",
        "media-track/episodes/ep/work/w.json": "{}", "media-track/episodes/ep/output/index.html": "wb",
        "media-track/episodes/ep/output/a.mp3": "0123456789", "media-track/episodes/ep/output/reader.js": "old",
    }
    for name, body in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(body)
    (root / "media-notes" / "leak").symlink_to(root / "media-track" / "data" / "k.sqlite")
    assets = tmp_path / "tpl"
    assets.mkdir()
    (assets / "reader.js").write_text("new")
    srv = PreviewServer(root, 0, extra_dirs=["extra"], reader_assets=assets)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _get(srv, path, method="GET", **headers):
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    conn.request(method, path, headers=headers)
    r = conn.getresponse()
    out = (r.status, dict(r.getheaders()), r.read().decode())
    conn.close()
    return out


def test_server_allowlist(server):
    for ok in ("/", "/index.html", "/media-notes/a/", "/media-notes/assets/c.js?v=1", "/assets/app.css",
               "/glossary/g.html", "/extra/e.html", "/media-track/episodes/ep/output/index.html"):
        assert _get(server, ok)[0] == 200, ok
    for bad in ("/README.md", "/.git/config", "/scripts/x.py", "/media-notes/.env", "/private.mp3", "/media-notes/leak",
                "/media-notes/../README.md", "/media-notes/%2e%2e/README.md", "/media-track/.env",
                "/media-track/data/k.sqlite", "/media-track/episodes/ep/work/w.json", "/media-notes/"):
        assert _get(server, bad)[0] == 404, bad
    assert _get(server, "/media-notes/a")[1]["Location"] == "/media-notes/a/"
    assert _get(server, "/media-track/episodes/ep/output/reader.js")[2] == "new"


def test_server_default_port():
    assert inspect.signature(PreviewServer).parameters["port"].default == 8767


def test_server_ranges(server):
    url = "/media-track/episodes/ep/output/a.mp3"
    status, headers, body = _get(server, url)
    assert (status, body, headers["Accept-Ranges"], headers["Content-Type"]) == (200, "0123456789", "bytes", "audio/mpeg")
    status, headers, body = _get(server, url, Range="bytes=2-4")
    assert (status, body, headers["Content-Range"]) == (206, "234", "bytes 2-4/10")
    assert _get(server, url, Range="bytes=7-")[2] == "789"
    assert _get(server, url, Range="bytes=-3")[2] == "789"
    assert _get(server, url, Range="bytes=20-")[0] == 416
    status, headers, body = _get(server, url, method="HEAD")
    assert (status, headers["Content-Length"], body) == (200, "10", "")


def test_server_host_check_and_concurrency(server):
    port = server.server_address[1]
    assert _get(server, "/", Host=f"localhost:{port}")[0] == 200
    assert _get(server, "/", Host=f"evil.example:{port}")[0] == 403
    assert _get(server, "/", Host="127.0.0.1:1")[0] == 403
    assert not host_allowed(None, port)
    with socket.create_connection(("127.0.0.1", port)):  # an idle client must not block others
        assert _get(server, "/")[0] == 200


@needs_node
def test_reader_behaviour():
    js = PipelineConfig().templates_dir / "reader" / "reader.js"
    subprocess.run(["node", str(HARNESS), "reader", str(js)], check=True, capture_output=True, text=True)


@needs_node
def test_typing_ignores_case_and_punctuation(tmp_path):
    assert len(NOTE_FIELDS_3MODE) == 14
    script = re.findall(r"<script>(.*?)</script>", ANKI_3MODE_TEMPLATES[1]["Back"], re.S)[-1]
    assert script in ANKI_3MODE_TEMPLATES[2]["Back"]
    f = tmp_path / "t.js"
    f.write_text(script, "utf-8")
    # Real Anki compare_answer() output, including '-' placeholders for missing characters.
    real = [
        ('<code id=typeans><span class=typeGood>Hyvää huomenta, ystävä</span><span class=typeBad>,</span><span class=typeGood> </span><span class=typeBad>n</span><span class=typeGood>ähdään illalla!</span><br><span id=typearrow>&darr;</span><br><span class=typeGood>Hyvää huomenta, ystävä</span><span class=typeMissed>!</span><span class=typeGood> </span><span class=typeMissed>N</span><span class=typeGood>ähdään illalla!</span></code>',
         'Hyvää huomenta, ystävä! Nähdään illalla!'),
        ('<code id=typeans><span class=typeBad>h</span><span class=typeGood>än sanoi</span><span class=typeMissed>-</span><span class=typeGood> </span><span class=typeBad>&#x27;e</span><span class=typeGood>i</span><span class=typeBad>&#x27;</span><span class=typeGood> ja lähti</span><span class=typeMissed>-</span><br><span id=typearrow>&darr;</span><br><span class=typeMissed>H</span><span class=typeGood>än sanoi</span><span class=typeMissed>:</span><span class=typeGood> </span><span class=typeMissed>&quot;E</span><span class=typeGood>i</span><span class=typeMissed>&quot; —</span><span class=typeGood> ja lähti</span><span class=typeMissed>.</span></code>',
         'Hän sanoi: "Ei" — ja lähti.'),
        ('<code id=typeans><span class=typeBad>e</span><span class=typeGood>i</span><span class=typeBad> </span><span class=typeGood>kausaalinen </span><span class=typeBad> </span><span class=typeGood>syy</span><br><span id=typearrow>&darr;</span><br><span class=typeMissed>E</span><span class=typeGood>i</span><span class=typeMissed>-</span><span class=typeGood>kausaalinen </span><span class=typeGood>syy</span></code>',
         'Ei-kausaalinen syy'),
        ('<code id=typeans><span class=typeGood>tul</span><span class=typeMissed>-</span><span class=typeGood>i</span><br><span id=typearrow>&darr;</span><br><span class=typeGood>tul</span><span class=typeMissed>l</span><span class=typeGood>i</span></code>',
         None),
    ]
    good = [
        ['Hyvää huomenta, ystävä, nähdään illalla!', 'Hyvää huomenta, ystävä! Nähdään illalla!'],
        ['tuletko mukaan kyllä', 'Tuletko mukaan? Kyllä!'],
        ["hän sanoi 'ei' ja lähti", 'Hän sanoi: "Ei" — ja lähti.'],
        ['”ÄITI” sanoi', '"äiti" sanoi'],
        ['«kiitos»', '"Kiitos."'],
        ["'kiitos'", '”Kiitos”'],
        ['mennään Flow’hun', "Mennään Flow'hun."],
        ['ei kausaalinen  syy', 'Ei-kausaalinen syy'],
        ['linja-auto', 'linja auto'],
        ['ÄLÄ ÖYHÖTÄ', 'älä öyhötä'],
        ['a\u0308iti', 'Äiti'],
        ['a -> b', 'a → b'],
        ['ja tai', 'ja/tai'],
    ]
    bad = [
        ['tulli', 'tuli'],
        ['tuuli', 'tuli'],
        ['tuli', 'tulli'],
        ['tuli', 'tuuli'],
        ['tuuli', 'tulli'],
        ['Hyvaa huomenta', 'Hyvää huomenta.'],
        ['tyo', 'työ'],
        ['aiti', 'Äiti'],
        ['saa', 'sää'],
        ['Hyvää huomenta', 'Hyvää huomenta, ystävä!'],
        ['eikausaalinen', 'ei-kausaalinen'],
        ['kuinkakauan', 'kuinka kauan'],
        ['Hyvää päivää, ystävä!', 'Hyvää huomenta, ystävä!'],
    ]
    cases = [[r] for r, _ in real] + good + bad
    out = subprocess.run(["node", str(HARNESS), "typing", str(f), json.dumps(cases)],
                         check=True, capture_output=True, text=True).stdout
    assert json.loads(out) == [want for _, want in real] + [c[1] for c in good] + [None] * len(bad)


@pytest.mark.parametrize("name", ["README.md", "AGENT_WORKFLOW.md"])
def test_docs_cover_new_features(name):
    text = (PipelineConfig().root_dir / name).read_text("utf-8")
    for term in ("podcast", "episode_settings.json", "transcript_proofreader.md", "fi-pipe backup",
                 "own_authored", "--allow-mode-change", "anki_typing.py"):
        assert term in text
