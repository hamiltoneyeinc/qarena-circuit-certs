#!/usr/bin/env python3
"""Independent Verifier V1 for Pilot #1 (QArena rslocator & intsqrt, including exact MX/RZ/PZ phase check)."""
from __future__ import annotations

import json
import math
import pathlib
import sys

RSLOC_INSTANCES = {
    "rs-q16-t2-a64": (4, 0x13, 2, 64, 4096, False),
    "rs-q16-t2-a64-mx": (4, 0x13, 2, 64, 4096, True),
    "rs-q32-t2-a96": (5, 0x25, 2, 96, 4096, False),
    "rs-q32-t2-a96-mx": (5, 0x25, 2, 96, 4096, True),
}

ISQRT_INSTANCES = {
    "isqrt-n16-a16": (16, 16, False),
    "isqrt-n16-a16-mx": (16, 16, True),
    "isqrt-n16-a64": (16, 64, False),
    "isqrt-n16-a64-mx": (16, 64, True),
    "isqrt-n20-a20": (20, 20, False),
    "isqrt-n20-a20-mx": (20, 20, True),
    "isqrt-n20-a80": (20, 80, False),
    "isqrt-n20-a80-mx": (20, 80, True),
}


def _is_strict_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _gf_mul_table(m: int, poly: int) -> list[list[int]]:
    q = 1 << m
    t = [[0] * q for _ in range(q)]
    for a in range(q):
        for b in range(q):
            res, aa, bb = 0, a, b
            while bb:
                if bb & 1:
                    res ^= aa
                aa <<= 1
                if aa & q:
                    aa ^= poly
                bb >>= 1
            t[a][b] = res
    return t


def _bit_pattern(w: int, n_addr: int) -> int:
    pat = ((1 << (1 << w)) - 1) << (1 << w)
    cur = pat
    span = 1 << (w + 1)
    while span < n_addr:
        cur |= cur << span
        span <<= 1
    return cur & ((1 << n_addr) - 1)


def _sim_ops(
    ops: list, nwires: int, first_anc: int, allow_mx: bool, n_addr: int, init_wires: list[int]
) -> tuple[list[int], int, list[int], int, int, list[str]]:
    all_ones = (1 << n_addr) - 1
    wires = list(init_wires) + [0] * (nwires - len(init_wires))
    live = [True] * nwires
    p0 = 0
    recs: list[int] = []
    ccx = 0
    errs: list[str] = []

    for idx, op in enumerate(ops):
        if not isinstance(op, list) or not op:
            errs.append(f"op {idx}: malformed")
            break
        g = op[0]
        if g == "X":
            if len(op) != 2 or not _is_strict_int(op[1]) or not (0 <= op[1] < nwires) or not live[op[1]]:
                errs.append(f"op {idx}: invalid X {op}"); break
            wires[op[1]] ^= all_ones
        elif g == "CX":
            if len(op) != 3 or not all(_is_strict_int(x) and 0 <= x < nwires and live[x] for x in op[1:]) or op[1] == op[2]:
                errs.append(f"op {idx}: invalid CX {op}"); break
            wires[op[2]] ^= wires[op[1]]
        elif g == "CCX":
            if len(op) != 4 or not all(_is_strict_int(x) and 0 <= x < nwires and live[x] for x in op[1:]) or len(set(op[1:])) != 3:
                errs.append(f"op {idx}: invalid CCX {op}"); break
            wires[op[3]] ^= (wires[op[1]] & wires[op[2]])
            ccx += 1
        elif g == "MX":
            if not allow_mx or len(op) != 2 or not _is_strict_int(op[1]) or not (first_anc <= op[1] < nwires) or not live[op[1]]:
                errs.append(f"op {idx}: invalid MX {op}"); break
            recs.append(wires[op[1]])
            wires[op[1]] = 0
            live[op[1]] = False
        elif g == "RZ":
            if not allow_mx or len(op) != 2 or not _is_strict_int(op[1]) or not (first_anc <= op[1] < nwires) or live[op[1]]:
                errs.append(f"op {idx}: invalid RZ {op}"); break
            wires[op[1]] = 0
            live[op[1]] = True
        elif g == "PZ":
            if not allow_mx or len(op) != 4 or not _is_strict_int(op[1]) or not (0 <= op[1] < nwires) or not live[op[1]]:
                errs.append(f"op {idx}: invalid PZ {op}"); break
            bits, val = op[2], op[3]
            if not isinstance(bits, list) or not _is_strict_int(val) or val not in (0, 1):
                errs.append(f"op {idx}: invalid PZ payload {op}"); break
            prev = -1
            bad_b = False
            for r_i in bits:
                if not _is_strict_int(r_i) or r_i <= prev or r_i >= len(recs):
                    bad_b = True; break
                prev = r_i
            if bad_b:
                errs.append(f"op {idx}: invalid PZ bits {op}"); break
            wv = wires[op[1]]
            if val == 0:
                p0 ^= wv
            for r_i in bits:
                recs[r_i] ^= wv
        else:
            errs.append(f"op {idx}: unknown gate {g}"); break

    if not errs and not all(live[first_anc:]):
        errs.append("workspace wire left inactive at end")
    return wires, p0, recs, ccx, len(recs), errs


def verify_circuit(board: str, instance: str, path: str) -> dict:
    raw = pathlib.Path(path).read_text(encoding="utf-8")
    d = json.loads(raw)
    if not isinstance(d, dict) or set(d.keys()) != {"ancillas", "ops"}:
        return {"passed": False, "errors": ["JSON keys must be exactly ancillas and ops"]}
    anc, ops = d["ancillas"], d["ops"]
    if not _is_strict_int(anc) or not isinstance(ops, list):
        return {"passed": False, "errors": ["bad ancillas or ops type"]}

    if board == "rslocator":
        m, poly, t, max_anc, max_ops, allow_mx = RSLOC_INSTANCES[instance]
        assert t == 2
        if not (0 <= anc <= max_anc) or len(ops) > max_ops:
            return {"passed": False, "errors": [f"limits exceeded: anc={anc}/{max_anc}, ops={len(ops)}/{max_ops}"]}
        q = 1 << m
        mul = _gf_mul_table(m, poly)
        n_addr = 1 << (4 * m)
        promise = 0
        ref_l1 = [0] * m
        ref_l2 = [0] * m
        pows = [[1, a, mul[a][a], mul[mul[a][a]][a], mul[mul[a][a]][mul[a][a]]] for a in range(q)]

        def mark(s1: int, s2: int, s3: int, s4: int, l1: int, l2: int) -> None:
            nonlocal promise
            u = s1 | (s2 << m) | (s3 << (2 * m)) | (s4 << (3 * m))
            bit = 1 << u
            promise |= bit
            for i in range(m):
                if (l1 >> i) & 1:
                    ref_l1[i] |= bit
                if (l2 >> i) & 1:
                    ref_l2[i] |= bit

        mark(0, 0, 0, 0, 0, 0)
        for a in range(1, q):
            for e in range(1, q):
                mark(mul[e][pows[a][1]], mul[e][pows[a][2]], mul[e][pows[a][3]], mul[e][pows[a][4]], a, 0)
        for a in range(1, q):
            for b in range(a + 1, q):
                l1, l2 = a ^ b, mul[a][b]
                for e in range(1, q):
                    e1, e2, e3, e4 = mul[e][pows[a][1]], mul[e][pows[a][2]], mul[e][pows[a][3]], mul[e][pows[a][4]]
                    for f in range(1, q):
                        mark(e1 ^ mul[f][pows[b][1]], e2 ^ mul[f][pows[b][2]], e3 ^ mul[f][pows[b][3]], e4 ^ mul[f][pows[b][4]], l1, l2)

        init_s = [_bit_pattern(w, n_addr) for w in range(4 * m)]
        nwires = 6 * m + anc
        wires, p0, recs, ccx, mx_cnt, errs = _sim_ops(ops, nwires, 6 * m, allow_mx, n_addr, init_s)
        if not errs:
            if any(((wires[w] ^ init_s[w]) & promise) != 0 for w in range(4 * m)):
                errs.append("syndrome wire modified on promised tuple")
            if any(((wires[4 * m + i] ^ ref_l1[i]) & promise) != 0 for i in range(m)):
                errs.append("lambda_1 mismatch on promised tuple")
            if any(((wires[5 * m + i] ^ ref_l2[i]) & promise) != 0 for i in range(m)):
                errs.append("lambda_2 mismatch on promised tuple")
            if any((wires[w] & promise) != 0 for w in range(6 * m, nwires)):
                errs.append("ancilla wire dirty on promised tuple")
            if (p0 & promise) not in (0, promise) or any((r & promise) not in (0, promise) for r in recs):
                errs.append("non-constant phase polynomial on promised set")
        return {"passed": len(errs) == 0, "toffoli": ccx, "gates": len(ops), "ancillas": anc, "mx_count": mx_cnt, "errors": errs}

    if board == "intsqrt":
        n, max_anc, allow_mx = ISQRT_INSTANCES[instance]
        h = n // 2
        if not (0 <= anc <= max_anc) or len(ops) > 131072:
            return {"passed": False, "errors": [f"limits exceeded: anc={anc}/{max_anc}, ops={len(ops)}"]}
        n_addr = 1 << n
        all_ones = (1 << n_addr) - 1
        ref_y = [0] * h
        for x in range(n_addr):
            y = math.isqrt(x)
            if y:
                bit = 1 << x
                for i in range(h):
                    if (y >> i) & 1:
                        ref_y[i] |= bit
        init_x = [_bit_pattern(w, n_addr) for w in range(n)]
        nwires = n + h + anc
        wires, p0, recs, ccx, mx_cnt, errs = _sim_ops(ops, nwires, n + h, allow_mx, n_addr, init_x)
        if not errs:
            if any(wires[w] != init_x[w] for w in range(n)):
                errs.append("input x wire modified")
            if any(wires[n + i] != ref_y[i] for i in range(h)):
                errs.append("root y mismatch")
            if any(wires[w] != 0 for w in range(n + h, nwires)):
                errs.append("ancilla wire dirty")
            if p0 not in (0, all_ones) or any(r not in (0, all_ones) for r in recs):
                errs.append("non-constant phase polynomial")
        return {"passed": len(errs) == 0, "toffoli": ccx, "gates": len(ops), "ancillas": anc, "mx_count": mx_cnt, "errors": errs}

    raise ValueError(f"unknown board {board}")


if __name__ == "__main__":
    res = verify_circuit(sys.argv[1], sys.argv[2], sys.argv[3])
    print(json.dumps(res))
    sys.exit(0 if res["passed"] else 1)
