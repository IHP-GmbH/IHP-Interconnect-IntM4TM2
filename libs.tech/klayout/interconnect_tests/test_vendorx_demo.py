#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The VendorX demo (libs.ref/interconnect_examples/vendorx_on_intm4tm2).

A deck that stops leaves a report without items, which looks like a clean one.
The demo must call that an error and never PASS; those cases use a stand-in for
the ADK's runner and need no tool. The whole demo needs the ADK beside this
repository and the klayout program, and skips without them.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
DEMO = ROOT / "libs.ref" / "interconnect_examples" / "vendorx_on_intm4tm2" / "run_demo.py"


@pytest.fixture
def demo():
    spec = importlib.util.spec_from_file_location("vendorx_run_demo", DEMO)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report(rules=(), items=(), not_applicable=()):
    categories = ["<category><name>%s</name><description>%s : Min.</description></category>"
                  % (rule, rule) for rule in rules]
    categories += ["<category><name>%s</name><description>%s : not applicable: no pads"
                   "</description></category>" % (rule, rule) for rule in not_applicable]
    return ("<report-database><categories>%s</categories><items>%s</items></report-database>"
            % ("".join(categories),
               "".join("<item><category>'%s'</category></item>" % rule for rule in items)))


BOTH = ("IXN.b", "IXN.e")
STOPPED = _report()  # what a deck that stops before its first rule leaves


@pytest.mark.parametrize("exit_code, text, violated", [
    (0, _report(BOTH), set()),
    (1, _report(BOTH, items=("IXN.b", "IXN.b", "IXN.e")), {"IXN.b", "IXN.e"}),
])
def test_a_finished_check_gives_its_verdict(demo, tmp_path, exit_code, text, violated):
    report = tmp_path / "report.lyrdb"
    report.write_text(text)
    assert demo.read_verdict(exit_code, report) == violated


@pytest.mark.parametrize("exit_code, text", [
    pytest.param(2, STOPPED, id="deck-stopped"),
    pytest.param(2, _report(BOTH), id="deck-stopped-after-the-rules"),
    pytest.param(-9, _report(BOTH), id="killed"),
    pytest.param(1, None, id="input-refused"),
    pytest.param(0, None, id="no-report"),
    pytest.param(0, STOPPED, id="no-rule-in-the-report"),
    pytest.param(0, _report(("IXN.b",), not_applicable=("IXN.e",)), id="rule-not-applied"),
    pytest.param(0, _report(BOTH, items=("IXN.b",)), id="clean-exit-over-an-item"),
    pytest.param(1, _report(BOTH), id="findings-exit-over-no-item"),
    pytest.param(0, "<report-database>", id="broken-report"),
])
def test_anything_else_is_no_verdict(demo, tmp_path, exit_code, text):
    report = tmp_path / "report.lyrdb"
    if text is not None:
        report.write_text(text)
    with pytest.raises(demo.CheckStopped):
        demo.read_verdict(exit_code, report)


@pytest.mark.parametrize("exit_code, items, count", [(0, ("IXN.b",), 1), (1, (), 0)])
def test_a_disagreement_is_said(demo, tmp_path, exit_code, items, count):
    report = tmp_path / "report.lyrdb"
    report.write_text(_report(BOTH, items=items))
    with pytest.raises(demo.CheckStopped) as stopped:
        demo.read_verdict(exit_code, report)
    assert str(stopped.value) == ("the ADK's DRC runner exited %d, but the report lists "
                                  "violated rules: %d" % (exit_code, count))


def test_a_stopped_deck_never_prints_pass(demo, tmp_path, monkeypatch, capsys):
    """Both runs stop as a real deck does: exit 2 over an empty report."""
    runner = tmp_path / "run_drc.py"
    runner.write_text("import sys\n"
                      "open(sys.argv[sys.argv.index('--report') + 1], 'w').write(%r)\n"
                      "sys.stderr.write('the deck stopped here\\n')\n"
                      "sys.exit(2)\n" % STOPPED)
    monkeypatch.setattr(demo, "_locate", lambda: (ROOT, runner))
    monkeypatch.setattr(demo, "build_gds", lambda gds, pdk_root: None)
    monkeypatch.setattr(demo.tempfile, "mkdtemp", lambda prefix: str(tmp_path))
    assert demo.main() == 1
    out, err = capsys.readouterr()
    assert "PASS" not in out, out
    assert out.count("ERROR, no verdict: the ADK's DRC runner exited 2") == 2, out
    assert "DEMO FAILED" in out, out
    assert "the deck stopped here" in err, err


def test_every_die_of_the_manifest_is_in_the_layout(demo, tmp_path):
    """The ADK names a die's cell <instance>_<source_die> and stops without it."""
    db = pytest.importorskip("klayout.db")
    gds = tmp_path / "demo.gds"
    demo.build_gds(gds, ROOT)
    manifest = json.loads((tmp_path / "demo.boundaries.json").read_text())
    layout = db.Layout()
    layout.read(str(gds))
    top = layout.top_cell()  # raises when the layout has more than one
    assert top.name == manifest["top_cell"]
    placed = {layout.cell(instance.cell_index).name: instance.bbox()
              for instance in top.each_inst()}
    assert manifest["boundaries"]
    for record in manifest["boundaries"]:
        name = "%s_%s" % (record["instance"], record["source_die"])
        assert name in placed, sorted(placed)
        corners = db.Polygon([db.Point(x, y) for x, y in record["polygon_dbu"]])
        assert placed[name] == corners.bbox()


def test_the_demo_passes_with_the_real_deck(tmp_path):
    runner = next((base / "adk" / "klayout" / "drc" / "run_drc.py" for base in DEMO.parents
                   if (base / "adk" / "klayout" / "drc" / "run_drc.py").is_file()), None)
    if (runner is None or shutil.which("klayout") is None
            or importlib.util.find_spec("klayout") is None):
        pytest.skip("needs the ADK beside this repository and the klayout program")
    done = subprocess.run([sys.executable, str(DEMO)], capture_output=True, text=True,
                          env={**os.environ, "TMPDIR": str(tmp_path)}, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    lines = [" ".join(line.split()) for line in done.stdout.splitlines()]
    assert "interconnect.adapter = vendorx_microbump -> PASS" in lines, done.stdout
    assert "interconnect.adapter = ihp_cupillar -> FAIL ['IXN.b', 'IXN.e']" in lines, done.stdout
