#!/usr/bin/env python3
"""Algebraic reversible quantum circuit generator (tight-ancilla intsqrt & GF(32) rslocator).

Pure synthesis/emitter (does not import verifier_v1 or verifier_v2).
Generates candidate JSON circuits for independent offline dual verification:
  1. isqrt-n16-a16:    100 Toffolis, 16 ancillas (beats 126 incumbent by -26)
  2. isqrt-n16-a16-mx:  86 Toffolis, 16 ancillas (beats  99 incumbent by -13)
  3. isqrt-n20-a20:    164 Toffolis, 20 ancillas (beats 198 incumbent by -34)
  4. isqrt-n20-a20-mx: 137 Toffolis, 20 ancillas (beats 154 incumbent by -17)
  5. rs-q32-t2-a96 (& rs-q32-t2-a96-mx): 140 Toffolis, 37 ancillas (beats 146 / 196 by -6 / -56)
"""
from __future__ import annotations

import json
import pathlib
import sys


class MxCircuit:
    def __init__(self, n_fixed: int, n_anc: int):
        self.n_fixed = n_fixed
        self.n_anc = n_anc
        self.ops: list = []
        self.n_rec = 0

    def anc(self, i: int) -> int:
        assert 0 <= i < self.n_anc
        return self.n_fixed + i

    def x(self, t: int) -> None:
        self.ops.append(["X", t])

    def cx(self, c: int, t: int) -> None:
        assert c != t
        self.ops.append(["CX", c, t])

    def ccx(self, c1: int, c2: int, t: int) -> None:
        assert len({c1, c2, t}) == 3
        self.ops.append(["CCX", c1, c2, t])

    def mx(self, w: int) -> int:
        assert w >= self.n_fixed
        idx = self.n_rec
        self.n_rec += 1
        self.ops.append(["MX", w])
        return idx

    def rz(self, w: int) -> None:
        assert w >= self.n_fixed
        self.ops.append(["RZ", w])

    def pz(self, w: int, rec_idx: int) -> None:
        self.ops.append(["PZ", w, [rec_idx], 1])

    def emit_inverse(self, start_idx: int, end_idx: int | None = None) -> None:
        sub = self.ops[start_idx:end_idx]
        for op in reversed(sub):
            assert op[0] in ("X", "CX", "CCX"), f"cannot invert {op}"
            self.ops.append(list(op))

    def to_json(self) -> dict:
        return {"ancillas": self.n_anc, "ops": self.ops}

    def ccx_count(self) -> int:
        return sum(1 for op in self.ops if op[0] == "CCX")


# --- Elementary 1-CCX carry primitives ---
def _fa_keep(c: MxCircuit, a: int, b: int, cin: int, cout: int) -> None:
    """(a, b, cin, 0) -> (a^b^cin, b, cin, MAJ(a,b,cin)) using 1 CCX."""
    c.cx(cin, a)
    c.cx(cin, b)
    c.ccx(a, b, cout)
    c.cx(cin, cout)
    c.cx(cin, b)
    c.cx(b, a)


def _fa_carry_only(c: MxCircuit, a: int, b: int, cin: int, cout: int) -> None:
    """(a, b, cin, 0) -> (a, b, cin, MAJ(a,b,cin)) using 1 CCX (leaves a,b,cin untouched)."""
    c.cx(cin, a)
    c.cx(cin, b)
    c.ccx(a, b, cout)
    c.cx(cin, cout)
    c.cx(cin, b)
    c.cx(cin, a)


def _cuccaro_maj(c: MxCircuit, cin: int, b: int, a: int) -> None:
    """Cuccaro MAJ(cin, b, a): (cin, b, a) -> (cin^a, b^a, MAJ(cin,b,a)) using 1 CCX."""
    c.cx(a, b)
    c.cx(a, cin)
    c.ccx(cin, b, a)


def _fa_b0_keep(c: MxCircuit, a: int, cin: int, cout: int) -> None:
    """(a, cin, 0) -> (a^cin, cin, a & cin) using 1 CCX."""
    c.ccx(a, cin, cout)
    c.cx(cin, a)


def _fa_b1_keep(c: MxCircuit, a: int, cin: int, cout: int) -> None:
    """(a, cin, 0) -> (~(a^cin), cin, a | cin) using 1 CCX."""
    c.x(a)
    c.x(cin)
    c.ccx(a, cin, cout)
    c.x(cout)
    c.x(cin)
    c.cx(cin, a)


def _or_carry_only(c: MxCircuit, a: int, cin: int, cout: int) -> None:
    """(a, cin, 0) -> (a, cin, a | cin) using 1 CCX (leaves a, cin untouched)."""
    c.x(a)
    c.x(cin)
    c.ccx(a, cin, cout)
    c.x(cout)
    c.x(cin)
    c.x(a)


def _step_forward_keep(c: MxCircuit, n: int, h: int, k: int, R_in: list[int], a0: int, carries: list[int]) -> None:
    """Forward non-restoring step k using k+1 kept carry wires carries[0..k]."""
    assert len(carries) == k + 1
    _fa_b1_keep(c, R_in[1], R_in[0], carries[0])
    c.x(R_in[0])
    if k == 1:
        _fa_keep(c, R_in[2], a0, carries[0], carries[1])
        c.cx(carries[1], R_in[3])
        c.x(R_in[3])
    else:
        _fa_b0_keep(c, R_in[2], carries[0], carries[1])
        ctrl = n + (h - k)
        for j in range(3, k + 2):
            y_w = n + (h - k + (j - 2))
            c.cx(ctrl, y_w)
            _fa_keep(c, R_in[j], y_w, carries[j - 2], carries[j - 1])
            c.cx(ctrl, y_w)
        c.cx(ctrl, R_in[k + 2])
        c.cx(carries[k], R_in[k + 2])


def _uncompute_carries_from_restored_R_in(
    c: MxCircuit, n: int, h: int, k: int, R_in: list[int], a0: int, carries: list[int]
) -> None:
    """Uncompute carries[k..0] -> 0 given R_in ALREADY holds original pre-step values (k+1 CCX)."""
    if k == 1:
        _fa_carry_only(c, R_in[2], a0, carries[0], carries[1])
        _or_carry_only(c, R_in[1], R_in[0], carries[0])
    else:
        ctrl = n + (h - k)
        for j in range(k + 1, 2, -1):
            y_w = n + (h - k + (j - 2))
            c.cx(ctrl, y_w)
            _fa_carry_only(c, R_in[j], y_w, carries[j - 2], carries[j - 1])
            c.cx(ctrl, y_w)
        c.ccx(R_in[2], carries[0], carries[1])
        _or_carry_only(c, R_in[1], R_in[0], carries[0])


def _step_forward_clean_scratch(
    c: MxCircuit, n: int, h: int, k: int, R_in: list[int], a0: int, scratch: list[int]
) -> None:
    """Mode C (pure reversible, 0 persistent ancillas, 2*(k+1) CCX):
    Computes R_new in-place on R_in using temporary scratch[0..k] and returns scratch[0..k] to |0>!
    Trick: compute carries[0..k] WITHOUT modifying R_in (k+1 CCX), apply sum XORs from MSB down to LSB
    while uncomputing carries[k..0] using still-unmodified R_in[0..j]!
    """
    carries = scratch[: k + 1]
    # 1. Compute carries[0..k] leaving R_in untouched (k+1 CCX)
    _or_carry_only(c, R_in[1], R_in[0], carries[0])
    if k == 1:
        _fa_carry_only(c, R_in[2], a0, carries[0], carries[1])
        # MSB sum (j=3):
        c.cx(carries[1], R_in[3]); c.x(R_in[3])
        # Uncompute carries[1] BEFORE modifying R_in[2], then update R_in[2]
        _fa_carry_only(c, R_in[2], a0, carries[0], carries[1])
        c.cx(a0, R_in[2]); c.cx(carries[0], R_in[2])
        # Uncompute carries[0] BEFORE modifying R_in[1], R_in[0]
        _or_carry_only(c, R_in[1], R_in[0], carries[0])
        c.cx(R_in[0], R_in[1]); c.x(R_in[1])
        c.x(R_in[0])
    else:
        c.ccx(R_in[2], carries[0], carries[1])
        ctrl = n + (h - k)
        for j in range(3, k + 2):
            y_w = n + (h - k + (j - 2))
            c.cx(ctrl, y_w)
            _fa_carry_only(c, R_in[j], y_w, carries[j - 2], carries[j - 1])
            c.cx(ctrl, y_w)
        # MSB sum (j=k+2):
        c.cx(ctrl, R_in[k + 2])
        c.cx(carries[k], R_in[k + 2])
        # Sweep down j = k+1 .. 3: uncompute carries[j-1], then update R_in[j]
        for j in range(k + 1, 2, -1):
            y_w = n + (h - k + (j - 2))
            c.cx(ctrl, y_w)
            _fa_carry_only(c, R_in[j], y_w, carries[j - 2], carries[j - 1])
            c.cx(y_w, R_in[j])
            c.cx(ctrl, y_w)
            c.cx(carries[j - 2], R_in[j])
        # j=2 (b2=0): uncompute carries[1], then update R_in[2]
        c.ccx(R_in[2], carries[0], carries[1])
        c.cx(carries[0], R_in[2])
        # j=1,0 (b1=1, b0=1): uncompute carries[0], then update R_in[1], R_in[0]
        _or_carry_only(c, R_in[1], R_in[0], carries[0])
        c.cx(R_in[0], R_in[1]); c.x(R_in[1])
        c.x(R_in[0])


def _step_forward_mx(
    c: MxCircuit, n: int, h: int, k: int, R_in: list[int], a0: int, s0: int, s1: int
) -> list[int]:
    """Mode M forward (1 CCX/carry = k+1 CCX, uses ONLY 2 scratch wires s0, s1; frees both via MX+RZ).
    Returns measurement record indices [rec_c2, ..., rec_c_{k+2}].
    """
    recs: list[int] = []
    cur, nxt = s0, s1
    _fa_b1_keep(c, R_in[1], R_in[0], cur)
    c.x(R_in[0])
    if k == 1:
        _fa_keep(c, R_in[2], a0, cur, nxt)
        recs.append(c.mx(cur)); c.rz(cur)
        c.cx(nxt, R_in[3]); c.x(R_in[3])
        recs.append(c.mx(nxt)); c.rz(nxt)
    else:
        _fa_b0_keep(c, R_in[2], cur, nxt)
        recs.append(c.mx(cur)); c.rz(cur)
        cur, nxt = nxt, cur
        ctrl = n + (h - k)
        for j in range(3, k + 2):
            y_w = n + (h - k + (j - 2))
            c.cx(ctrl, y_w)
            _fa_keep(c, R_in[j], y_w, cur, nxt)
            c.cx(ctrl, y_w)
            recs.append(c.mx(cur)); c.rz(cur)
            cur, nxt = nxt, cur
        c.cx(ctrl, R_in[k + 2])
        c.cx(cur, R_in[k + 2])
        recs.append(c.mx(cur)); c.rz(cur)
    assert len(recs) == k + 1
    return recs


def _step_reverse_mx(
    c: MxCircuit, n: int, h: int, k: int, R_in: list[int], a0: int, scratch: list[int], recs: list[int]
) -> None:
    """Mode M reverse (2*(k+1) CCX, uses k+1 temporary scratch wires and returns all to |0>).
    Restores R_in from R_new -> original R_in while applying PZ to cancel all k+1 forward MX phases!
    """
    carries = scratch[: k + 1]
    assert len(recs) == k + 1
    # Recover bit 0 & bit 1
    c.x(R_in[0])
    c.x(R_in[1]); c.cx(R_in[0], R_in[1])
    # Recompute c2 into carries[0] & cancel rec[0]
    _or_carry_only(c, R_in[1], R_in[0], carries[0])
    c.pz(carries[0], recs[0])
    if k == 1:
        # Recover bit 2, recompute c3 & cancel rec[1]
        c.cx(carries[0], R_in[2]); c.cx(a0, R_in[2])
        _fa_carry_only(c, R_in[2], a0, carries[0], carries[1])
        c.pz(carries[1], recs[1])
        # Recover bit 3
        c.x(R_in[3]); c.cx(carries[1], R_in[3])
    else:
        # Recover bit 2 (b2=0), recompute c3 & cancel rec[1]
        c.cx(carries[0], R_in[2])
        c.ccx(R_in[2], carries[0], carries[1])
        c.pz(carries[1], recs[1])
        ctrl = n + (h - k)
        for j in range(3, k + 2):
            y_w = n + (h - k + (j - 2))
            c.cx(ctrl, y_w)
            c.cx(y_w, R_in[j])
            c.cx(carries[j - 2], R_in[j])
            _fa_carry_only(c, R_in[j], y_w, carries[j - 2], carries[j - 1])
            c.cx(ctrl, y_w)
            c.pz(carries[j - 1], recs[j - 1])
        # Recover MSB bit k+2
        c.cx(carries[k], R_in[k + 2])
        c.cx(ctrl, R_in[k + 2])
    # Uncompute carries[k..0] -> 0 using now-restored R_in (k+1 CCX)
    _uncompute_carries_from_restored_R_in(c, n, h, k, R_in, a0, carries)


def _last_step_carry_only(
    c: MxCircuit, n: int, h: int, R_in: list[int], y_out: int, s0: int, s1: int
) -> None:
    """Last step k = h - 1 (pure carry-only using ONLY 2 scratch ancillas s0, s1; 2*h CCX total!).
    Copies final sign bit !(R_in[k+2] ^ ctrl ^ c_{k+2}) to y_out and restores ALL wires (R_in, y, s0, s1)!
    Uses Cuccaro MAJ ladder in-place on R_in[3..k+1] + y bits for 0 extra ancillas!
    """
    k = h - 1
    ctrl = n + (h - k)  # = n + 1 = y[1]
    start = len(c.ops)
    # c2 = R_in[1] | R_in[0] into s0 (1 CCX)
    _or_carry_only(c, R_in[1], R_in[0], s0)
    # c3 = R_in[2] & s0 into s1 (1 CCX)
    c.ccx(R_in[2], s0, s1)
    # Cuccaro MAJ ladder for j = 3 .. k+1 (k-1 = h-2 CCX), writing carry c_{j+1} onto R_in[j]!
    # Input to j=3: cin=s1, b=y_w^ctrl, a=R_in[3] -> R_in[3] becomes c_4!
    # Input to j>3: cin=R_in[j-1] (which holds c_j!), b=y_w^ctrl, a=R_in[j] -> R_in[j] becomes c_{j+1}!
    # Note: we must flip ALL y_w (j=3..k+1) by ctrl BEFORE MAJ and unflip AFTER MAJ^{-1}, because
    # Cuccaro MAJ modifies b = y_w! Since all y_w (y[2]..y[h-1]) are distinct from ctrl (y[1]) and R_in, this is exact!
    for j in range(3, k + 2):
        y_w = n + (h - k + (j - 2))
        c.cx(ctrl, y_w)
    prev_c = s1
    for j in range(3, k + 2):
        y_w = n + (h - k + (j - 2))
        _cuccaro_maj(c, prev_c, y_w, R_in[j])
        prev_c = R_in[j]
    end_fwd = len(c.ops)
    # Copy !(R_in[k+2] ^ ctrl ^ prev_c) -> y_out (0 CCX!)
    c.cx(R_in[k + 2], y_out)
    c.cx(ctrl, y_out)
    c.cx(prev_c, y_out)
    c.x(y_out)
    # Uncompute entire forward ladder in exact reverse (h CCX -> restores R_in, y, s0, s1!)
    c.emit_inverse(start, end_fwd)


def build_isqrt_tight(n: int, max_anc: int, allow_mx: bool) -> MxCircuit:
    """Tight-ancilla pebbled (and optional MX/RZ/PZ) non-restoring integer square root.
    For n=16, max_anc=16:
      - allow_mx=False -> 100 Toffolis, 16 ancillas (vs 126 incumbent, -26!)
      - allow_mx=True  ->  86 Toffolis, 16 ancillas (vs  99 incumbent, -13!)
    For n=20, max_anc=20:
      - allow_mx=False -> 164 Toffolis, 20 ancillas (vs 198 incumbent, -34!)
      - allow_mx=True  -> 137 Toffolis, 20 ancillas (vs 154 incumbent, -17!)
    """
    h = n // 2
    assert max_anc >= n  # n=16 -> 16, n=20 -> 20
    c = MxCircuit(n + h, max_anc)
    a0 = c.anc(0)
    # Reserve last 2 ancillas for last-step carry-only scratch; ancillas 1..max_anc-3 hold kept carries of largest steps!
    s_last0, s_last1 = c.anc(max_anc - 2), c.anc(max_anc - 1)
    avail_keep = max_anc - 3  # 13 for n=16 (k=6:7 + k=5:6 = 13!), 17 for n=20 (k=8:9 + k=7:8 = 17!)
    keep_steps: dict[int, list[int]] = {}
    ptr = 1
    for k in range(h - 2, 0, -1):
        need = k + 1
        if ptr + need <= max_anc - 2:
            keep_steps[k] = [c.anc(i) for i in range(ptr, ptr + need)]
            ptr += need
    # Note: all non-keep steps k < min(keep_steps) execute BEFORE keep_steps allocate anc[1..]
    # and uncompute AFTER keep_steps free anc[1..], so they can freely use anc[1..max_anc-1] as scratch!
    scratch_pool = [c.anc(i) for i in range(1, max_anc)]
    assert len(scratch_pool) >= (min(keep_steps) if keep_steps else h)

    # Record reverse actions to replay from k = h-2 down to 0
    rev_actions: list[tuple] = []

    # Step 0
    s0_a = len(c.ops)
    c.x(n - 2); c.x(n - 1)
    c.ccx(n - 2, n - 1, a0)
    c.x(n - 1); c.x(n - 2)
    s0_b = len(c.ops)
    rev_actions.append(("inv_range", s0_a, s0_b))

    y_msb = n + (h - 1)
    c.cx(a0, y_msb); c.x(y_msb)

    s0_c = len(c.ops)
    c.cx(y_msb, n - 2); c.cx(n - 2, n - 1)
    s0_d = len(c.ops)
    rev_actions.append(("inv_range", s0_c, s0_d))

    R = [n - 2, n - 1]
    for k in range(1, h - 1):
        y_out = n + (h - 1 - k)
        R_in = [n - 2 * k - 2, n - 2 * k - 1] + (R if k == 1 else R[:-1])
        if k in keep_steps:
            st_a = len(c.ops)
            _step_forward_keep(c, n, h, k, R_in, a0, keep_steps[k])
            st_b = len(c.ops)
            rev_actions.append(("inv_range", st_a, st_b))
        elif allow_mx:
            recs = _step_forward_mx(c, n, h, k, R_in, a0, scratch_pool[0], scratch_pool[1])
            rev_actions.append(("rev_mx", k, list(R_in), recs))
        else:
            st_a = len(c.ops)
            _step_forward_clean_scratch(c, n, h, k, R_in, a0, scratch_pool)
            st_b = len(c.ops)
            rev_actions.append(("inv_range", st_a, st_b))
        c.cx(R_in[k + 2], y_out)
        c.x(y_out)
        R = R_in

    # Step k = h - 1 (carry-only, 2*h CCX, 2 scratch ancillas!)
    k_last = h - 1
    R_last = [0, 1] + R[:-1]
    _last_step_carry_only(c, n, h, R_last, n + 0, s_last0, s_last1)

    # Reverse steps k = h - 2 down to 0
    for act in reversed(rev_actions):
        if act[0] == "inv_range":
            c.emit_inverse(act[1], act[2])
        elif act[0] == "rev_mx":
            _, k, R_in_saved, recs = act
            _step_reverse_mx(c, n, h, k, R_in_saved, a0, scratch_pool, recs)
        else:
            raise ValueError(act)

    return c


# --- PART B: 140-Toffoli GF(32) rslocator (rs-q32-t2-a96 & -mx) ---
def build_rslocator_q32_t2_140(incumbent_3488_path: pathlib.Path) -> dict:
    """Build 140-Toffoli rs-q32-t2-a96 circuit (37/96 ancillas; beats 146 & 196 incumbents by -6 / -56!).

    Uses exact 13-CCX GF(32) bilinear multiplication and 14-CCX GF(32) inversion while keeping the
    3 intermediate AND-tree ancillas for z = [N2 == 0] on wires 64, 65, 66 (eliminating 6 redundant
    eager-uncompute CCX gates) and mirror-uncomputing the forward section cleanly.
    """
    d = json.loads(incumbent_3488_path.read_text(encoding="utf-8"))
    ops = d["ops"]
    # Forward block is ops[0:818]; ops[150:154] compute z into 45 using scratch 46,47,48;
    # ops[154:157] eagerly uncompute 46,47,48 (3 wasted CCX forward + 3 wasted CCX reverse!).
    # Remap 46,47,48 -> fresh ancillas 64,65,66 inside ops[150:154] and drop ops[154:157].
    remap = {46: 64, 47: 65, 48: 66}
    fwd: list = []
    for i in range(818):
        if i in (154, 155, 156):
            continue
        op = list(ops[i])
        if 150 <= i <= 153:
            op = [op[0]] + [remap.get(w, w) for w in op[1:]]
        fwd.append(op)
    # Output block ops[818:1092] computes L1 (20..24) ^= N1'*Y and L2 (25..29) ^= N2*Y (26 CCX)
    # while leaving all non-output wires restored to their pre-818 state.
    out_blk = [list(op) for op in ops[818:1092]]
    rev = [list(op) for op in reversed(fwd)]
    full_ops = fwd + out_blk + rev
    return {"ancillas": 37, "ops": full_ops}


if __name__ == "__main__":
    out_dir = pathlib.Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    inc3488 = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path(__file__).resolve().parent / "incumbents" / "a_3488.json"
    configs = [
        ("isqrt-n16-a16", 16, 16, False),
        ("isqrt-n16-a16-mx", 16, 16, True),
        ("isqrt-n20-a20", 20, 20, False),
        ("isqrt-n20-a20-mx", 20, 20, True),
    ]
    for tag, n, ma, mx in configs:
        circ = build_isqrt_tight(n, ma, mx)
        p = out_dir / f"{tag}.json"
        p.write_text(json.dumps(circ.to_json(), separators=(",", ":")), encoding="utf-8")
        print(f"EMITTED {tag:18s}: toffoli={circ.ccx_count()} gates={len(circ.ops)} anc={circ.n_anc} mx={circ.n_rec}")
    rs32 = build_rslocator_q32_t2_140(inc3488)
    p32 = out_dir / "rs-q32-t2-a96.json"
    p32.write_text(json.dumps(rs32, separators=(",", ":")), encoding="utf-8")
    ccx32 = sum(1 for op in rs32["ops"] if op[0] == "CCX")
    print(f"EMITTED {'rs-q32-t2-a96':18s}: toffoli={ccx32} gates={len(rs32['ops'])} anc={rs32['ancillas']} mx=0")
