#!/usr/bin/env python3
"""Generate exact AES-128 XOR oracles using only Python's standard library."""

import json
from collections import defaultdict
from pathlib import Path


def indices(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def xor_wires(src, dst):
    return [("CX", a, b) for a, b in zip(src, dst, strict=True)]


def rref(rows, wires):
    """Reduce the linear row maps using CNOTs on their corresponding wires."""
    rows = list(rows)
    ops = []
    columns = 0
    for row in rows:
        columns |= row
    rank = 0
    for bit in indices(columns):
        pivot = next((j for j in range(rank, len(rows)) if rows[j] >> bit & 1), None)
        if pivot is None:
            continue
        if pivot != rank:
            rows[pivot], rows[rank] = rows[rank], rows[pivot]
            a, b = wires[rank], wires[pivot]
            ops.extend([("CX", a, b), ("CX", b, a), ("CX", a, b)])
        for j, value in enumerate(rows):
            if j != rank and value >> bit & 1:
                rows[j] ^= rows[rank]
                ops.append(("CX", wires[rank], wires[j]))
        rank += 1
    return rows, ops


def linear(wires, rows):
    """An invertible affine map, using bit 0 of each row for the constant."""
    reduced, undo = rref([row >> 1 for row in rows], wires)
    assert reduced == [1 << i for i in range(len(wires))]
    return undo[::-1] + [("X", wire) for wire, row in zip(wires, rows) if row & 1]


def basis(rows):
    pivots = {}
    for row in rows:
        while row:
            pivot = row.bit_length() - 1
            if pivot not in pivots:
                pivots[pivot] = row
                break
            row ^= pivots[pivot]
    return list(pivots.values())


def accumulate(ops, wires, mask, target):
    if mask & 1:
        ops.append(("X", target))
    ops.extend(("CX", wires[i - 1], target) for i in indices(mask & ~1))


def split_products(products, outputs):
    used = 0
    for a, b in products:
        used |= a | b
    core, leaves = [], []
    for i, (a, b) in enumerate(products, 9):
        if used >> i & 1:
            core.append((a, b, i))
        else:
            direction = sum(((mask >> i) & 1) << j for j, mask in enumerate(outputs))
            assert direction
            leaves.append((a, b, direction))
    return core, leaves, [v & (used | 511) for v in outputs]


def output_layers(leaves):
    """Partition the output directions into linearly independent batches."""
    for count in range(1, len(leaves) + 1):
        groups = [[] for _ in range(count)]

        def place(i):
            if i == len(leaves):
                return True
            for group in groups:
                if len(basis([leaves[j][2] for j in group] + [leaves[i][2]])) > len(group):
                    group.append(i)
                    if place(i + 1):
                        return True
                    group.pop()
                    if not group:
                        break
            return False

        if place(0):
            return groups


def inject(ops, controls, leaves, groups):
    """Apply one CCX per leaf by conjugating the arbitrary target byte."""
    output = list(range(8, 16))
    for group in groups:
        columns = [leaves[i][2] for i in group]
        for j in range(8):
            if len(columns) < 8 and len(basis(columns + [1 << j])) > len(columns):
                columns.append(1 << j)
        rows = [sum(((col >> j) & 1) << (1 + i) for i, col in enumerate(columns))
                for j in range(8)]
        transform = linear(output, rows)
        ops.extend(reversed(transform))
        for i, target in zip(group, output):
            a, b, prep = controls(i)
            ops.extend(prep)
            ops.append(("CCX", a, b, target))
            ops.extend(reversed(prep))
        ops.extend(transform)


def parallel_block(products, outputs, clean):
    """Give each product private controls so CNOTs cannot serialize a layer."""
    core, leaves, affine = split_products(products, outputs)
    products = core if clean else [(a, b, i) for i, (a, b) in enumerate(products, 9)]
    garb = 0 if clean else len(products)
    workspace = 16 + len(products)
    wires = {i: i for i in range(8)}
    levels = defaultdict(int)
    for slot, (a, b, i) in enumerate(products, 16):
        wires[i - 1] = slot
        levels[i] = 1 + max(levels[j] for j in indices(a | b))
    layers = defaultdict(list)
    for a, b, i in products:
        layers[levels[i]].append((a, b, i))
    ops, preps = [], []
    for level in sorted(layers):
        prep, gates = [], []
        for a, b, i in layers[level]:
            accumulate(prep, wires, a, workspace)
            accumulate(prep, wires, b, workspace + 1)
            gates.append(("CCX", workspace, workspace + 1, wires[i - 1]))
            workspace += 2
        ops.extend(prep + gates)
        preps.extend(prep)
    if clean:
        undo = ops[::-1]
        for j, mask in enumerate(affine, 8):
            accumulate(ops, wires, mask, j)
        prep, controls = [], []
        for a, b, _ in leaves:
            accumulate(prep, wires, a, workspace)
            accumulate(prep, wires, b, workspace + 1)
            controls.append((workspace, workspace + 1, ()))
            workspace += 2
        ops.extend(prep)
        inject(ops, controls.__getitem__, leaves, output_layers(leaves))
        ops.extend(prep[::-1] + undo)
    else:
        for j, mask in enumerate(outputs, 8):
            accumulate(ops, wires, mask, j)
        ops.extend(reversed(preps))
    return dict(kind="S", ancillas=workspace - 16, garbage=garb, ops=ops)


def compact_block(products, outputs, cleanup=None):
    """Keep a basis of live parities, accumulating each core AND in place."""
    core, leaves, affine = split_products(products, outputs)
    keep_input = [] if cleanup is None else [2 << i for i in range(8)]
    live = basis([v & ~1 for v in affine] +
                 [v & ~1 for a, b, _ in leaves for v in (a, b)] + keep_input)
    steps = []
    for a, b, i in reversed(core):
        bit = 1 << i
        lift = next(v for v in live if v & bit)
        keep = basis([a & ~1, b & ~1] +
                     [v ^ lift if v & bit else v for v in live if v != lift])
        target = lift ^ bit
        steps.append((a, b, bit, keep, target))
        live = basis([*keep, target])

    def layout(keep, target, current):
        # Hold the independent controls first and reserve the final wire for the target.
        rows = list(keep)
        span = basis([*rows, target])
        for v in current:
            v &= ~1
            new_span = basis([*span, v])
            if len(new_span) > len(span):
                rows.append(v)
                span = new_span
        return rows + [0] * (len(current) - len(rows) - 1) + [target]

    # Choose the width from the exact number of products that increase rank.
    ancillas = sum(len(basis([*keep, target])) == len(keep)
                   for _, _, _, keep, target in steps)
    wires = [*range(8), *range(16, 16 + ancillas)]
    current = [2 << i for i in range(8)] + [0] * ancillas
    ops = []
    checkpoints = []

    def coordinates(forms):
        """Express affine forms on the physical wires, retaining null relations."""
        pivots, nulls = {}, {}
        for j, value in enumerate(forms):
            row, expression = value & ~1, 2 << j
            while row:
                bit = row.bit_length() - 1
                if bit not in pivots:
                    pivots[bit] = row, expression
                    break
                pivot, mask = pivots[bit]
                row ^= pivot
                expression ^= mask
            else:
                nulls[j] = expression
        constants = sum((value & 1) << (j + 1) for j, value in enumerate(forms))

        def encode(value, expression=0):
            row = value & ~1
            while row:
                pivot, mask = pivots[row.bit_length() - 1]
                row ^= pivot
                expression ^= mask
            return expression | ((value ^ (expression & constants).bit_count()) & 1)

        return encode, nulls

    def change(rows):
        nonlocal current
        encode, old_nulls = coordinates(current)
        _, new_nulls = coordinates(rows)
        extensions = dict(zip(new_nulls, old_nulls.values(), strict=True))
        ops.extend(linear(wires, [encode(v, extensions.get(j, 0)) for j, v in enumerate(rows)]))
        current = rows

    for a, b, bit, keep, target in reversed(steps):
        checkpoints.append((len(ops), current[:]))
        assert len(basis([a & ~1, b & ~1])) == 2
        # basis() reduces rows. Restore the original controls as the first two.
        rows = layout(keep, target, current)
        rows[:2] = [a, b]
        change(rows)
        ops.append(("CCX", wires[0], wires[1], wires[-1]))
        current[-1] ^= bit
    core_ops = ops[:]

    encode, _ = coordinates(current)
    for j, mask in enumerate(affine, 8):
        accumulate(ops, wires, encode(mask), j)

    def control(i):
        a, b, _ = leaves[i]
        a, b = encode(a), encode(b)
        first = next(indices((a & ~b & ~1) or (a & ~1)))
        use_first = bool(b >> first & 1)
        if use_first:
            b ^= a
        second = next(indices(b & ~1))
        prep = []
        accumulate(prep, wires, a ^ (1 << first), wires[first - 1])
        accumulate(prep, wires, b ^ (1 << second), wires[second - 1])
        if use_first:
            prep.append(("CX", wires[first - 1], wires[second - 1]))
        return wires[first - 1], wires[second - 1], prep

    # Use two existing wires for each product and restore them immediately after it.
    inject(ops, control, leaves, output_layers(leaves))
    if cleanup is None:
        ops.extend(reversed(core_ops))
        garbage = 0
    else:
        if cleanup:
            start, current = checkpoints[-cleanup]
            ops.extend(reversed(core_ops[start:]))
        rows = basis(keep_input + [v & ~1 for v in current])
        garbage = len(rows) - 8
        change(rows + [0] * (ancillas - garbage))
    return dict(kind="S", ancillas=ancillas, garbage=garbage, ops=ops)


def inverse_box(block):
    # S = T o inverse_GF, so Si = T^-1 o S o T^-1 for the AES affine T.
    rows = [sum(2 << ((i - j) % 8) for j in range(5)) for i in range(8)]
    x_linear = linear(list(range(8)), rows)
    y_linear = linear(list(range(8, 16)), rows)
    x_const = [("X", i) for i in indices(0x63)]
    y_const = [("X", 8 + i) for i in indices(0x63)]
    return {**block, "kind": "Si", "ops": (x_const + x_linear[::-1] + y_linear +
            block["ops"] + y_const + y_linear[::-1] + x_linear + x_const)}


def bytes_at(start, count=16):
    return [list(range(start + 8 * i, start + 8 * (i + 1))) for i in range(count)]


def wires_of(register):
    return [wire for byte in register for wire in byte]


def field_mul(a, b):
    value = 0
    for _ in range(8):
        if b & 1:
            value ^= a
        a = (a << 1) ^ (0x11b if a & 128 else 0)
        b >>= 1
    return value


def mix_columns(column):
    rows = [sum(((field_mul((2, 3, 1, 1)[(c - r) % 4], 1 << j) >> b) & 1)
                << (1 + 8 * c + j) for c in range(4) for j in range(8))
            for r in range(4) for b in range(8)]
    return linear(wires_of(column), rows)


def shifted(c, r):
    return 4 * ((c + r) % 4) + r


def key_prefix(key):
    return [op for i in range(1, 4) for op in xor_wires(
        wires_of(key[4 * (i - 1):4 * i]), wires_of(key[4 * i:4 * (i + 1)]))]


def constant(key, value):
    return [("X", key[0][i]) for i in indices(value)]


def reverse(ops):
    return [({"CALL": "UNCALL", "UNCALL": "CALL"}.get(op[0], op[0]), *op[1:])
            for op in reversed(ops)]


class Oracle:
    def __init__(self, blocks):
        self.blocks = blocks
        self.ops = []
        self.key, self.plain, self.out = (bytes_at(start) for start in (0, 128, 256))

    def call(self, block, src, dst, scratch):
        assert len(scratch) == self.blocks[block]["ancillas"]
        self.ops.append(("CALL", block, src + dst + scratch))

    def add_key(self, state, first=0):
        key = self.key[first:first + len(state)]
        self.ops.extend(xor_wires(wires_of(key), wires_of(state)))

    def key_boxes(self, place, target):
        for r in range(4):
            place(r, self.key[12 + (r + 1) % 4], target[r])

    def expand_key(self, place, rcon):
        self.key_boxes(place, self.key)
        self.ops.extend(constant(self.key, rcon))
        self.ops.extend(key_prefix(self.key))

    def state_boxes(self, place, src, dst):
        for c in range(4):
            for r in range(4):
                j = 4 * c + r
                place(j, src[shifted(c, r)], dst[j])

    def full_round(self, place, src, dst):
        self.state_boxes(place, src, dst)
        self.finish_round(dst)

    def finish_round(self, dst):
        for c in range(4):
            self.ops.extend(mix_columns(dst[4 * c:4 * (c + 1)]))
        self.add_key(dst)

    def final_key(self, place):
        prefix = key_prefix(self.out)
        self.ops.extend(reversed(prefix))
        self.add_key(self.out)
        self.ops.extend(constant(self.out, 0x36))
        self.key_boxes(place, self.out)
        self.ops.extend(prefix)

    def circuit(self, ancillas):
        return dict(format="aes-xor-v1", ancillas=ancillas, blocks=self.blocks, ops=self.ops)


RCON = (1, 2, 4, 8, 16, 32, 64, 128, 0x1b)


def wide(garbage, clean):
    aes = Oracle([garbage, clean])
    count = garbage["garbage"]
    states = [aes.plain] + [bytes_at(384 + 128 * rnd) for rnd in range(9)]
    garb_start = 384 + 9 * 128
    scratch_start = garb_start + 9 * 20 * count
    scratch_stride = max(garbage["ancillas"] - count, clean["ancillas"])
    key10_copy = bytes_at(scratch_start + 20 * scratch_stride, 4)

    def place(rnd, lane, src, dst):
        first = garb_start + (20 * rnd + lane) * count
        scratch = scratch_start + lane * scratch_stride
        aes.call(0, src, dst, list(range(first, first + count)) +
                 list(range(scratch, scratch + garbage["ancillas"] - count)))

    def last(lane, src, dst):
        first = scratch_start + lane * scratch_stride
        aes.call(1, src, dst, list(range(first, first + clean["ancillas"])))

    aes.add_key(aes.plain)
    for rnd, rcon in enumerate(RCON):
        aes.expand_key(lambda j, a, b: place(rnd, j, a, b), rcon)
        if rnd < 8:
            aes.full_round(lambda j, a, b: place(rnd, 4 + j, a, b),
                           states[rnd], states[rnd + 1])
    key_ready = len(aes.ops)

    # Isolate the W39 controls so the final key and round 9 state can run in parallel.
    copy = xor_wires(wires_of(aes.key[12:]), wires_of(key10_copy))
    aes.ops.extend(copy)
    prefix = key_prefix(aes.out)
    aes.ops.extend(reversed(prefix))
    for r in range(4):
        last(r, key10_copy[(r + 1) % 4], aes.out[r])
    aes.ops.extend(constant(aes.out, 0x36))
    aes.ops.extend(prefix)

    round_nine = len(aes.ops)
    aes.full_round(lambda j, a, b: place(8, 4 + j, a, b), states[8], states[9])
    state_ready = len(aes.ops)
    aes.state_boxes(lambda j, a, b: last(4 + j, a, b), states[-1], aes.out)
    aes.ops.extend(reverse(aes.ops[round_nine:state_ready]))
    for dst in range(4):
        for src in range(dst + 1):
            aes.ops.extend(xor_wires(wires_of(aes.key[4 * src:4 * (src + 1)]),
                                     wires_of(aes.out[4 * dst:4 * (dst + 1)])))
    aes.ops.extend(reversed(copy))
    aes.ops.extend(reverse(aes.ops[:key_ready]))
    return aes.circuit(key10_copy[-1][-1] + 1 - 384)


def narrow(clean, fast, stream):
    aes = Oracle([clean, inverse_box(clean), fast, inverse_box(fast), stream])
    state_a, state_b, state_c = [bytes_at(384 + 128 * i) for i in range(3)]
    retained = bytes_at(768, 10)
    column = bytes_at(848, 4)
    spare = list(range(880, 896))
    normal_work = wires_of(column) + spare

    def call(inverse, src, dst, scratch, lane=0, parallel=False):
        width = (fast if parallel else clean)["ancillas"]
        start = (lane % (len(scratch) // width)) * width
        aes.call(2 * parallel + int(inverse), src, dst, scratch[start:start + width])

    def place(scratch, parallel=False):
        return lambda j, a, b: call(False, a, b, scratch, j, parallel)

    aes.add_key(aes.plain)
    src, dst = aes.plain, state_a
    early = list(range(512, 896))
    for rnd in range(4):
        aes.expand_key(place(early, True), RCON[rnd])
        aes.state_boxes(place(early, True), src, dst)
        for c in range(4):
            for r in range(4):
                j = 4 * c + r
                call(True, dst[j], src[shifted(c, r)], early, j, True)
        aes.finish_round(dst)
        src, dst = dst, src

    # Retain ten input bytes of round 5 and free P for round 8.
    aes.expand_key(place(early, True), RCON[4])
    aes.state_boxes(place(early, True), aes.plain, state_a)
    for c in range(4):
        for r in range(4):
            j = shifted(c, r)
            if j >= len(retained):
                call(True, state_a[4 * c + r], aes.plain[j], early, j, True)
    for old, saved in zip(aes.plain, retained):
        aes.ops.extend(xor_wires(old, saved) + xor_wires(saved, old))
    aes.finish_round(state_a)

    for rnd, (src, dst, work) in enumerate([
            (state_a, state_b, wires_of(state_c) + normal_work),
            (state_b, state_c, normal_work),
            (state_c, aes.plain, normal_work)], 5):
        aes.expand_key(place(work), RCON[rnd])
        aes.full_round(place(work), src, dst)

    aes.expand_key(place(normal_work), RCON[8])
    middle = len(aes.ops)
    aes.final_key(place(normal_work))
    for c in range(4):
        col_start = len(aes.ops)
        for r, scratch in enumerate((spare, column[3] + spare[9:], spare[7:])):
            call(False, aes.plain[shifted(c, r)], column[r], scratch)
        # Leave seven garbage bits from the fourth round-9 box until this column
        # is erased. Nine spare wires then remain for the four clean round-10 boxes.
        aes.call(4, aes.plain[shifted(c, 3)], column[3], spare[:stream["ancillas"]])
        aes.ops.extend(mix_columns(column))
        aes.add_key(column, 4 * c)
        col_ready = len(aes.ops)
        for r in range(4):
            call(False, column[r], aes.out[4 * ((c - r) % 4) + r], spare[stream["garbage"]:])
        aes.ops.extend(reverse(aes.ops[col_start:col_ready]))
    aes.ops.extend(reverse(aes.ops[:middle]))
    return aes.circuit(512)


# Affine masks for the products and the eight outputs, LSB-first.
# Bit 0 is one, bits 1..8 are input bits, and bits 9 onward are AND outputs.
# Source directory: https://github.com/usnistgov/Circuits/tree/master/data/slp/aes/aes-sbox
# aes-sbox-a28-ad4-g153-gd15-xx125-29.circ.txt (derived from Milad Nasr's circuit).
AND28 = [
    (0x24, 0x8b), (0x18a, 0x121), (0xad, 0x39),
    (0x34, 0x147), (0x1d3, 0x99), (0x103, 0x1c9),
    (0x1ac, 0x143), (0x152, 0x109), (0x29, 0xd8),
    (0x7204, 0x1868a), (0x2c48b, 0xe801), (0xc0000, 0x1868a),
    (0xc0000, 0x34201), (0x89a04, 0x9868b), (0x9a05, 0x74200),
    (0x100065, 0x22c502), (0x1000cb, 0x22c4ae), (0xa00143, 0x48008a),
    (0xb00091, 0xcac405), (0x580076, 0x82c474), (0xb00005, 0xcac5d7),
    (0x5801b4, 0x82c570), (0xa0019f, 0x480058), (0xa000bd, 0x480066),
    (0xa0017d, 0x480196), (0xb00009, 0xcac431), (0x580142, 0x82c542),
    (0x58010e, 0x82c5c2),
]
OUT28 = [
    0x101f323e05, 0x10ec030401, 0xa113fe8e, 0x7dc000000,
    0xbe4663e04, 0x404323e05, 0xd9144fa8f, 0x87000000,
]

# aes-sbox-a29-ad5-g184-gd16-xx155-26.circ.txt (derived from umizame's circuit).
AND29 = [
    (0x80, 0x110), (0x130, 0x97), (0x12a, 0x71),
    (0x8c, 0x6a), (0x4c, 0x85), (0xcc, 0x115),
    (0x154, 0xa6), (0x1b0, 0x107), (0x1e2, 0x116),
    (0x1a390, 0x2e63), (0x31906, 0x6c314), (0x36084, 0x694f4),
    (0x2c314, 0x140000), (0x294f4, 0xc0000), (0x12c255, 0x21a36c),
    (0x21a38a, 0x12c2c3), (0x21a2d0, 0x12c2a9), (0x12c3e9, 0x21a22c),
    (0xa94f1, 0x418cae), (0x418dba, 0xa9561), (0x418df6, 0xa95ad),
    (0xa95a9, 0x418caa), (0x12c30f, 0x21a25c), (0x418c2e, 0xa94bd),
    (0x185704, 0x602f26), (0x602e30, 0x1857a2), (0x1857f0, 0x602e20),
    (0x185640, 0x602e86), (0x1856a4, 0x602fc2),
]
OUT29 = [
    0x1231807ebf, 0x29be839c2d, 0xcd4007e6c, 0x33007ea6,
    0x3d25007fd8, 0x2f3e0000c7, 0x22628001bd, 0x370e03e31c,
]

# aes-sbox-a32-ad7-g103-gd32-xx71-10.circ.txt.
# compact_block(AND32, OUT32) gives the independently tested 5-ancilla
# alternative at 46 CCX. The board candidates use the lower-count circuits.
AND32 = [
    (0x2, 0x98), (0x9c, 0x1fa), (0xc0, 0xb4),
    (0x60, 0x1aa), (0x19a, 0x136), (0x40, 0x1b4),
    (0xd4, 0x16a), (0x168, 0x4e), (0x100, 0x134),
    (0x16380, 0xab08), (0x21a16, 0x53fb8), (0x45c39, 0xc0001),
    (0x8ab08, 0x1b4), (0x8ab08, 0x40), (0x121a17, 0xcf730),
    (0x121a17, 0x16a), (0x121a17, 0xd4), (0x8ab08, 0x816380),
    (0x816380, 0xb4), (0x816380, 0xc0), (0x89c888, 0x100),
    (0x89c888, 0x134), (0x937997, 0x1aa), (0x937997, 0x60),
    (0x4045c38, 0x2), (0x4045c38, 0x98), (0x48d94b0, 0x136),
    (0x48d94b0, 0x19a), (0x416462f, 0x168), (0x416462f, 0x4e),
    (0x41eed27, 0x1fa), (0x41eed27, 0x9c),
]
OUT32 = [
    0x8b19200001, 0x8108200001, 0x9702200000, 0x1b27b200000,
    0x9a3b200000, 0x4a1b200001, 0x190ba400001, 0x1baba200000,
]


def main():
    target = Path(__file__).resolve().parent / "candidates"
    target.mkdir(exist_ok=True)
    fast = parallel_block(AND28, OUT28, True)
    circuits = {
        "wide": wide(parallel_block(AND28, OUT28, False), fast),
        "narrow": narrow(compact_block(AND29, OUT29), fast, compact_block(AND29, OUT29, 4)),
    }
    for board, circuit in circuits.items():
        path = target / f"aes128-exact-{board}-v1.json"
        path.write_text(json.dumps(circuit, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
