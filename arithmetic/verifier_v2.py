#!/usr/bin/env python3
"""verifier_v2.py - independent verifier for QArena reversible and
measurement-assisted ("-mx") circuits on the `rslocator` and `intsqrt` boards.

Standard library only.

API:
    verify_circuit(board, instance, path) -> dict with keys
        passed (bool), toffoli (int), gates (int), ancillas (int),
        mx_count (int), errors (list[str])

CLI:
    python3 verifier_v2.py <board> <instance> <circuit.json>
    prints the result as JSON, exit status 0 iff passed else 1.

Method
------
The circuit is first checked structurally (strict JSON, gate set, arities,
wire ranges, liveness, record indices).  It is then simulated exhaustively on
the whole checked input set at once with bit-slicing: every wire is a Python
integer holding one bit per checked input (all promised syndrome tuples for
`rslocator`, all 2^n inputs for `intsqrt`).

For -mx instances the phase polynomial is tracked as one bit-sliced column per
measurement record plus the constant column p0:
    MX q            -> rec_phase[j] = wire[q]          (wire q becomes inactive)
    PZ q bits value -> rec_phase[k] ^= wire[q] for k in bits;
                       p0 ^= wire[q] if value == 0
Every column must be constant (all 0 or all 1) on the checked set.

A record column is checked and released right after the last op that
references it, and the checked set is processed in blocks whose size is chosen
from the peak number of simultaneously open records, so memory stays bounded
even for circuits with very many measurements.
"""

import json
import sys
from itertools import combinations

__all__ = ["verify_circuit", "main"]

_MAX_ERRORS = 20
_MAX_PHASE_DETAIL = 8
_MIN_CHUNK_BITS = 1 << 12
_CHUNK_BITS_CAP = 1 << 18
_SIM_BUDGET_BYTES = 384 * 1024 * 1024

_USAGE = "usage: verifier_v2.py <board> <instance> <circuit.json>"


class _Reject(Exception):
    """Raised for any condition that makes the submission invalid."""


# --------------------------------------------------------------------------
# Instance tables
# --------------------------------------------------------------------------

# name -> (m, primitive poly, t, max_anc, max_ops, number of promised tuples)
_RS_BASE = {
    "rs-q16-t2-a64": (4, 0x13, 2, 64, 4096, 23851),
    "rs-q32-t2-a96": (5, 0x25, 2, 96, 4096, 447827),
    "rs-q16-t3-a160": (4, 0x13, 3, 160, 8192, 1559476),
}

# name -> (n, max_anc, max_ops)
_ISQRT_BASE = {
    "isqrt-n16-a16": (16, 16, 131072),
    "isqrt-n16-a64": (16, 64, 131072),
    "isqrt-n20-a20": (20, 20, 131072),
    "isqrt-n20-a80": (20, 80, 131072),
}

_BOARDS = ("rslocator", "intsqrt")


def _make_instances():
    table = {}
    for name, (m, poly, t, max_anc, max_ops, count) in _RS_BASE.items():
        for mx in (False, True):
            table[("rslocator", name + ("-mx" if mx else ""))] = {
                "board": "rslocator",
                "mx": mx,
                "max_anc": max_anc,
                "max_ops": max_ops,
                "n_in": 2 * t * m,
                "n_out": t * m,
                "m": m,
                "poly": poly,
                "t": t,
                "count": count,
                "key": ("rs", m, poly, t),
            }
    for name, (n, max_anc, max_ops) in _ISQRT_BASE.items():
        for mx in (False, True):
            table[("intsqrt", name + ("-mx" if mx else ""))] = {
                "board": "intsqrt",
                "mx": mx,
                "max_anc": max_anc,
                "max_ops": max_ops,
                "n_in": n,
                "n_out": n // 2,
                "n": n,
                "count": 1 << n,
                "key": ("isqrt", n),
            }
    return table


_INSTANCES = _make_instances()
_CHECKED_CACHE = {}


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def _short(x):
    try:
        r = repr(x)
    except Exception:
        r = "<unprintable>"
    if len(r) > 40:
        r = r[:37] + "..."
    return r


def _lowbit(x):
    return (x & -x).bit_length() - 1


if hasattr(int, "bit_count"):
    def _popcount(x):
        return x.bit_count()
else:
    def _popcount(x):
        return bin(x).count("1")


def _symbols(value, m, count):
    mask = (1 << m) - 1
    return "(" + ",".join(
        "0x%x" % ((value >> (m * i)) & mask) for i in range(count)) + ")"


# --------------------------------------------------------------------------
# Strict JSON loading
# --------------------------------------------------------------------------

def _no_dup_object(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise _Reject("duplicate JSON key %s" % _short(k))
        d[k] = v
    return d


def _no_constant(name):
    raise _Reject("invalid JSON constant %s" % name)


def _load_strict(path):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except (OSError, TypeError, ValueError) as exc:
        raise _Reject("cannot read circuit file: %s" % exc)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _Reject("circuit file is not valid UTF-8: %s" % exc)
    try:
        return json.loads(text, object_pairs_hook=_no_dup_object,
                          parse_constant=_no_constant)
    except _Reject:
        raise
    except RecursionError:
        raise _Reject("invalid JSON: nesting too deep")
    except ValueError as exc:
        raise _Reject("invalid JSON: %s" % exc)


# --------------------------------------------------------------------------
# Checked input sets (bit-sliced columns)
# --------------------------------------------------------------------------

def _build_isqrt(n):
    """Columns for all x in 0..2^n-1; bit x of a column is the wire value."""
    h = n // 2
    total = 1 << n
    ins = []
    for i in range(n):
        k = 1 << i
        p = ((1 << k) - 1) << k
        width = 2 * k
        while width < total:
            p |= p << width
            width *= 2
        ins.append(p)
    outs = []
    for b in range(h):
        # y = v exactly for x in [v^2, (v+1)^2), an interval of 2v+1 values.
        s = b"".join((b"1" if (v >> b) & 1 else b"0") * (2 * v + 1)
                     for v in range(1 << h))
        if len(s) != total:
            raise RuntimeError("internal: isqrt table size mismatch")
        outs.append(int(s[::-1], 2))
    return total, ins, outs


def _gf_mul_table(m, poly):
    q = 1 << m

    def mul(a, b):
        r = 0
        while b:
            if b & 1:
                r ^= a
            b >>= 1
            a <<= 1
            if a & q:
                a ^= poly
        return r

    return [[mul(a, b) for b in range(q)] for a in range(q)]


def _build_rs(m, poly, t, expect_count):
    """Columns for every promised syndrome tuple (0..t errors).

    Tuple order: by number of errors, then by location set, then by the
    magnitude vector.  Bit i of each column belongs to tuple i.
    """
    q = 1 << m
    mul = _gf_mul_table(m, poly)
    nz = range(1, q)
    # scale[c] maps magnitude e -> c*e (as a bytes.translate table)
    scale = [bytes(mul[c][e] if e < q else 0 for e in range(256))
             for c in range(q)]
    syn = [[b"\x00"] for _ in range(2 * t)]   # zero-error pattern first
    lam = [[b"\x00"] for _ in range(t)]
    for k in range(1, t + 1):
        block = (q - 1) ** k
        contrib = []
        for r in range(k):
            inner = (q - 1) ** (k - 1 - r)
            outer = (q - 1) ** r
            pat = b"".join(bytes((e,)) * inner for e in nz) * outer
            contrib.append([None] + [
                int.from_bytes(pat.translate(scale[c]), "little") for c in nz])
        for locs in combinations(nz, k):
            # L(x) = prod (1 + a x): elementary symmetric polynomials
            el = [1] + [0] * t
            for a in locs:
                for d in range(t, 0, -1):
                    el[d] ^= mul[el[d - 1]][a]
            for d in range(t):
                lam[d].append(bytes((el[d + 1],)) * block)
            pws = list(locs)                       # a_r^1
            for j in range(2 * t):                 # S_{j+1}
                acc = 0
                for r in range(k):
                    acc ^= contrib[r][pws[r]]
                syn[j].append(acc.to_bytes(block, "little"))
                pws = [mul[p][a] for p, a in zip(pws, locs)]
    bit_tabs = [bytes(49 if (v >> b) & 1 else 48 for v in range(256))
                for b in range(m)]

    def columns(symbol_chunks):
        cols = []
        for chunks in symbol_chunks:
            data = b"".join(chunks)
            if len(data) != expect_count:
                raise RuntimeError("internal: promised tuple count mismatch "
                                   "(%d != %d)" % (len(data), expect_count))
            data = data[::-1]
            for b in range(m):
                cols.append(int(data.translate(bit_tabs[b]), 2))
        return cols

    return expect_count, columns(syn), columns(lam)


def _checked_set(inst):
    key = inst["key"]
    got = _CHECKED_CACHE.get(key)
    if got is None:
        if inst["board"] == "intsqrt":
            got = _build_isqrt(inst["n"])
        else:
            got = _build_rs(inst["m"], inst["poly"], inst["t"], inst["count"])
        _CHECKED_CACHE[key] = got
    return got


def _describe_input(inst, ins, idx):
    value = 0
    for i, col in enumerate(ins):
        value |= ((col >> idx) & 1) << i
    if inst["board"] == "intsqrt":
        return "x=%d" % value
    return "S=" + _symbols(value, inst["m"], 2 * inst["t"])


def _format_output(inst, value):
    if inst["board"] == "intsqrt":
        return "y=%d" % value
    return "lambda=" + _symbols(value, inst["m"], inst["t"])


# --------------------------------------------------------------------------
# Structural validation / compilation
# --------------------------------------------------------------------------
# Compiled op codes (all 4-tuples):
#   (0, t, 0, 0)            X
#   (1, c, t, 0)            CX
#   (2, c1, c2, t)          CCX
#   (3, q, j, final)        MX  (record j; final=1 if never referenced later)
#   (4, q, 0, 0)            RZ
#   (5, q, bits, fin)       PZ with value == 1
#   (6, q, bits, fin)       PZ with value == 0
# `fin` lists the records whose phase column is final after this op.

def _compile(ops, inst, anc, errors):
    base = inst["n_in"] + inst["n_out"]
    nw = base + anc
    mx = inst["mx"]
    live = bytearray(b"\x01") * nw
    prog = []
    append = prog.append
    last_use = []
    tof = 0

    def wires_ok(i, name, args):
        for x in args:
            if type(x) is not int or x < 0 or x >= nw:
                errors.append("op %d (%s): %s is not a valid wire index "
                              "(0..%d)" % (i, name, _short(x), nw - 1))
                return False
        return True

    def arity(i, name, n, want):
        if n != want:
            errors.append("op %d (%s): expected %d operand(s), got %d"
                          % (i, name, want - 1, n - 1))
            return False
        return True

    for i, op in enumerate(ops):
        if len(errors) >= _MAX_ERRORS:
            errors.append("too many errors; remaining ops not checked")
            break
        if type(op) is not list or not op or type(op[0]) is not str:
            errors.append("op %d: must be a non-empty list starting with a "
                          "gate name, got %s" % (i, _short(op)))
            continue
        name = op[0]
        n = len(op)
        if name == "CCX":
            if not arity(i, name, n, 4):
                continue
            a, b, c = op[1], op[2], op[3]
            if not wires_ok(i, name, (a, b, c)):
                continue
            if a == b or a == c or b == c:
                errors.append("op %d (CCX): operands must be distinct" % i)
                continue
            if not (live[a] and live[b] and live[c]):
                errors.append("op %d (CCX): operand wire is not live" % i)
                continue
            tof += 1
            append((2, a, b, c))
        elif name == "CX":
            if not arity(i, name, n, 3):
                continue
            a, b = op[1], op[2]
            if not wires_ok(i, name, (a, b)):
                continue
            if a == b:
                errors.append("op %d (CX): operands must be distinct" % i)
                continue
            if not (live[a] and live[b]):
                errors.append("op %d (CX): operand wire is not live" % i)
                continue
            append((1, a, b, 0))
        elif name == "X":
            if not arity(i, name, n, 2):
                continue
            a = op[1]
            if not wires_ok(i, name, (a,)):
                continue
            if not live[a]:
                errors.append("op %d (X): wire %d is not live" % (i, a))
                continue
            append((0, a, 0, 0))
        elif name == "MX" or name == "RZ" or name == "PZ":
            if not mx:
                errors.append("op %d: gate %s is not allowed on a non-mx "
                              "instance" % (i, name))
                continue
            if name == "MX":
                if not arity(i, name, n, 2):
                    continue
                q = op[1]
                if not wires_ok(i, name, (q,)):
                    continue
                if q < base:
                    errors.append("op %d (MX): wire %d is not a workspace "
                                  "wire" % (i, q))
                    continue
                if not live[q]:
                    errors.append("op %d (MX): wire %d is not live" % (i, q))
                    continue
                live[q] = 0
                last_use.append(len(prog))
                append((3, q, len(last_use) - 1, 0))
            elif name == "RZ":
                if not arity(i, name, n, 2):
                    continue
                q = op[1]
                if not wires_ok(i, name, (q,)):
                    continue
                if q < base:
                    errors.append("op %d (RZ): wire %d is not a workspace "
                                  "wire" % (i, q))
                    continue
                if live[q]:
                    errors.append("op %d (RZ): wire %d is live and cannot be "
                                  "reset" % (i, q))
                    continue
                live[q] = 1
                append((4, q, 0, 0))
            else:
                if not arity(i, name, n, 4):
                    continue
                q, bits, value = op[1], op[2], op[3]
                if not wires_ok(i, name, (q,)):
                    continue
                if not live[q]:
                    errors.append("op %d (PZ): wire %d is not live" % (i, q))
                    continue
                if type(bits) is not list:
                    errors.append("op %d (PZ): bits must be a list" % i)
                    continue
                nrec = len(last_use)
                prev = -1
                good = True
                for k in bits:
                    if type(k) is not int or k <= prev or k >= nrec:
                        good = False
                        break
                    prev = k
                if not good:
                    errors.append("op %d (PZ): bits must be a strictly "
                                  "increasing list of existing record "
                                  "indices (< %d)" % (i, nrec))
                    continue
                if type(value) is not int or (value != 0 and value != 1):
                    errors.append("op %d (PZ): value must be the integer 0 "
                                  "or 1" % i)
                    continue
                pos = len(prog)
                for k in bits:
                    last_use[k] = pos
                append((5 if value else 6, q, tuple(bits), ()))
        else:
            errors.append("op %d: unknown gate %s" % (i, _short(name)))

    nrec = len(last_use)
    if errors:
        return prog, tof, nrec, 0

    dead = [q for q in range(base, nw) if not live[q]]
    if dead:
        errors.append("%d workspace wire(s) not live at end of circuit "
                      "(e.g. wire %d)" % (len(dead), dead[0]))
        return prog, tof, nrec, 0

    # Attach record finalisation points and compute the peak number of
    # simultaneously open record columns.
    fin_at = {}
    for j, pos in enumerate(last_use):
        fin_at.setdefault(pos, []).append(j)
    open_now = 0
    peak = 0
    if nrec:
        for pos, op in enumerate(prog):
            k = op[0]
            if k == 3:
                open_now += 1
                if open_now > peak:
                    peak = open_now
                if pos in fin_at:
                    prog[pos] = (3, op[1], op[2], 1)
                    open_now -= 1
            elif k >= 5:
                js = fin_at.get(pos)
                if js:
                    prog[pos] = (k, op[1], op[2], tuple(js))
                    open_now -= len(js)
    return prog, tof, nrec, peak


# --------------------------------------------------------------------------
# Bit-sliced simulation
# --------------------------------------------------------------------------

class _State(object):
    __slots__ = ("nrec", "rstat", "phase_examples",
                 "bad_in", "bad_out", "bad_anc",
                 "ex_in", "ex_out", "ex_anc")

    def __init__(self, nrec):
        self.nrec = nrec
        # per record (index nrec is p0): 0/1 constant value, 2 unset, 3 bad
        self.rstat = bytearray(b"\x02") * (nrec + 1)
        self.phase_examples = {}
        self.bad_in = 0
        self.bad_out = 0
        self.bad_anc = 0
        self.ex_in = None
        self.ex_out = None
        self.ex_anc = None


def _phase_check(st, j, v, full, off):
    stat = st.rstat
    if v == 0:
        s = 0
    elif v == full:
        s = 1
    else:
        if stat[j] != 3:
            stat[j] = 3
            if len(st.phase_examples) < _MAX_PHASE_DETAIL:
                d = v ^ (full if v & 1 else 0)
                st.phase_examples[j] = (off, off + _lowbit(d))
        return
    prev = stat[j]
    if prev == 2:
        stat[j] = s
    elif prev != s and prev != 3:
        # constant inside every block so far, but not across blocks
        stat[j] = 3
        if len(st.phase_examples) < _MAX_PHASE_DETAIL:
            st.phase_examples[j] = (0, off)


def _simulate_chunk(prog, nw, n_in, n_out, ins, outs, nb, off, st):
    full = (1 << nb) - 1
    w = list(ins)
    w.extend([0] * (nw - n_in))
    rec = {}
    p0 = 0
    check = _phase_check
    for k, a, b, c in prog:
        if k == 2:
            w[c] ^= w[a] & w[b]
        elif k == 1:
            w[b] ^= w[a]
        elif k == 0:
            w[a] ^= full
        elif k == 3:
            if c:
                check(st, b, w[a], full, off)
            else:
                rec[b] = w[a]
            w[a] = 0
        elif k == 4:
            w[a] = 0
        else:
            f = w[a]
            if k == 6:
                p0 ^= f
            for j in b:
                rec[j] ^= f
            for j in c:
                check(st, j, rec.pop(j), full, off)
    check(st, st.nrec, p0, full, off)

    base = n_in + n_out
    d_in = 0
    for i in range(n_in):
        d_in |= w[i] ^ ins[i]
    d_out = 0
    for i in range(n_out):
        d_out |= w[n_in + i] ^ outs[i]
    d_anc = 0
    for i in range(base, nw):
        d_anc |= w[i]

    if d_in:
        st.bad_in += _popcount(d_in)
        if st.ex_in is None:
            bit = _lowbit(d_in)
            wire = 0
            for i in range(n_in):
                if ((w[i] ^ ins[i]) >> bit) & 1:
                    wire = i
                    break
            st.ex_in = (off + bit, wire)
    if d_out:
        st.bad_out += _popcount(d_out)
        if st.ex_out is None:
            bit = _lowbit(d_out)
            got = 0
            exp = 0
            for i in range(n_out):
                got |= ((w[n_in + i] >> bit) & 1) << i
                exp |= ((outs[i] >> bit) & 1) << i
            st.ex_out = (off + bit, exp, got)
    if d_anc:
        st.bad_anc += _popcount(d_anc)
        if st.ex_anc is None:
            bit = _lowbit(d_anc)
            wire = base
            for i in range(base, nw):
                if (w[i] >> bit) & 1:
                    wire = i
                    break
            st.ex_anc = (off + bit, wire)


def _run(prog, inst, anc, nrec, peak, total, ins, outs, errors):
    n_in = inst["n_in"]
    n_out = inst["n_out"]
    nw = n_in + n_out + anc

    # Block size: bounded by a memory budget for all simultaneously live
    # columns, and capped so individual integers stay cache/allocator friendly.
    cols = nw + peak + n_in + n_out + 8
    per_col_bytes = _SIM_BUDGET_BYTES // cols
    max_bits = min(_CHUNK_BITS_CAP, max(_MIN_CHUNK_BITS,
                                        (per_col_bytes - 64) * 7))
    chunk = _MIN_CHUNK_BITS
    while chunk * 2 <= max_bits:
        chunk *= 2
    if chunk >= total:
        chunk = total

    st = _State(nrec)
    off = 0
    while off < total:
        nb = min(chunk, total - off)
        if off == 0 and nb == total:
            ins_c, outs_c = ins, outs
        else:
            mask = (1 << nb) - 1
            ins_c = [(c >> off) & mask for c in ins]
            outs_c = [(c >> off) & mask for c in outs]
        _simulate_chunk(prog, nw, n_in, n_out, ins_c, outs_c, nb, off, st)
        off += nb

    if st.bad_in:
        idx, wire = st.ex_in
        errors.append("input wires not restored on %d of %d checked inputs "
                      "(e.g. wire %d for %s)"
                      % (st.bad_in, total, wire,
                         _describe_input(inst, ins, idx)))
    if st.bad_out:
        idx, exp, got = st.ex_out
        errors.append("output wires incorrect on %d of %d checked inputs "
                      "(e.g. %s: expected %s, got %s)"
                      % (st.bad_out, total, _describe_input(inst, ins, idx),
                         _format_output(inst, exp), _format_output(inst, got)))
    if st.bad_anc:
        idx, wire = st.ex_anc
        errors.append("workspace wires not returned to |0> on %d of %d "
                      "checked inputs (e.g. wire %d for %s)"
                      % (st.bad_anc, total, wire,
                         _describe_input(inst, ins, idx)))

    rstat = st.rstat
    if rstat[nrec] == 3:
        msg = "constant phase column p0 is not constant on the checked set"
        ex = st.phase_examples.get(nrec)
        if ex is not None:
            msg += " (differs between %s and %s)" % (
                _describe_input(inst, ins, ex[0]),
                _describe_input(inst, ins, ex[1]))
        errors.append(msg)
    bad_recs = rstat.count(3) - (1 if rstat[nrec] == 3 else 0)
    if bad_recs:
        shown = 0
        for j in sorted(st.phase_examples):
            if j == nrec:
                continue
            a, b = st.phase_examples[j]
            errors.append("phase column of measurement record r_%d is not "
                          "constant on the checked set (differs between %s "
                          "and %s)" % (j, _describe_input(inst, ins, a),
                                       _describe_input(inst, ins, b)))
            shown += 1
        if bad_recs > shown:
            errors.append("%d %smeasurement record(s) have non-constant "
                          "phase columns" % (bad_recs - shown,
                                             "more " if shown else ""))


# --------------------------------------------------------------------------
# Top level
# --------------------------------------------------------------------------

def _verify(board, instance, path, result):
    errors = result["errors"]
    if not isinstance(board, str) or board not in _BOARDS:
        raise _Reject("unknown board %s (expected one of: %s)"
                      % (_short(board), ", ".join(_BOARDS)))
    inst = _INSTANCES.get((board, instance)) if isinstance(instance, str) \
        else None
    if inst is None:
        raise _Reject("unknown instance %s for board %s"
                      % (_short(instance), board))

    data = _load_strict(path)
    if type(data) is not dict:
        raise _Reject("top-level JSON value must be an object")
    keys = set(data)
    want = {"ancillas", "ops"}
    if keys != want:
        parts = []
        missing = sorted(want - keys)
        extra = sorted(keys - want)
        if missing:
            parts.append("missing key(s): " + ", ".join(missing))
        if extra:
            parts.append("unexpected key(s): "
                         + ", ".join(_short(k) for k in extra))
        raise _Reject('top-level object must have exactly the keys '
                      '"ancillas" and "ops" (%s)' % "; ".join(parts))

    anc = data["ancillas"]
    ops = data["ops"]
    ok = True
    if type(anc) is not int:
        errors.append('"ancillas" must be an integer (not bool/float/other)')
        ok = False
    elif not 0 <= anc <= inst["max_anc"]:
        errors.append('"ancillas" out of range (need 0 <= ancillas <= %d)'
                      % inst["max_anc"])
        ok = False
    else:
        result["ancillas"] = anc
    if type(ops) is not list:
        errors.append('"ops" must be a list')
        ok = False
    else:
        result["gates"] = len(ops)
        if len(ops) > inst["max_ops"]:
            errors.append("too many ops: %d > %d"
                          % (len(ops), inst["max_ops"]))
            ok = False
    if not ok:
        return

    prog, tof, nrec, peak = _compile(ops, inst, anc, errors)
    result["toffoli"] = tof
    result["mx_count"] = nrec
    if errors:
        return

    total, ins, outs = _checked_set(inst)
    _run(prog, inst, anc, nrec, peak, total, ins, outs, errors)
    if not errors:
        result["passed"] = True


def verify_circuit(board: str, instance: str, path: str) -> dict:
    """Verify the circuit file `path` against `instance` of `board`.

    Never raises for bad submissions; all problems are reported in
    result["errors"] and result["passed"] is False.
    """
    result = {
        "passed": False,
        "toffoli": 0,
        "gates": 0,
        "ancillas": 0,
        "mx_count": 0,
        "errors": [],
    }
    errors = result["errors"]
    try:
        _verify(board, instance, path, result)
    except _Reject as exc:
        errors.append(str(exc))
    except MemoryError:
        errors.append("verifier ran out of memory")
    except RecursionError:
        errors.append("verifier recursion limit exceeded")
    except Exception as exc:  # defensive: never report a pass on a crash
        errors.append("internal verifier error: %s: %s"
                      % (type(exc).__name__, exc))
    if errors:
        result["passed"] = False
    return result


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 3:
        result = {
            "passed": False,
            "toffoli": 0,
            "gates": 0,
            "ancillas": 0,
            "mx_count": 0,
            "errors": [_USAGE],
        }
    else:
        result = verify_circuit(args[0], args[1], args[2])
    sys.stdout.write(json.dumps(result) + "\n")
    sys.stdout.flush()
    return 0 if result.get("passed") is True else 1


if __name__ == "__main__":
    sys.exit(main())
