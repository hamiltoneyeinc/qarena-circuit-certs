#!/usr/bin/env python3
"""Full AES Family (AES-128, AES-192, AES-256 — Wide & Narrow, 6/6 QArena Boards)
Comprehensive Dual-Verifier (V1 + Blind V2) + Archived Leaderboard Check +
Gate-by-Gate FIPS-197 Appendix B/C.1/C.2/C.3 Simulation + 24 Adversarial Tampers +
Byte-for-Byte Generator Determinism Replay (`build_aes_all_opt.py`).
Uses explicit runtime checks (safe under `python3 -O`; no bare asserts).
"""
from __future__ import annotations
import copy, hashlib, json, pathlib, random, subprocess, sys, tempfile, time

AES_DIR = pathlib.Path(__file__).resolve().parent
V1 = AES_DIR / "verifier_aes_v1.py"
V2 = AES_DIR / "verifier_aes_v2.py"
GEN = AES_DIR / "build_aes_all_opt.py"

def check(cond: bool, msg: str) -> None:
    if not cond:
        raise SystemExit(f"CHECK_FAILED: {msg}")

_SBOX = [
    0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
    0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
    0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
    0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
    0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
    0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
    0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
    0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
    0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
    0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
    0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
    0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
    0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
    0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
    0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
    0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16,
]
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]

def _xtime(a: int) -> int:
    return ((a << 1) ^ 0x1b) & 0xff if (a & 0x80) else (a << 1)

def aes_ref(key: bytes, pt: bytes) -> bytes:
    """Clean-room FIPS-197 AES-128 / AES-192 / AES-256 encryption reference."""
    check(len(key) in (16, 24, 32) and len(pt) == 16, "AES requires 16/24/32-byte key and 16-byte plaintext")
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[i:i+4]) for i in range(0, len(key), 4)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = [_SBOX[t[1]] ^ _RCON[i // nk - 1], _SBOX[t[2]], _SBOX[t[3]], _SBOX[t[0]]]
        elif nk == 8 and (i % nk) == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    rk0 = [b for col in w[0:4] for b in col]
    s = [pt[i] ^ rk0[i] for i in range(16)]
    for rnd in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        s = [s[0], s[5], s[10], s[15],
             s[4], s[9], s[14], s[3],
             s[8], s[13], s[2], s[7],
             s[12], s[1], s[6], s[11]]
        if rnd < nr:
            ns = [0] * 16
            for c in range(4):
                a0, a1, a2, a3 = s[4*c], s[4*c+1], s[4*c+2], s[4*c+3]
                t = a0 ^ a1 ^ a2 ^ a3
                ns[4*c]   = a0 ^ t ^ _xtime(a0 ^ a1)
                ns[4*c+1] = a1 ^ t ^ _xtime(a1 ^ a2)
                ns[4*c+2] = a2 ^ t ^ _xtime(a2 ^ a3)
                ns[4*c+3] = a3 ^ t ^ _xtime(a3 ^ a0)
            s = ns
        rk = [b for col in w[4*rnd:4*rnd+4] for b in col]
        s = [s[i] ^ rk[i] for i in range(16)]
    return bytes(s)

def bytes_to_bits(b: bytes) -> list[int]:
    bits = []
    for x in b:
        for k in range(8):
            bits.append((x >> k) & 1)
    return bits

def bits_to_bytes(bits: list[int]) -> bytes:
    out = bytearray(len(bits) // 8)
    for i in range(len(out)):
        v = 0
        for k in range(8):
            v |= (bits[8*i + k] & 1) << k
        out[i] = v
    return bytes(out)

def simulate_expanded_circuit(data: dict, key: bytes, pt: bytes, y_init: bytes) -> tuple[bool, str, int]:
    """Direct gate-by-gate classical simulation of the full expanded circuit. Returns (ok, msg, gate_updates)."""
    kbits = len(key) * 8
    p_end = kbits + 128
    y_end = kbits + 256
    anc = data["ancillas"]
    blocks = data["blocks"]
    n_qubits = y_end + anc
    state = [0] * n_qubits
    state[0:kbits] = bytes_to_bits(key)
    state[kbits:p_end] = bytes_to_bits(pt)
    state[p_end:y_end] = bytes_to_bits(y_init)
    gate_updates = 0

    for g in data["ops"]:
        op = g[0]
        if op == "X":
            state[g[1]] ^= 1
            gate_updates += 1
        elif op == "CX":
            state[g[2]] ^= state[g[1]]
            gate_updates += 1
        elif op == "CCX":
            state[g[3]] ^= (state[g[1]] & state[g[2]])
            gate_updates += 1
        elif op == "CALL":
            wmap = g[2]
            for bg in blocks[g[1]]["ops"]:
                bop = bg[0]
                if bop == "X":
                    state[wmap[bg[1]]] ^= 1
                elif bop == "CX":
                    state[wmap[bg[2]]] ^= state[wmap[bg[1]]]
                elif bop == "CCX":
                    state[wmap[bg[3]]] ^= (state[wmap[bg[1]]] & state[wmap[bg[2]]])
                else:
                    raise ValueError(f"Unsupported op inside block: {bop}")
                gate_updates += 1
        elif op == "UNCALL":
            wmap = g[2]
            for bg in reversed(blocks[g[1]]["ops"]):
                bop = bg[0]
                if bop == "X":
                    state[wmap[bg[1]]] ^= 1
                elif bop == "CX":
                    state[wmap[bg[2]]] ^= state[wmap[bg[1]]]
                elif bop == "CCX":
                    state[wmap[bg[3]]] ^= (state[wmap[bg[1]]] & state[wmap[bg[2]]])
                else:
                    raise ValueError(f"Unsupported op inside block: {bop}")
                gate_updates += 1
        else:
            raise ValueError(f"Unsupported top op: {op}")

    k_out = bits_to_bytes(state[0:kbits])
    p_out = bits_to_bytes(state[kbits:p_end])
    y_out = bits_to_bytes(state[p_end:y_end])
    anc_dirty = sum(state[y_end:])
    expected = bytes(a ^ b for a, b in zip(y_init, aes_ref(key, pt)))
    if k_out != key:
        return False, "key modified", gate_updates
    if p_out != pt:
        return False, "plaintext modified", gate_updates
    if anc_dirty != 0:
        return False, f"dirty ancillas: {anc_dirty}", gate_updates
    if y_out != expected:
        return False, f"wrong ciphertext: got={y_out.hex()} exp={expected.hex()}", gate_updates
    return True, "ok", gate_updates

def run_v(script: pathlib.Path, inst: str, fp: pathlib.Path) -> tuple[int, dict, float]:
    t0 = time.monotonic()
    p = subprocess.run([sys.executable, "-B", str(script), inst, str(fp)], capture_output=True, text=True)
    dt = round(time.monotonic() - t0, 4)
    return p.returncode, json.loads(p.stdout), dt

BOARDS = [
    ("aes128_narrow", "aes128-exact-narrow-v1", 16, "a_1799.json", "lb_narrow.json"),
    ("aes128_wide",   "aes128-exact-wide-v1",   16, "a_1800.json", "lb_wide.json"),
    ("aes192_narrow", "aes192-exact-narrow-v1", 24, "a_1801.json", "lb_aes192-exact-narrow-v1.json"),
    ("aes192_wide",   "aes192-exact-wide-v1",   24, "a_1802.json", "lb_aes192-exact-wide-v1.json"),
    ("aes256_narrow", "aes256-exact-narrow-v1", 32, "a_1803.json", "lb_aes256-exact-narrow-v1.json"),
    ("aes256_wide",   "aes256-exact-wide-v1",   32, "a_1804.json", "lb_aes256-exact-wide-v1.json"),
]

def main():
    t0 = time.monotonic()
    report = {"dual_verify": {}, "leaderboard_check": {}, "fips197_sim": {}, "tampers": [], "determinism": {}, "stage_timings_s": {}}

    # 1. Verify reference AES-128/192/256 against FIPS-197 Appendix B, C.1, C.2, C.3
    fips_b_k  = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    fips_b_p  = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
    fips_b_c  = bytes.fromhex("3925841d02dc09fbdc118597196a0b32")
    fips_c_p  = bytes.fromhex("00112233445566778899aabbccddeeff")
    fips_c1_k = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    fips_c1_c = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")
    fips_c2_k = bytes.fromhex("000102030405060708090a0b0c0d0e0f1011121314151617")
    fips_c2_c = bytes.fromhex("dda97ca4864cdfe06eaf70a0ec0d7191")
    fips_c3_k = bytes.fromhex("000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f")
    fips_c3_c = bytes.fromhex("8ea2b7ca516745bfeafc49904b496089")
    check(aes_ref(fips_b_k, fips_b_p) == fips_b_c,   "FIPS-197 App B ref fail")
    check(aes_ref(fips_c1_k, fips_c_p) == fips_c1_c, "FIPS-197 App C.1 ref fail")
    check(aes_ref(fips_c2_k, fips_c_p) == fips_c2_c, "FIPS-197 App C.2 (AES-192) ref fail")
    check(aes_ref(fips_c3_k, fips_c_p) == fips_c3_c, "FIPS-197 App C.3 (AES-256) ref fail")
    print("[PASS] Independent FIPS-197 Appendix B, C.1 (AES-128), C.2 (AES-192), & C.3 (AES-256) references verified.")

    # 2. Dual-verify ALL 6 baselines and ALL 6 candidates with V1 and Blind V2 + mechanically check all 6 lb_*.json
    ts = time.monotonic()
    for tag, inst, _kbytes, base_fn, lb_fn in BOARDS:
        for kind, fp in [(f"baseline_{tag}", AES_DIR / base_fn), (f"cand_{tag}", AES_DIR / "candidates" / f"{inst}.json")]:
            rc1, j1, dt1 = run_v(V1, inst, fp)
            rc2, j2, dt2 = run_v(V2, inst, fp)
            check(rc1 == 0 and rc2 == 0 and j1["passed"] and j2["passed"], f"FAIL {kind}: {j1} / {j2}")
            for k in ("passed", "toffoli", "toffoli_depth", "qubits", "gates", "ancillas"):
                check(j1[k] == j2[k], f"V1/V2 MISMATCH {kind} {k}: {j1[k]} != {j2[k]}")
            sha = hashlib.sha256(fp.read_bytes()).hexdigest()
            report["dual_verify"][kind] = {**j1, "sha256": sha, "bytes": fp.stat().st_size, "v1_eq_v2": True, "v1_s": dt1, "v2_s": dt2}
            print(f"[PASS] Dual V1==V2 {kind:22s}: toffoli={j1['toffoli']:6d} depth={j1['toffoli_depth']:4d} qubits={j1['qubits']:5d} gates={j1['gates']:7d} (V1={dt1}s V2={dt2}s)")

        lb = json.loads((AES_DIR / lb_fn).read_text(encoding="utf-8"))
        top = lb["best_per_user"][0]["score"]
        b_sc = report["dual_verify"][f"baseline_{tag}"]
        c_sc = report["dual_verify"][f"cand_{tag}"]
        for fld in ("toffoli", "toffoli_depth", "qubits", "gates"):
            check(b_sc[fld] == top[fld], f"{lb_fn} #1 mismatch vs baseline_{tag} on {fld}: {b_sc[fld]} != {top[fld]}")
        b_tup = (top["toffoli"], top["toffoli_depth"], top["qubits"], top["gates"])
        c_tup = (c_sc["toffoli"], c_sc["toffoli_depth"], c_sc["qubits"], c_sc["gates"])
        check(c_tup < b_tup, f"cand_{tag} does not beat {lb_fn} #1: {c_tup} >= {b_tup}")
        report["leaderboard_check"][tag] = {
            "instance": inst,
            "lb_file": lb_fn,
            "lb_sha256": hashlib.sha256((AES_DIR / lb_fn).read_bytes()).hexdigest(),
            "lb_rank1_id": lb["best_per_user"][0]["id"],
            "lb_rank1_score": top,
            "cand_score": {f: c_sc[f] for f in ("toffoli", "toffoli_depth", "qubits", "gates")},
            "delta_toffoli": c_sc["toffoli"] - top["toffoli"],
            "delta_depth": c_sc["toffoli_depth"] - top["toffoli_depth"],
            "delta_qubits": c_sc["qubits"] - top["qubits"],
            "strictly_beats_archived_rank1": True,
        }
    report["stage_timings_s"]["dual_verify"] = round(time.monotonic() - ts, 3)
    print("[PASS] Mechanically verified all 6/6 archived lb_*.json #1 baselines and confirmed all 6/6 candidates strictly beat them.")

    # 3. Direct gate-by-gate full-circuit simulation across ALL 6 candidates (FIPS-197 + nonzero Y + random)
    ts = time.monotonic()
    rng = random.Random(20261127)
    vecs_by_kbytes = {
        16: [
            ("FIPS197_AppB_Y0",  fips_b_k,  fips_b_p, bytes(16)),
            ("FIPS197_AppB_Yff", fips_b_k,  fips_b_p, bytes([0xff]*16)),
            ("FIPS197_AppC1_Y0", fips_c1_k, fips_c_p, bytes(16)),
            ("FIPS197_AppC1_Yr", fips_c1_k, fips_c_p, bytes.fromhex("deadbeefcafebabe0123456789abcdef")),
            ("Zero_KP_Y0",       bytes(16), bytes(16), bytes(16)),
            ("AllFF_KP_Yaa",     bytes([0xff]*16), bytes([0xff]*16), bytes([0xaa]*16)),
        ] + [(f"Rand128_{i:02d}", rng.randbytes(16), rng.randbytes(16), rng.randbytes(16)) for i in range(6)],
        24: [
            ("FIPS197_AppC2_Y0",  fips_c2_k, fips_c_p, bytes(16)),
            ("FIPS197_AppC2_Yff", fips_c2_k, fips_c_p, bytes([0xff]*16)),
            ("FIPS197_AppC2_Yr",  fips_c2_k, fips_c_p, bytes.fromhex("0123456789abcdefdeadbeefcafebabe")),
            ("Zero_KP_Y0",        bytes(24), bytes(16), bytes(16)),
            ("AllFF_KP_Yaa",      bytes([0xff]*24), bytes([0xff]*16), bytes([0xaa]*16)),
        ] + [(f"Rand192_{i:02d}", rng.randbytes(24), rng.randbytes(16), rng.randbytes(16)) for i in range(5)],
        32: [
            ("FIPS197_AppC3_Y0",  fips_c3_k, fips_c_p, bytes(16)),
            ("FIPS197_AppC3_Yff", fips_c3_k, fips_c_p, bytes([0xff]*16)),
            ("FIPS197_AppC3_Yr",  fips_c3_k, fips_c_p, bytes.fromhex("fedcba9876543210cafebabedeadbeef")),
            ("Zero_KP_Y0",        bytes(32), bytes(16), bytes(16)),
            ("AllFF_KP_Yaa",      bytes([0xff]*32), bytes([0xff]*16), bytes([0xaa]*16)),
        ] + [(f"Rand256_{i:02d}", rng.randbytes(32), rng.randbytes(16), rng.randbytes(16)) for i in range(5)],
    }

    total_sim_updates = 0
    for tag, inst, kbytes, _base_fn, _lb_fn in BOARDS:
        t_sim = time.monotonic()
        fp = AES_DIR / "candidates" / f"{inst}.json"
        data = json.loads(fp.read_text(encoding="utf-8"))
        vecs = vecs_by_kbytes[kbytes]
        tot_updates = 0
        for vname, k, p, y0 in vecs:
            ok, msg, ups = simulate_expanded_circuit(data, k, p, y0)
            check(ok, f"SIM FAIL cand_{tag} {vname}: {msg}")
            tot_updates += ups
        dt_sim = round(time.monotonic() - t_sim, 3)
        expected_ups = len(vecs) * report["dual_verify"][f"cand_{tag}"]["gates"]
        check(tot_updates == expected_ups, f"Gate update count mismatch on {tag}: {tot_updates} != {expected_ups}")
        total_sim_updates += tot_updates
        report["fips197_sim"][f"cand_{tag}"] = {"vectors_tested": len(vecs), "total_gate_updates": tot_updates, "elapsed_s": dt_sim, "all_passed": True}
        print(f"[PASS] Full gate-by-gate sim cand_{tag:14s}: {len(vecs):2d}/{len(vecs):2d} vectors, {tot_updates:10,d} gate updates in {dt_sim}s")
    report["stage_timings_s"]["fips197_sim"] = round(time.monotonic() - ts, 3)

    # 4. 24 Adversarial negative tampers across AES-128, AES-192, and AES-256 (all rejected by BOTH V1 and Blind V2!)
    ts = time.monotonic()
    narrow128 = json.loads((AES_DIR / "candidates/aes128-exact-narrow-v1.json").read_text(encoding="utf-8"))
    wide128   = json.loads((AES_DIR / "candidates/aes128-exact-wide-v1.json").read_text(encoding="utf-8"))
    narrow192 = json.loads((AES_DIR / "candidates/aes192-exact-narrow-v1.json").read_text(encoding="utf-8"))
    wide192   = json.loads((AES_DIR / "candidates/aes192-exact-wide-v1.json").read_text(encoding="utf-8"))
    narrow256 = json.loads((AES_DIR / "candidates/aes256-exact-narrow-v1.json").read_text(encoding="utf-8"))
    wide256   = json.loads((AES_DIR / "candidates/aes256-exact-wide-v1.json").read_text(encoding="utf-8"))

    tampers = []
    d = copy.deepcopy(narrow128); d["ops"].append(["X", 256])
    tampers.append(("T01_128_narrow_flip_y0", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(wide128); d["ops"].append(["X", 383])
    tampers.append(("T02_128_wide_flip_y127", "aes128-exact-wide-v1", d))
    d = copy.deepcopy(narrow128); d["ops"].append(["X", 0])
    tampers.append(("T03_128_narrow_dirty_key", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(wide128); d["ops"].append(["X", 128])
    tampers.append(("T04_128_wide_dirty_pt", "aes128-exact-wide-v1", d))
    d = copy.deepcopy(narrow128); d["ops"].append(["X", 384])
    tampers.append(("T05_128_narrow_dirty_ancilla", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128); d["ancillas"] = 513
    tampers.append(("T06_128_narrow_ancilla_513", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128); d["blocks"][0]["ops"].append(["X", 8])
    tampers.append(("T07_128_narrow_sbox_bit_flip", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128); d["blocks"][0]["ops"].append(["X", 16])
    tampers.append(("T08_128_narrow_blk0_dirty_anc", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(wide128); d["blocks"][0]["ops"].append(["CX", 8, 16])
    tampers.append(("T09_128_wide_garb_depends_on_y", "aes128-exact-wide-v1", d))
    d = copy.deepcopy(wide128)
    for idx in range(len(d["ops"]) - 1, -1, -1):
        if d["ops"][idx][0] == "UNCALL":
            d["ops"].pop(idx)
            break
    tampers.append(("T10_128_wide_missing_uncall", "aes128-exact-wide-v1", d))
    d = copy.deepcopy(narrow128); d["ops"].append(["CCX", 0, 1, 384]); d["ops"].append(["CCX", 0, 1, 384])
    tampers.append(("T12_top_level_ccx_forbidden", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128)
    for idx, op in enumerate(d["ops"]):
        if op[0] == "CALL":
            anc_w = op[2][16]
            d["ops"].insert(idx, ["X", anc_w])
            break
    tampers.append(("T13_call_on_dirty_ancilla", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(wide128)
    for idx, op in enumerate(d["ops"]):
        if op[0] == "UNCALL":
            in_w = op[2][0]
            d["ops"].insert(idx, ["X", in_w])
            d["ops"].insert(idx + 2, ["X", in_w])
            break
    tampers.append(("T14_uncall_wrong_input", "aes128-exact-wide-v1", d))
    d = copy.deepcopy(narrow128); d["ops"].append(["CX", 384, 384])
    tampers.append(("T15_repeated_wire_cx", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128); d["blocks"][0]["ops"].append(["CX", 8, 9])
    tampers.append(("T16_target_to_target_cx", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128)
    for idx, op in enumerate(d["ops"]):
        if op[0] == "CALL":
            op[2][16] = 0
            break
    tampers.append(("T17_ancilla_on_key_wire", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128); d["ops"].append(["X", True])
    tampers.append(("T18_bool_wire", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128); d["ops"].append(["X", 384.0])
    tampers.append(("T19_float_wire", "aes128-exact-narrow-v1", d))
    d = copy.deepcopy(narrow128); d["extra_unexpected_key"] = 1
    tampers.append(("T20_unknown_json_key", "aes128-exact-narrow-v1", d))
    # AES-192 & AES-256 targeted tampers
    d = copy.deepcopy(narrow192); d["ancillas"] = 513
    tampers.append(("T21_192_narrow_ancilla_513", "aes192-exact-narrow-v1", d))
    d = copy.deepcopy(wide192); d["ops"].append(["X", 191])
    tampers.append(("T22_192_wide_dirty_key_hi", "aes192-exact-wide-v1", d))
    d = copy.deepcopy(narrow256); d["ops"].append(["X", 512])
    tampers.append(("T23_256_narrow_dirty_ancilla", "aes256-exact-narrow-v1", d))
    d = copy.deepcopy(wide256); d["ops"].append(["X", 384])
    tampers.append(("T24_256_wide_flip_y0", "aes256-exact-wide-v1", d))

    with tempfile.TemporaryDirectory() as td:
        tdp = pathlib.Path(td)
        for tname, inst, obj in tampers:
            fp = tdp / f"{tname}.json"
            fp.write_text(json.dumps(obj), encoding="utf-8")
            rc1, j1, _ = run_v(V1, inst, fp)
            rc2, j2, _ = run_v(V2, inst, fp)
            check(rc1 != 0 and not j1["passed"] and rc2 != 0 and not j2["passed"], f"TAMPER ESCAPED {tname}: V1={j1} V2={j2}")
            report["tampers"].append({"name": tname, "v1_rejected": True, "v2_rejected": True, "v1_err": j1["errors"][:1], "v2_err": j2["errors"][:1]})

        # T11: real duplicate JSON key tamper
        dup_fp = tdp / "T11_dup_key.json"
        raw = (AES_DIR / "candidates/aes128-exact-narrow-v1.json").read_text(encoding="utf-8").rstrip()
        check(raw.endswith("}"), "narrow JSON must end with }")
        dup_fp.write_text(raw[:-1] + ',"ancillas":512}\n', encoding="utf-8")
        rc1, j1, _ = run_v(V1, "aes128-exact-narrow-v1", dup_fp)
        rc2, j2, _ = run_v(V2, "aes128-exact-narrow-v1", dup_fp)
        check(rc1 != 0 and not j1["passed"] and rc2 != 0 and not j2["passed"], f"DUP KEY ESCAPED: V1={j1} V2={j2}")
        report["tampers"].append({"name": "T11_dup_json_key", "v1_rejected": True, "v2_rejected": True, "v1_err": j1["errors"][:1], "v2_err": j2["errors"][:1]})
        report["stage_timings_s"]["tampers"] = round(time.monotonic() - ts, 3)
        print(f"[PASS] Adversarial tampers: {len(report['tampers'])}/{len(report['tampers'])} rejected by BOTH V1 & V2 in {report['stage_timings_s']['tampers']}s.")

        # 5. Byte-for-byte determinism replay of build_aes_all_opt.py across ALL 6 boards!
        ts = time.monotonic()
        out_tmp = tdp / "repro"
        out_tmp.mkdir()
        gen_copy = out_tmp / "build_aes_all_opt.py"
        gen_copy.write_bytes(GEN.read_bytes())
        cp = subprocess.run([sys.executable, "-B", str(gen_copy)], cwd=str(out_tmp), capture_output=True, text=True)
        check(cp.returncode == 0, f"GEN REPRO FAIL: {cp.stderr}")
        for _tag, inst, _kb, _bfn, _lfn in BOARDS:
            fn = f"{inst}.json"
            cand_p = out_tmp / "candidates" / fn
            check(cand_p.exists(), f"Missing reproduced {fn}")
            h_new = hashlib.sha256(cand_p.read_bytes()).hexdigest()
            h_ref = hashlib.sha256((AES_DIR / "candidates" / fn).read_bytes()).hexdigest()
            check(h_new == h_ref, f"NON-DETERMINISTIC {fn}: {h_new} != {h_ref}")
            report["determinism"][fn] = {"reproduced_byte_for_byte": True, "sha256": h_ref}
        report["stage_timings_s"]["determinism"] = round(time.monotonic() - ts, 3)
        print(f"[PASS] Byte-for-byte determinism replay: build_aes_all_opt.py reproduces ALL 6/6 JSONs identically ({report['stage_timings_s']['determinism']}s).")

    report["total_sim_gate_updates"] = total_sim_updates
    report["elapsed_s"] = round(time.monotonic() - t0, 2)
    if "--write-report" in sys.argv[1:]:
        (AES_DIR / "verify_aes_all_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"ALL_AES_CHECKS_PASSED (6/6 boards, {len(report['tampers'])}/{len(report['tampers'])} tampers, {total_sim_updates:,} gate updates) in {report['elapsed_s']}s")

if __name__ == "__main__":
    main()
