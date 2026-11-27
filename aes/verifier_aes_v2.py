#!/usr/bin/env python3
"""QArena `aes` board: independent blind verifier V2, written from the frozen specification only.

Usage: python3 verifier_aes_v2.py <instance> <circuit.json>
"""
import json
import sys

INSTANCES = {"aes%d-exact-%s-v1" % (k, v): (k, v == "narrow")
             for k in (128, 192, 256) for v in ("wide", "narrow")}
MAX_BYTES = 64 << 20
MAX_QUBITS, NARROW_ANCILLAS = 16384, 512
MAX_RECORDS, MAX_CALLS, MAX_GATES = 1_000_000, 8192, 5_000_000
MAX_BLOCKS, MAX_BLOCK_ANCILLAS, MAX_BLOCK_GATES, MAX_BLOCK_GATES_TOTAL = 32, 256, 16384, 100_000
MAX_ATOMS = 32768
MAX_CONTAINERS, MAX_QUOTES, MAX_COMMAS = 1_250_000, 2_500_000, 8_000_000
ARITY = {"X": 2, "CX": 3, "CCX": 4}


class Bad(Exception):
    """The submission is rejected."""


# ---------------------------------------------------------------- AES (FIPS 197), built from scratch
def xtime(v):
    v <<= 1
    return v ^ 0x11B if v & 0x100 else v


def _make_sbox():
    exp, v = [], 1
    for _ in range(255):                      # powers of the generator 0x03
        exp.append(v)
        v ^= xtime(v)
    log = {e: i for i, e in enumerate(exp)}
    box = []
    for x in range(256):
        inv = exp[-log[x] % 255] if x else 0
        s = 0x63 ^ inv
        for r in range(1, 5):
            s ^= ((inv << r) | (inv >> (8 - r))) & 0xFF
        box.append(s)
    return box


SBOX = _make_sbox()
SINV = [0] * 256
for _x, _s in enumerate(SBOX):
    SINV[_s] = _x


def bxor(*bs):
    out = bs[0]
    for b in bs[1:]:
        out = tuple(p ^ q for p, q in zip(out, b))
    return out


def mul2(a):
    return (a[7], a[0] ^ a[7], a[1], a[2] ^ a[7], a[3] ^ a[7], a[4], a[5], a[6])


def aes_reference(nk, key, pt, sub):
    """KeyExpansion + Cipher over bytes given as 8-tuples of XOR expressions (ints whose bit 0 is
    the constant 1). sub(byte, where) is one S application. Returns the 16 ciphertext bytes."""
    nr = nk + 6
    w = [key[4 * i:4 * i + 4] for i in range(nk)]
    rc = 1
    for i in range(nk, 4 * (nr + 1)):
        t = w[i - 1]
        if i % nk == 0:
            t = [sub(b, "key expansion word %d byte %d" % (i, j)) for j, b in enumerate(t[1:] + t[:1])]
            t[0] = tuple(e ^ (rc >> b & 1) for b, e in enumerate(t[0]))
            rc = xtime(rc)
        elif nk > 6 and i % nk == 4:
            t = [sub(b, "key expansion word %d byte %d" % (i, j)) for j, b in enumerate(t)]
        w.append([bxor(p, q) for p, q in zip(w[i - nk], t)])
    keys = [b for word in w for b in word]
    st = [bxor(p, q) for p, q in zip(pt, keys)]
    for r in range(1, nr + 1):
        st = [sub(b, "round %d byte %d" % (r, i)) for i, b in enumerate(st)]
        st = [st[4 * ((c + row) % 4) + row] for c in range(4) for row in range(4)]
        if r < nr:
            st = [bxor(mul2(col[i]), mul2(col[(i + 1) % 4]), col[(i + 1) % 4], col[(i + 2) % 4], col[(i + 3) % 4])
                  for col in (st[c:c + 4] for c in range(0, 16, 4)) for i in range(4)]
        st = [bxor(p, q) for p, q in zip(st, keys[16 * r:])]
    return st


def selftest():
    """The same reference code on concrete bits must reproduce the FIPS 197 Appendix C vectors."""
    bits = lambda v: tuple(v >> b & 1 for b in range(8))
    value = lambda t: sum(e << b for b, e in enumerate(t))
    for nk, want in ((4, "69c4e0d86a7b0430d8cdb78070b4c55a"), (6, "dda97ca4864cdfe06eaf70a0ec0d7191"),
                     (8, "8ea2b7ca516745bfeafc49904b496089")):
        ct = aes_reference(nk, [bits(j) for j in range(4 * nk)], [bits(17 * j) for j in range(16)],
                           lambda t, _: bits(SBOX[value(t)]))
        if bytes(map(value, ct)).hex() != want:
            raise Bad("verifier self-test failed for AES-%d" % (32 * nk))


# ---------------------------------------------------------------- step 1: strict JSON and caps
def _pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Bad("duplicate key in a JSON object")
    return obj


def _reject(token):
    raise Bad("JSON number %s is not an integer" % token)


def load_strict(path):
    with open(path, "rb") as fh:
        raw = fh.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise Bad("file is larger than 64 MiB")
    if raw.count(b"[") + raw.count(b"{") > MAX_CONTAINERS:
        raise Bad("more than 1,250,000 arrays and objects")
    if raw.count(b'"') > MAX_QUOTES:
        raise Bad("more than 2,500,000 quotation marks")
    if raw.count(b",") > MAX_COMMAS:
        raise Bad("more than 8,000,000 commas")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                          parse_float=_reject, parse_constant=_reject)
    except (ValueError, RecursionError) as exc:
        raise Bad("invalid JSON: %s" % exc)


def wires_ok(ws, n):
    for w in ws:
        if type(w) is not int or not 0 <= w < n:
            return False
    return len(set(ws)) == len(ws)


def gate_ok(op, n, names):
    return (type(op) is list and len(op) >= 2 and type(op[0]) is str and op[0] in names
            and len(op) == ARITY[op[0]] and wires_ok(op[1:], n))


def validate(doc, k, narrow):
    """Returns (A, blocks, ops, toffoli, gates); blocks are (kind, ancillas, garbage, ops)."""
    if type(doc) is not dict or set(doc) != {"format", "ancillas", "blocks", "ops"}:
        raise Bad("top level must be an object with exactly the keys format, ancillas, blocks, ops")
    if doc["format"] != "aes-xor-v1":
        raise Bad('format must be "aes-xor-v1"')
    A, raw_blocks, ops = doc["ancillas"], doc["blocks"], doc["ops"]
    limit = NARROW_ANCILLAS if narrow else MAX_QUBITS - k - 256
    if type(A) is not int or not 0 <= A <= limit:
        raise Bad("ancillas must be an integer from 0 to %d for this instance" % limit)
    if type(raw_blocks) is not list or len(raw_blocks) > MAX_BLOCKS:
        raise Bad("blocks must be a list of at most %d blocks" % MAX_BLOCKS)
    blocks, total = [], 0
    for j, blk in enumerate(raw_blocks):
        if type(blk) is not dict or not {"kind", "ancillas", "ops"} <= set(blk) <= {"kind", "ancillas", "garbage", "ops"}:
            raise Bad("block %d: must be an object with keys kind, ancillas, ops and optional garbage" % j)
        kind, a, g, bops = blk["kind"], blk["ancillas"], blk.get("garbage", 0), blk["ops"]
        if kind not in ("S", "Si"):
            raise Bad('block %d: kind must be "S" or "Si"' % j)
        if type(a) is not int or not 0 <= a <= MAX_BLOCK_ANCILLAS:
            raise Bad("block %d: ancillas must be an integer from 0 to %d" % (j, MAX_BLOCK_ANCILLAS))
        if type(g) is not int or not 0 <= g <= a:
            raise Bad("block %d: garbage must be an integer from 0 to ancillas" % j)
        if type(bops) is not list or len(bops) > MAX_BLOCK_GATES:
            raise Bad("block %d: ops must be a list of at most %d gates" % (j, MAX_BLOCK_GATES))
        for i, op in enumerate(bops):
            if not gate_ok(op, 16 + a, ARITY):
                raise Bad("block %d op %d: not a valid X, CX or CCX gate on local wires" % (j, i))
        total += len(bops)
        blocks.append((kind, a, g, bops))
    if total > MAX_BLOCK_GATES_TOTAL:
        raise Bad("more than %d block gates in total" % MAX_BLOCK_GATES_TOTAL)
    if type(ops) is not list or len(ops) > MAX_RECORDS:
        raise Bad("ops must be a list of at most %d records" % MAX_RECORDS)
    n, first_anc = k + 256 + A, k + 256
    ccx = [sum(op[0] == "CCX" for op in blk[3]) for blk in blocks]
    calls = toffoli = gates = 0
    for i, op in enumerate(ops):
        if gate_ok(op, n, ("X", "CX")):
            gates += 1
            continue
        if not (type(op) is list and len(op) == 3 and op[0] in ("CALL", "UNCALL") and type(op[1]) is int
                and 0 <= op[1] < len(blocks) and type(op[2]) is list):
            raise Bad("ops[%d]: not a valid X, CX, CALL or UNCALL record (Toffoli gates only inside blocks)" % i)
        j, m = op[1], op[2]
        if len(m) != 16 + blocks[j][1] or not wires_ok(m, n):
            raise Bad("ops[%d]: the wire list must hold exactly 16 + a distinct global wires" % i)
        if min(m[16:], default=first_anc) < first_anc:
            raise Bad("ops[%d]: a block ancilla is not placed on a workspace wire" % i)
        calls += 1
        toffoli += ccx[j]
        gates += len(blocks[j][3])
    if calls > MAX_CALLS:
        raise Bad("more than %d CALL and UNCALL records" % MAX_CALLS)
    if gates > MAX_GATES:
        raise Bad("more than %d gates after expanding every call" % MAX_GATES)
    return A, blocks, ops, toffoli, gates


# ---------------------------------------------------------------- step 2: all 65,536 pairs (x, y)
LANE = (1 << 256) - 1                         # pair (x, y) lives at bit x + 256*y
FULL = (1 << 65536) - 1
REP = FULL // LANE                            # bit 0 of each of the 256 lanes
X_BITS = [sum(1 << x for x in range(256) if x >> b & 1) * REP for b in range(8)]
Y_BITS = [sum(LANE << 256 * y for y in range(256) if y >> b & 1) for b in range(8)]


def check_block(j, block):
    kind, a, g, bops = block
    table = SBOX if kind == "S" else SINV
    w = X_BITS + Y_BITS + [0] * a
    for op in bops:
        if op[0] == "CCX":
            w[op[3]] ^= w[op[1]] & w[op[2]]
        elif op[0] == "CX":
            w[op[2]] ^= w[op[1]]
        else:
            w[op[1]] ^= FULL
    want = [Y_BITS[b] ^ sum(1 << x for x in range(256) if table[x] >> b & 1) * REP for b in range(8)]
    errs = []
    if w[:8] != X_BITS:
        errs.append("block %d: the input byte x is not left unchanged" % j)
    if w[8:16] != want:
        errs.append("block %d: the targets do not hold y xor %s(x) on all 65,536 pairs" % (j, kind))
    if any(w[16 + g:]):
        errs.append("block %d: a non-garbage ancilla does not return to 0" % j)
    if any(v != (v & LANE) * REP for v in w[16:16 + g]):
        errs.append("block %d: a garbage wire depends on y" % j)
    return errs


# ---------------------------------------------------------------- step 3: symbolic replay
def replay_and_compare(k, n, blocks, ops):
    """Wires hold XORs of atoms as int bitmasks: bit 0 = constant 1, bit w+1 = input wire w."""
    nin = k + 256
    E = [1 << (w + 1) for w in range(nin)] + [0] * (n - nin)
    apps, owner, garb, used = {}, {}, {}, [nin + 1]

    def fresh(count):
        base = used[0]
        used[0] = base + count
        if used[0] > MAX_ATOMS:
            raise Bad("more than %d atoms in the replay" % MAX_ATOMS)
        return base

    def sbox(kind, ins, create=True):
        lo = ins[0]
        if lo and not lo & (lo - 1):          # inverse rewrite: the 8 output atoms of one application
            src = owner.get(lo.bit_length() - 1)
            if src and src[0] != kind and all(ins[b] == lo << b for b in range(8)):
                return src[1]
        base = apps.get((kind, ins))
        if base is None:
            if not create:
                return None
            base = apps[kind, ins] = fresh(8)
            owner[base] = (kind, ins)
        return tuple(1 << (base + b) for b in range(8))

    for i, op in enumerate(ops):
        name = op[0]
        if name == "CX":
            E[op[2]] ^= E[op[1]]
        elif name == "X":
            E[op[1]] ^= 1
        else:
            j, m = op[1], op[2]
            kind, _, g, _ = blocks[j]
            ins, anc, call = tuple(E[w] for w in m[:8]), m[16:], name == "CALL"
            gb = garb.get((j, ins)) if g else 0
            if call:
                if any(E[w] for w in anc):
                    raise Bad("ops[%d]: CALL uses an ancilla that does not hold 0" % i)
                if gb is None:
                    gb = garb[j, ins] = fresh(g)
            elif gb is None or any(E[w] != ((1 << (gb + q)) if q < g else 0) for q, w in enumerate(anc)):
                raise Bad("ops[%d]: UNCALL needs the garbage left by an earlier CALL with the same "
                          "input expressions and 0 on the other ancillas" % i)
            for w, e in zip(m[8:16], sbox(kind, ins)):
                E[w] ^= e
            for q in range(g):
                E[anc[q]] = (1 << (gb + q)) if call else 0

    def sub(byte, where):
        out = sbox("S", byte, create=False)
        if out is None:
            raise Bad("replay: the AES S-box input at %s was never fed to an S block" % where)
        return out

    byte = lambda first: tuple(1 << (first + b + 1) for b in range(8))
    ct = aes_reference(k // 32, [byte(8 * j) for j in range(k // 8)], [byte(k + 8 * j) for j in range(16)], sub)
    for w in range(n):
        want = 1 << (w + 1) if w < nin else 0
        if k + 128 <= w < nin:
            want ^= ct[(w - k - 128) // 8][(w - k - 128) % 8]
        if E[w] != want:
            region = "key" if w < k else "plaintext" if w < k + 128 else "output" if w < nin else "workspace"
            raise Bad("replay: %s wire %d does not hold its required final expression" % (region, w))


def toffoli_depth(n, blocks, ops):
    lev = [0] * n
    seqs = []
    for blk in blocks:
        fwd = [tuple(op[1:]) for op in blk[3] if op[0] != "X"]
        seqs.append((fwd, fwd[::-1]))
    for op in ops:
        name = op[0]
        if name == "CX":
            c, t = op[1], op[2]
            if lev[c] > lev[t]:
                lev[t] = lev[c]
            else:
                lev[c] = lev[t]
        elif name != "X":
            m = op[2]
            L = [lev[w] for w in m]
            for gate in seqs[op[1]][name == "UNCALL"]:
                if len(gate) == 2:
                    c, t = gate
                    if L[c] > L[t]:
                        L[t] = L[c]
                    else:
                        L[c] = L[t]
                else:
                    a, b, t = gate
                    L[a] = L[b] = L[t] = max(L[a], L[b], L[t]) + 1
            for w, v in zip(m, L):
                lev[w] = v
    return max(lev)


# ---------------------------------------------------------------- driver
def verify_aes_circuit(instance, path):
    res = {"passed": False, "toffoli": None, "toffoli_depth": None, "qubits": None, "gates": None,
           "ancillas": None, "errors": []}
    try:
        if instance not in INSTANCES:
            raise Bad("unknown instance %r" % (instance,))
        k, narrow = INSTANCES[instance]
        selftest()
        A, blocks, ops, toffoli, gates = validate(load_strict(path), k, narrow)
        n = k + 256 + A
        res.update(toffoli=toffoli, qubits=n, gates=gates, ancillas=A)
        res["errors"] = [e for j, blk in enumerate(blocks) for e in check_block(j, blk)]
        if not res["errors"]:
            replay_and_compare(k, n, blocks, ops)
            res["toffoli_depth"] = toffoli_depth(n, blocks, ops)
            res["passed"] = True
    except Bad as exc:
        res["errors"].append(str(exc))
    except Exception as exc:                  # fail closed on anything unexpected
        res["errors"].append("verifier error: %s: %s" % (type(exc).__name__, exc))
    return res


def main(argv):
    if len(argv) != 3:
        print("usage: verifier_aes_v2.py <instance> <circuit.json>", file=sys.stderr)
        return 1
    res = verify_aes_circuit(argv[1], argv[2])
    print(json.dumps(res))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
