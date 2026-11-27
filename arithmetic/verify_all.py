#!/usr/bin/env python3
"""Standalone Dual-Verifier Replay Script for QArena intsqrt & rslocator (12 Boards).

Re-verifies every candidate circuit and every archived incumbent (snapshot 2026-11-27 04:39 ET)
independently via BOTH verifier_v1.py and blind verifier_v2.py, plus negative controls
and SHA-256 integrity checks.
"""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile

BASE = pathlib.Path(__file__).resolve().parent
CANDS = BASE / "candidates"
INCS = BASE / "incumbents"
V1 = BASE / "verifier_v1.py"
V2 = BASE / "verifier_v2.py"

EXPECTED_V1_SHA256 = "7659486dba423adf90de83e6e408ad7f327f197c340967374287282debf8ba64"
EXPECTED_V2_SHA256 = "e92b55d3580a8bb181547054da0d97cc6185787e0c64550f206cb40d8c1ed108"

BOARDS = [
    ("intsqrt", "isqrt-n16-a16", "isqrt-n16-a16.json", "a_1877.json", 126),
    ("intsqrt", "isqrt-n16-a16-mx", "isqrt-n16-a16-mx.json", "a_1876.json", 99),
    ("intsqrt", "isqrt-n16-a64", "isqrt-n16-a64.json", "a_1879.json", 126),
    ("intsqrt", "isqrt-n16-a64-mx", "isqrt-n16-a64.json", "a_1878.json", 99),
    ("intsqrt", "isqrt-n20-a20", "isqrt-n20-a20.json", "a_1881.json", 198),
    ("intsqrt", "isqrt-n20-a20-mx", "isqrt-n20-a20-mx.json", "a_1880.json", 154),
    ("intsqrt", "isqrt-n20-a80", "isqrt-n20-a80.json", "a_1883.json", 198),
    ("intsqrt", "isqrt-n20-a80-mx", "isqrt-n20-a80.json", "a_1882.json", 154),
    ("rslocator", "rs-q16-t2-a64", "rs-q16-t2-a64.json", "a_3428.json", 104),
    ("rslocator", "rs-q16-t2-a64-mx", "rs-q16-t2-a64.json", "a_3495.json", 112),
    ("rslocator", "rs-q32-t2-a96", "rs-q32-t2-a96.json", "a_3488.json", 146),
    ("rslocator", "rs-q32-t2-a96-mx", "rs-q32-t2-a96.json", "a_3519.json", 196),
]


def run_v(script: pathlib.Path, board: str, inst: str, path: pathlib.Path) -> tuple[int, dict]:
    cp = subprocess.run([sys.executable, str(script), board, inst, str(path)], capture_output=True, text=True, check=False)
    return cp.returncode, json.loads(cp.stdout.strip().splitlines()[-1])


def main() -> int:
    ap = argparse.ArgumentParser(description="Standalone Dual-Verifier Replay for QArena intsqrt & rslocator (12 Boards).")
    ap.add_argument("--mx-tampers", action="store_true", help="Also run all 26 MX/RZ/PZ liveness & record-ordering negative tampers")
    args = ap.parse_args()

    v1_h = hashlib.sha256(V1.read_bytes()).hexdigest()
    v2_h = hashlib.sha256(V2.read_bytes()).hexdigest()
    if v1_h != EXPECTED_V1_SHA256:
        raise SystemExit(f"verifier_v1.py hash mismatch: {v1_h}")
    if v2_h != EXPECTED_V2_SHA256:
        raise SystemExit(f"verifier_v2.py hash mismatch: {v2_h}")
    print(f"VERIFIER_SHA256 OK: V1={v1_h[:16]}... V2={v2_h[:16]}...")

    ok_all = True
    print(f"{'Instance':20s} {'Inc':>5s} {'Ours':>5s} {'Delta':>6s} {'Gates':>6s} {'Anc':>4s} {'MX':>3s} {'V1':>5s} {'V2':>5s} {'IncCtrl':>7s}")
    print("-" * 78)
    for board, inst, cfn, ifn, inc_tof in BOARDS:
        cp_p = CANDS / cfn
        ip_p = INCS / ifn
        rc1, c1 = run_v(V1, board, inst, cp_p)
        rc2, c2 = run_v(V2, board, inst, cp_p)
        irc1, i1 = run_v(V1, board, inst, ip_p)
        irc2, i2 = run_v(V2, board, inst, ip_p)
        cand_ok = (
            rc1 == 0 and rc2 == 0 and c1["passed"] and c2["passed"]
            and c1["toffoli"] == c2["toffoli"] < inc_tof
            and c1["gates"] == c2["gates"]
            and c1["ancillas"] == c2["ancillas"]
            and c1["mx_count"] == c2["mx_count"]
        )
        inc_ok = irc1 == 0 and irc2 == 0 and i1["passed"] and i2["passed"] and i1["toffoli"] == i2["toffoli"] == inc_tof
        ok_all = ok_all and cand_ok and inc_ok
        print(
            f"{inst:20s} {inc_tof:5d} {c1['toffoli']:5d} {c1['toffoli']-inc_tof:+6d} "
            f"{c1['gates']:6d} {c1['ancillas']:4d} {c1['mx_count']:3d} "
            f"{'PASS' if c1['passed'] else 'FAIL':>5s} {'PASS' if c2['passed'] else 'FAIL':>5s} "
            f"{'PASS' if inc_ok else 'FAIL':>7s}"
        )
    print("-" * 78)
    if args.mx_tampers:
        tamp_ok = True
        with tempfile.TemporaryDirectory() as td:
            tdp = pathlib.Path(td)
            for inst, n, fname in [("isqrt-n16-a16-mx", 16, "isqrt-n16-a16-mx.json"), ("isqrt-n20-a20-mx", 20, "isqrt-n20-a20-mx.json")]:
                d = json.loads((CANDS / fname).read_text(encoding="utf-8"))
                mx_i = [i for i, o in enumerate(d["ops"]) if o[0] == "MX"]
                rz_i = [i for i, o in enumerate(d["ops"]) if o[0] == "RZ"]
                pz_i = [i for i, o in enumerate(d["ops"]) if o[0] == "PZ"]
                dead_w = d["ops"][mx_i[0]][1]
                cases = []
                for nm, fn in [
                    ("delete_first_rz", lambda x: x["ops"].pop(rz_i[0])),
                    ("inactive_at_end", lambda x: x["ops"].append(["MX", n + n // 2])),
                    ("cx_dead_wire", lambda x: x["ops"].insert(mx_i[0] + 1, ["CX", 0, dead_w])),
                    ("cx_dead_ctrl", lambda x: x["ops"].insert(mx_i[0] + 1, ["CX", dead_w, 0])),
                    ("ccx_dead_wire", lambda x: x["ops"].insert(mx_i[0] + 1, ["CCX", 0, 1, dead_w])),
                    ("ccx_dead_ctrl", lambda x: x["ops"].insert(mx_i[0] + 1, ["CCX", dead_w, 0, 1])),
                    ("mx_input_wire", lambda x: x["ops"].insert(0, ["MX", 0])),
                    ("mx_root_wire", lambda x: x["ops"].insert(0, ["MX", n])),
                    ("pz_nonexistent", lambda x: x["ops"].insert(0, ["PZ", 0, [0], 1])),
                    ("pz_desc_bits", lambda x: x["ops"].insert(mx_i[1] + 1, ["PZ", 0, [1, 0], 1])),
                    ("pz_dup_bits", lambda x: x["ops"].insert(mx_i[0] + 1, ["PZ", 0, [0, 0], 1])),
                    ("rz_live_wire", lambda x: x["ops"].insert(0, ["RZ", n + n // 2])),
                    ("drop_pz", lambda x: x["ops"].pop(pz_i[0])),
                ]:
                    x = copy.deepcopy(d)
                    fn(x)
                    cases.append((nm, x))
                for nm, x in cases:
                    tp = tdp / f"{inst}_{nm}.json"
                    tp.write_text(json.dumps(x), encoding="utf-8")
                    r1, d1 = run_v(V1, "intsqrt", inst, tp)
                    r2, d2 = run_v(V2, "intsqrt", inst, tp)
                    rej = (r1 != 0 and not d1["passed"] and r2 != 0 and not d2["passed"])
                    tamp_ok = tamp_ok and rej
                    print(f"  TAMPER {inst:17s} {nm:18s}: {'REJECTED_BOTH' if rej else 'FAILED'}")
        ok_all = ok_all and tamp_ok
    print("VERIFY_ALL:", "PASS (12/12 boards dual-verified + 12/12 official incumbents verified)" if ok_all else "FAIL")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
