#!/usr/bin/env python3
"""Independent Verifier V1 for QArena `aes` (`aes-xor-v1`) board.

Implements all 3 exact validation steps from the frozen /b/aes specification:
  1. Strict JSON & structural/cap validation.
  2. Exhaustive 65,536-pair bit-sliced simulation of every declared S and Si block.
  3. Exact symbolic XOR-atom algebraic replay of the outer circuit against independent
     FIPS 197 (2023) KeyExpansion + Cipher, plus exact Toffoli count, Toffoli depth,
     qubit count, and expanded gate count.
"""
from __future__ import annotations

import json
import pathlib
import sys

INSTANCES = {
    "aes128-exact-wide-v1": (128, 10, 16000),
    "aes128-exact-narrow-v1": (128, 10, 512),
    "aes192-exact-wide-v1": (192, 12, 15936),
    "aes192-exact-narrow-v1": (192, 12, 512),
    "aes256-exact-wide-v1": (256, 14, 15872),
    "aes256-exact-narrow-v1": (256, 14, 512),
}

# Standard FIPS 197 S-box & inverse S-box
def _build_sbox() -> tuple[list[int], list[int]]:
    def gf_mul(a: int, b: int) -> int:
        r = 0
        for _ in range(8):
            if b & 1:
                r ^= a
            hi = a & 0x80
            a = (a << 1) & 0xFF
            if hi:
                a ^= 0x1B
            b >>= 1
        return r

    def gf_inv(a: int) -> int:
        if a == 0:
            return 0
        r = 1
        p = a
        for i in range(8):
            if (254 >> i) & 1:
                r = gf_mul(r, p)
            p = gf_mul(p, p)
        return r

    sbox = [0] * 256
    inv_sbox = [0] * 256
    for x in range(256):
        q = gf_inv(x)
        y = q ^ ((q << 1) | (q >> 7)) ^ ((q << 2) | (q >> 6)) ^ ((q << 3) | (q >> 5)) ^ ((q << 4) | (q >> 4)) ^ 0x63
        y &= 0xFF
        sbox[x] = y
        inv_sbox[y] = x
    return sbox, inv_sbox


SBOX, INV_SBOX = _build_sbox()
RCON = [0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _strict_int(v: object) -> bool:
    return type(v) is int


def _no_dup_pairs(pairs: list[tuple[str, object]]) -> dict:
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f"duplicate JSON key: {k!r}")
        d[k] = v
    return d


def _bit_pattern(w: int, n_bits: int) -> int:
    pat = ((1 << (1 << w)) - 1) << (1 << w)
    cur = pat
    span = 1 << (w + 1)
    while span < n_bits:
        cur |= cur << span
        span <<= 1
    return cur & ((1 << n_bits) - 1)


def _check_block(idx: int, blk: dict) -> tuple[bool, int, list[str]]:
    errs: list[str] = []
    if type(blk) is not dict:
        return False, 0, [f"block {idx}: must be dict"]
    allowed = {"kind", "ancillas", "garbage", "ops"}
    if not set(blk.keys()).issubset(allowed) or not {"kind", "ancillas", "ops"}.issubset(blk.keys()):
        return False, 0, [f"block {idx}: invalid keys {sorted(blk.keys())}"]
    kind = blk["kind"]
    anc = blk["ancillas"]
    garb = blk.get("garbage", 0)
    ops = blk["ops"]
    if kind not in ("S", "Si"):
        return False, 0, [f"block {idx}: invalid kind {kind!r}"]
    if not _strict_int(anc) or not (0 <= anc <= 256):
        return False, 0, [f"block {idx}: invalid ancillas {anc!r}"]
    if not _strict_int(garb) or not (0 <= garb <= anc):
        return False, 0, [f"block {idx}: invalid garbage {garb!r}"]
    if type(ops) is not list or len(ops) > 16384:
        return False, 0, [f"block {idx}: invalid ops"]

    nw = 16 + anc
    n_addr = 65536  # addr = x | (y << 8)
    all_ones = (1 << n_addr) - 1
    init_x = [_bit_pattern(b, n_addr) for b in range(8)]
    init_y = [_bit_pattern(8 + b, n_addr) for b in range(8)]
    wires = init_x + init_y + [0] * anc
    ccx = 0

    for gi, op in enumerate(ops):
        if type(op) is not list or not op:
            return False, 0, [f"block {idx} op {gi}: malformed"]
        g = op[0]
        if g == "X":
            if len(op) != 2 or not _strict_int(op[1]) or not (0 <= op[1] < nw):
                return False, 0, [f"block {idx} op {gi}: invalid X"]
            wires[op[1]] ^= all_ones
        elif g == "CX":
            if len(op) != 3 or not (_strict_int(op[1]) and _strict_int(op[2])) or op[1] == op[2] or not (0 <= op[1] < nw and 0 <= op[2] < nw):
                return False, 0, [f"block {idx} op {gi}: invalid CX"]
            wires[op[2]] ^= wires[op[1]]
        elif g == "CCX":
            if len(op) != 4 or not all(_strict_int(z) and 0 <= z < nw for z in op[1:]) or len(set(op[1:])) != 3:
                return False, 0, [f"block {idx} op {gi}: invalid CCX"]
            wires[op[3]] ^= (wires[op[1]] & wires[op[2]])
            ccx += 1
        else:
            return False, 0, [f"block {idx} op {gi}: unknown gate {g!r}"]

    # Verify x unchanged
    for b in range(8):
        if wires[b] != init_x[b]:
            errs.append(f"block {idx}: input bit {b} modified")
            break
    # Verify y -> y ^ S(x) (or S^-1(x))
    table = SBOX if kind == "S" else INV_SBOX
    # Build 256-bit x-only columns, then tile 256 times across y (shift by 256)
    rep_mask = sum(1 << (256 * y) for y in range(256))
    for b in range(8):
        x_col = sum(((table[x] >> b) & 1) << x for x in range(256))
        exp_y = init_y[b] ^ (x_col * rep_mask)
        if wires[8 + b] != exp_y:
            errs.append(f"block {idx}: output bit {b} mismatch for {kind}")
            break
    # Verify garbage depends on x alone (every 256-bit block identical across all 256 y values)
    low256 = (1 << 256) - 1
    for g_i in range(garb):
        wv = wires[16 + g_i]
        if wv != (wv & low256) * rep_mask:
            errs.append(f"block {idx}: garbage wire {16 + g_i} depends on y")
            break
    # Verify non-garbage ancillas returned to 0
    for a_i in range(garb, anc):
        if wires[16 + a_i] != 0:
            errs.append(f"block {idx}: non-garbage ancilla {16 + a_i} dirty")
            break
    return len(errs) == 0, ccx, errs


def verify_aes_circuit(instance: str, path: str) -> dict:
    res = {"passed": False, "toffoli": 0, "toffoli_depth": 0, "qubits": 0, "gates": 0, "ancillas": 0, "errors": []}
    if instance not in INSTANCES:
        res["errors"].append(f"unknown instance {instance!r}")
        return res
    k_bits, n_rounds, max_anc = INSTANCES[instance]

    raw = pathlib.Path(path).read_bytes()
    if len(raw) > 64 * 1024 * 1024:
        res["errors"].append("file exceeds 64 MiB")
        return res
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        res["errors"].append(f"JSON parse error: invalid UTF-8: {exc}")
        return res
    if text.count("[") + text.count("{") > 1_250_000 or text.count('"') > 2_500_000 or text.count(",") > 8_000_000:
        res["errors"].append("pre-decode token cap exceeded")
        return res

    try:
        data = json.loads(text, object_pairs_hook=_no_dup_pairs, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    except Exception as exc:
        res["errors"].append(f"JSON parse error: {exc}")
        return res

    if type(data) is not dict or set(data.keys()) != {"format", "ancillas", "blocks", "ops"}:
        res["errors"].append("top-level JSON must have exactly keys format, ancillas, blocks, ops")
        return res
    if data["format"] != "aes-xor-v1":
        res["errors"].append(f"bad format {data['format']!r}")
        return res
    anc = data["ancillas"]
    blocks = data["blocks"]
    ops = data["ops"]
    if not _strict_int(anc) or not (0 <= anc <= max_anc):
        res["errors"].append(f"ancillas out of range: {anc} (max {max_anc})")
        return res
    n_io = k_bits + 256
    n_qubits = n_io + anc
    if n_qubits > 16384:
        res["errors"].append(f"qubits {n_qubits} > 16384")
        return res
    if type(blocks) is not list or len(blocks) > 32:
        res["errors"].append("blocks invalid or > 32")
        return res
    if type(ops) is not list or len(ops) > 1_000_000:
        res["errors"].append("ops invalid or > 1,000,000")
        return res

    res["ancillas"] = anc
    res["qubits"] = n_qubits

    # Step 1: Check all blocks exhaustively
    blk_meta = []
    tot_blk_gates = 0
    for bi, blk in enumerate(blocks):
        ok_b, b_ccx, b_errs = _check_block(bi, blk)
        if not ok_b:
            res["errors"].extend(b_errs)
            return res
        tot_blk_gates += len(blk["ops"])
        if tot_blk_gates > 100_000:
            res["errors"].append("total block gates > 100,000")
            return res
        blk_meta.append((blk["kind"], blk["ancillas"], blk.get("garbage", 0), blk["ops"], b_ccx))

    # Step 2: Symbolic XOR-atom replay + Toffoli count/depth/expanded gates
    # Atom bit positions: bit 0 = const 1; bits 1..n_io = initial K, P, Y wires; higher = S/Si/garbage atoms
    next_atom = 1 + n_io
    wires = [1 << (1 + i) for i in range(n_io)] + [0] * anc
    depth = [0] * n_qubits

    s_atoms: dict[tuple[str, tuple[int, ...]], tuple[int, ...]] = {}
    out_to_in: dict[tuple[str, tuple[int, ...]], tuple[int, ...]] = {}
    garb_atoms: dict[tuple[int, tuple[int, ...]], tuple[int, ...]] = {}

    def apply_s_symbolic(kind: str, inp: tuple[int, ...]) -> tuple[int, ...]:
        nonlocal next_atom
        inv_kind = "Si" if kind == "S" else "S"
        rev = out_to_in.get((inv_kind, inp))
        if rev is not None:
            return rev
        key = (kind, inp)
        got = s_atoms.get(key)
        if got is None:
            got = tuple(1 << (next_atom + b) for b in range(8))
            next_atom += 8
            s_atoms[key] = got
            out_to_in[(kind, got)] = inp
        return got

    def get_garb_atoms(bi: int, inp: tuple[int, ...], g_cnt: int) -> tuple[int, ...]:
        nonlocal next_atom
        key = (bi, inp)
        got = garb_atoms.get(key)
        if got is None:
            got = tuple(1 << (next_atom + i) for i in range(g_cnt))
            next_atom += g_cnt
            garb_atoms[key] = got
        return got

    n_calls = 0
    exp_gates = 0
    tot_ccx = 0

    for oi, op in enumerate(ops):
        if type(op) is not list or not op:
            res["errors"].append(f"outer op {oi}: malformed")
            return res
        g = op[0]
        if g == "X":
            if len(op) != 2 or not _strict_int(op[1]) or not (0 <= op[1] < n_qubits):
                res["errors"].append(f"outer op {oi}: invalid X")
                return res
            wires[op[1]] ^= 1
            exp_gates += 1
        elif g == "CX":
            if len(op) != 3 or not (_strict_int(op[1]) and _strict_int(op[2])) or op[1] == op[2] or not (0 <= op[1] < n_qubits and 0 <= op[2] < n_qubits):
                res["errors"].append(f"outer op {oi}: invalid CX")
                return res
            c, t = op[1], op[2]
            wires[t] ^= wires[c]
            m = depth[c] if depth[c] >= depth[t] else depth[t]
            depth[c] = depth[t] = m
            exp_gates += 1
        elif g in ("CALL", "UNCALL"):
            n_calls += 1
            if n_calls > 8192:
                res["errors"].append("CALL/UNCALL count > 8,192")
                return res
            if len(op) != 3 or not _strict_int(op[1]) or not (0 <= op[1] < len(blk_meta)) or type(op[2]) is not list:
                res["errors"].append(f"outer op {oi}: invalid {g}")
                return res
            bi, mp = op[1], op[2]
            kind, b_anc, b_garb, b_ops, b_ccx = blk_meta[bi]
            if len(mp) != 16 + b_anc or not all(_strict_int(w) and 0 <= w < n_qubits for w in mp) or len(set(mp)) != len(mp):
                res["errors"].append(f"outer op {oi}: invalid wire map")
                return res
            if any(w < n_io for w in mp[16:]):
                res["errors"].append(f"outer op {oi}: block ancilla mapped to non-workspace wire")
                return res

            inp_expr = tuple(wires[mp[b]] for b in range(8))
            if g == "CALL":
                for a_i in range(b_anc):
                    if wires[mp[16 + a_i]] != 0:
                        res["errors"].append(f"outer op {oi}: CALL ancilla {mp[16 + a_i]} not zero")
                        return res
                out_atoms = apply_s_symbolic(kind, inp_expr)
                for b in range(8):
                    wires[mp[8 + b]] ^= out_atoms[b]
                if b_garb:
                    g_at = get_garb_atoms(bi, inp_expr, b_garb)
                    for gi in range(b_garb):
                        wires[mp[16 + gi]] = g_at[gi]
            else:
                g_at = garb_atoms.get((bi, inp_expr)) if b_garb else ()
                if b_garb and g_at is None:
                    res["errors"].append(f"outer op {oi}: UNCALL garbage mismatch (no matching prior CALL)")
                    return res
                for gi in range(b_garb):
                    if wires[mp[16 + gi]] != g_at[gi]:
                        res["errors"].append(f"outer op {oi}: UNCALL garbage wire {mp[16 + gi]} mismatch")
                        return res
                    wires[mp[16 + gi]] = 0
                for a_i in range(b_garb, b_anc):
                    if wires[mp[16 + a_i]] != 0:
                        res["errors"].append(f"outer op {oi}: UNCALL non-garbage ancilla {mp[16 + a_i]} not zero")
                        return res
                out_atoms = apply_s_symbolic(kind, inp_expr)
                for b in range(8):
                    wires[mp[8 + b]] ^= out_atoms[b]

            if next_atom > 32768:
                res["errors"].append("atom cap 32,768 exceeded")
                return res

            exp_gates += len(b_ops)
            if exp_gates > 5_000_000:
                res["errors"].append("expanded gate cap 5,000,000 exceeded")
                return res
            tot_ccx += b_ccx

            # Exact Toffoli depth propagation through expanded block
            seq = b_ops if g == "CALL" else reversed(b_ops)
            for bo in seq:
                bg = bo[0]
                if bg == "CX":
                    c, t = mp[bo[1]], mp[bo[2]]
                    m = depth[c] if depth[c] >= depth[t] else depth[t]
                    depth[c] = depth[t] = m
                elif bg == "CCX":
                    a, b, t = mp[bo[1]], mp[bo[2]], mp[bo[3]]
                    m = depth[a]
                    if depth[b] > m: m = depth[b]
                    if depth[t] > m: m = depth[t]
                    m += 1
                    depth[a] = depth[b] = depth[t] = m
        else:
            res["errors"].append(f"outer op {oi}: disallowed outer gate {g!r}")
            return res

    res["toffoli"] = tot_ccx
    res["toffoli_depth"] = max(depth) if depth else 0
    res["gates"] = exp_gates

    # Step 3: Independent symbolic FIPS 197 KeyExpansion + Cipher comparison
    def ref_s(byte_expr: list[int], label: str) -> list[int]:
        key = ("S", tuple(byte_expr))
        got = s_atoms.get(key)
        if got is None:
            res["errors"].append(f"missing expected S-box evaluation at {label}")
            return [0] * 8
        return list(got)

    def xtime(b: list[int]) -> list[int]:
        hi = b[7]
        return [hi, b[0] ^ hi, b[1], b[2] ^ hi, b[3] ^ hi, b[4], b[5], b[6]]

    def bxor(a: list[int], b: list[int]) -> list[int]:
        return [a[i] ^ b[i] for i in range(8)]

    def const_byte(val: int) -> list[int]:
        return [1 if (val >> i) & 1 else 0 for i in range(8)]

    nk = k_bits // 32
    # Key words: each word is 4 bytes, each byte is 8 bit-expressions
    k_bytes = [[1 << (1 + 8 * j + b) for b in range(8)] for j in range(k_bits // 8)]
    w = [k_bytes[4 * i : 4 * i + 4] for i in range(nk)]
    for i in range(nk, 4 * (n_rounds + 1)):
        temp = [byte[:] for byte in w[i - 1]]
        if i % nk == 0:
            temp = temp[1:] + temp[:1]
            temp = [ref_s(temp[bi], f"KeyExp word {i} byte {bi}") for bi in range(4)]
            temp[0] = bxor(temp[0], const_byte(RCON[i // nk]))
        elif nk > 6 and i % nk == 4:
            temp = [ref_s(temp[bi], f"KeyExp256 word {i} byte {bi}") for bi in range(4)]
        w.append([bxor(w[i - nk][bi], temp[bi]) for bi in range(4)])

    if res["errors"]:
        return res

    # State: 16 bytes (col c, row r -> index 4*c + r)
    state = [[1 << (1 + k_bits + 8 * j + b) for b in range(8)] for j in range(16)]
    # Initial AddRoundKey
    rk0 = [b for wd in w[0:4] for b in wd]
    state = [bxor(state[j], rk0[j]) for j in range(16)]

    for rnd in range(1, n_rounds + 1):
        # SubBytes
        state = [ref_s(state[j], f"Round {rnd} byte {j}") for j in range(16)]
        if res["errors"]:
            return res
        # ShiftRows: row r shifted left by r -> new(c, r) = old((c+r)%4, r)
        sr = [None] * 16
        for c in range(4):
            for r in range(4):
                sr[4 * c + r] = state[4 * ((c + r) % 4) + r]
        state = sr
        # MixColumns (all rounds except final)
        if rnd < n_rounds:
            mc = [None] * 16
            for c in range(4):
                s0, s1, s2, s3 = state[4 * c : 4 * c + 4]
                t = bxor(bxor(s0, s1), bxor(s2, s3))
                mc[4 * c + 0] = bxor(bxor(s0, t), xtime(bxor(s0, s1)))
                mc[4 * c + 1] = bxor(bxor(s1, t), xtime(bxor(s1, s2)))
                mc[4 * c + 2] = bxor(bxor(s2, t), xtime(bxor(s2, s3)))
                mc[4 * c + 3] = bxor(bxor(s3, t), xtime(bxor(s3, s0)))
            state = mc
        # AddRoundKey
        rkr = [b for wd in w[4 * rnd : 4 * rnd + 4] for b in wd]
        state = [bxor(state[j], rkr[j]) for j in range(16)]

    # Compare final wire expressions
    for i in range(k_bits):
        if wires[i] != (1 << (1 + i)):
            res["errors"].append(f"key wire {i} modified")
            break
    for i in range(128):
        if wires[k_bits + i] != (1 << (1 + k_bits + i)):
            res["errors"].append(f"plaintext wire {k_bits + i} modified")
            break
    for j in range(16):
        for b in range(8):
            wi = k_bits + 128 + 8 * j + b
            exp = (1 << (1 + wi)) ^ state[j][b]
            if wires[wi] != exp:
                res["errors"].append(f"output wire {wi} (byte {j} bit {b}) mismatch")
                break
        if res["errors"]:
            break
    for i in range(n_io, n_qubits):
        if wires[i] != 0:
            res["errors"].append(f"workspace wire {i} not returned to 0")
            break

    res["passed"] = len(res["errors"]) == 0
    return res


if __name__ == "__main__":
    out = verify_aes_circuit(sys.argv[1], sys.argv[2])
    print(json.dumps(out))
    sys.exit(0 if out["passed"] else 1)
