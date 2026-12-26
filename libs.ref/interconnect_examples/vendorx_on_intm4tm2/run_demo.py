#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
End-to-end demo: VendorX fine-pitch microbump on an IHP interposer.

Same geometry, two interconnect adapters, two verdicts -- proving the bumping
method is swappable while the interposer (IHP) adapter is untouched:

    interconnect.adapter = vendorx_microbump (fine pitch)  -> PASS
    interconnect.adapter = ihp_cupillar      (coarse pitch) -> FAIL (IXN.b/IXN.e)

A verdict is only read from a check that ran to its end. A check that stops says
ERROR and the demo fails: the report such a run leaves is empty, like a clean one.

Synthesizes a GDS with real IHP UBM openings (Passiv:pillar 9/35 AND dfpad:pillar
41/35 -- the region the IHP interposer adapter exposes as chiplet_attachment_input)
plus VendorX 3D bodies (510/511) at 50 um pitch and the die they carry, then runs
the ADK assembly DRC twice with the real intm4tm2 adapter.

Run: python3 run_demo.py
"""

import json
import math
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve()


_PY_SUBDIR = ("libs.tech", "klayout", "python")


def _locate():
    """Find interconnect_pdk root and the ADK runner via sibling search."""
    pdk_root = None
    adk_runner = None
    for base in HERE.parents:
        if pdk_root is None and base.joinpath(
                *_PY_SUBDIR, "bump3d_generator.py").is_file():
            pdk_root = base
        if pdk_root is None and (base / "interconnect_pdk").joinpath(
                *_PY_SUBDIR, "bump3d_generator.py").is_file():
            pdk_root = base / "interconnect_pdk"
        if adk_runner is None:
            cand = base / "adk" / "klayout" / "drc" / "run_drc.py"
            if cand.is_file():
                adk_runner = cand
    return pdk_root, adk_runner


PITCH_UM = 50.0       # fine pitch: OK for vendorx (>=50), too tight for IHP (>=75/80)
OPENING_UM = 35.0     # IHP cu-pillar opening (passes the interposer fab side)

INSTANCE, SOURCE_DIE = "U1", "VENDORX_DEMO"
DIE_UM = 300.0        # the die is a square of this side
# The die's outline: SG13G2 prBoundary.drawing. No adapter used here reads it.
DIE_OUTLINE = (189, 0)

# The rules the two methods set differently, so the ones the demo is about.
METHOD_RULES = ("IXN.b", "IXN.e")
# How the ADK's deck describes a rule it did not check.
NOT_APPLICABLE = " : not applicable: "


class CheckStopped(Exception):
    """The assembly DRC gave no verdict."""


def _circle(r, n=256):
    import klayout.db as db
    return [db.DPoint(r * math.cos(2 * math.pi * i / n),
                      r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def build_gds(path, pdk_root):
    """Write the assembly GDS and, beside it, its boundary manifest."""
    import klayout.db as db
    sys.path.insert(0, str(pdk_root.joinpath(*_PY_SUBDIR)))
    import bump3d_generator as b3d
    import interconnect_manifest as im

    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("TOP")
    passiv = layout.layer(9, 35)
    dfpad = layout.layer(41, 35)
    recog = layout.layer(99, 35)

    pad = layout.create_cell("PAD")
    r = OPENING_UM / 2.0
    for li in (passiv, dfpad, recog):
        pad.shapes(li).insert(db.DPolygon(_circle(r)))   # IHP UBM opening
    # VendorX 3D bodies (510/511) from the manifest, via the PDK generator.
    bodies = b3d.bodies_for_method("vendorx_microbump")
    b3d.add_3d_bodies(layout, pad, im.body_diameter("vendorx_microbump") / 2.0,
                      bodies=bodies)

    for cx in (100.0, 100.0 + PITCH_UM):
        top.insert(db.DCellInstArray(pad, db.DTrans(db.DVector(cx, 100.0))))

    # The die has a cell of its own, named <instance>_<source_die>: the ADK leaves
    # the cells of the dies out when it reads the interposer's wire-bond pads, and
    # refuses a manifest that names a die the layout does not have.
    die = layout.create_cell("%s_%s" % (INSTANCE, SOURCE_DIE))
    die.shapes(layout.layer(*DIE_OUTLINE)).insert(db.DBox(0, 0, DIE_UM, DIE_UM))
    top.insert(db.DCellInstArray(die, db.DTrans()))
    layout.write(str(path))

    side = round(DIE_UM / layout.dbu)
    manifest = {
        "schema": "adk-boundary-manifest", "version": "1.0.0",
        "generator": "vendorx_demo", "assembly_gds": Path(path).name,
        "dbu_um": 0.001, "top_cell": "TOP",
        "boundaries": [{
            "instance": INSTANCE, "source_die": SOURCE_DIE, "class": "chiplet",
            "polygon_dbu": [[0, 0], [side, 0], [side, side], [0, side]],
        }],
    }
    Path(str(path)[:-4] + ".boundaries.json").write_text(json.dumps(manifest, indent=2))


def read_verdict(exit_code, report):
    """The rules with violations, from the runner's exit code and its report.

    Raises CheckStopped unless the two agree on a finished check: exit 0 over a
    report without violations, or exit 1 over one with some, and either with
    METHOD_RULES among the rules checked. The runner exits 2 when the deck stops;
    its exit 1 also covers an input it refuses.
    """
    if exit_code not in (0, 1):
        raise CheckStopped("the ADK's DRC runner exited %d" % exit_code)
    if not report.is_file():
        raise CheckStopped("the ADK's DRC runner exited %d and wrote no report" % exit_code)
    try:
        root = ET.parse(report).getroot()
    except ET.ParseError as error:
        raise CheckStopped("the report cannot be read: %s" % error) from None
    checked = set()
    for category in root.findall("categories/category"):
        name = (category.findtext("name") or "").strip().strip("'")
        if NOT_APPLICABLE not in (category.findtext("description") or ""):
            checked.add(name)
    missing = [rule for rule in METHOD_RULES if rule not in checked]
    if missing:
        raise CheckStopped("the report does not say that %s ran" % " and ".join(missing))
    violated = {(item.findtext("category") or "").strip().strip("'")
                for item in root.findall("items/item")}
    if bool(violated) != (exit_code == 1):
        raise CheckStopped("the ADK's DRC runner exited %d, but the report lists violated "
                           "rules: %d" % (exit_code, len(violated)))
    return violated


def run_drc(runner, gds, interconnect_adapter, run_dir):
    """The rules with violations under one interconnect adapter."""
    report = run_dir / ("report_%s.lyrdb" % interconnect_adapter)
    cmd = [sys.executable, str(runner),
           "--path", str(gds),
           "--interposer-adapter", "intm4tm2",
           "--interconnect-adapter", interconnect_adapter,
           "--report", str(report), "--run_dir", str(run_dir)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return read_verdict(proc.returncode, report)
    except CheckStopped:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise


def main():
    pdk_root, runner = _locate()
    if pdk_root is None or runner is None:
        sys.exit("Could not locate interconnect_pdk or the ADK runner (sibling repos).")
    work = Path(tempfile.mkdtemp(prefix="vendorx_demo_"))
    gds = work / "vendorx_demo.gds"
    build_gds(gds, pdk_root)

    print("VendorX fine-pitch microbump on IHP interposer")
    print("  geometry: 2 pads, opening %.0f um, pitch %.0f um, bodies 510/511"
          % (OPENING_UM, PITCH_UM))
    print("  interposer adapter (fixed): intm4tm2")
    print()

    verdicts = {}
    for adapter in ("vendorx_microbump", "ihp_cupillar"):
        label = "  interconnect.adapter = %-17s ->" % adapter
        try:
            violated = run_drc(runner, gds, adapter, work)
        except CheckStopped as stopped:
            print("%s ERROR, no verdict: %s" % (label, stopped))
            continue
        verdicts[adapter] = violated
        print("%s %s" % (label, "FAIL %s" % sorted(violated) if violated else "PASS"))
    print()

    if len(verdicts) < 2:
        print("DEMO FAILED: a check stopped before its verdict. Its output is above.")
        return 1
    ok = (not verdicts["vendorx_microbump"]
          and verdicts["ihp_cupillar"] == set(METHOD_RULES))
    print("DEMO %s: same geometry, the method (adapter) decides the verdict."
          % ("PASSED" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
