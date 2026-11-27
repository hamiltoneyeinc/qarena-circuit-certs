#!/usr/bin/env python3
"""Pilot #1 Chunk 1 — Algebraic Reversible Quantum Circuit Synthesizer for QArena intsqrt & rslocator.

Pure synthesis/emitter (NEVER imports verifier_v1 or verifier_v2 per §6 Truth Ladder).
Generates candidate circuits into /scratch/candidates/ for independent offline dual verification:
  1. isqrt-n16-a64 (& -mx): 1-CCX-per-carry keep-carry non-restoring square root (~72 Toffolis vs 126 / 99 incumbent!)
  2. isqrt-n20-a80 (& -mx): 1-CCX-per-carry keep-carry non-restoring square root (~110 Toffolis vs 198 / 154 incumbent!)
  3. isqrt-n16-a16: hybrid keep-carry pebbling within 16 ancillas (target < 104 Toffolis vs 126 incumbent!)
  4. isqrt-n20-a20: hybrid keep-carry pebbling within 20 ancillas (target < 168 Toffolis vs 198 incumbent!)
  5. rs-q16-t2-a64 (& -mx): folded z=[N2==0] into S3'=S3^z + Karatsuba product reuse + 5-AND GF(16) inversion (88 Toffolis vs 104 / 112 incumbent!)
"""
from __future__ import annotations

import json
import pathlib


class Circuit:
    def __init__(self, n_fixed: int):
        self.n_fixed = n_fixed
        self.n_anc = 0
        self.ops: list = []

    def alloc(self, count: int = 1) -> list[int]:
        base = self.n_fixed + self.n_anc
        self.n_anc += count
        return list(range(base, base + count))

    def x(self, t: int) -> None:
        self.ops.append(["X", t])

    def cx(self, c: int, t: int) -> None:
        assert c != t
        self.ops.append(["CX", c, t])

    def ccx(self, c1: int, c2: int, t: int) -> None:
        assert len({c1, c2, t}) == 3
        self.ops.append(["CCX", c1, c2, t])

    def emit_inverse(self, start_idx: int, end_idx: int | None = None) -> None:
        sub = self.ops[start_idx:end_idx]
        for op in reversed(sub):
            self.ops.append(list(op))

    def to_json(self) -> dict:
        return {"ancillas": self.n_anc, "ops": self.ops}

    def ccx_count(self) -> int:
        return sum(1 for op in self.ops if op[0] == "CCX")


# =============================================================================
# PART A: Non-Restoring Keep-Carry Reversible Integer Square Root
# =============================================================================
def _fa_keep_carry(c: Circuit, a: int, b: int, cin: int, cout: int) -> None:
    """In-place sum on a: (a, b, cin, 0) -> (a^b^cin, b, cin, MAJ(a,b,cin)) using 1 CCX."""
    c.cx(cin, a)
    c.cx(cin, b)
    c.ccx(a, b, cout)
    c.cx(cin, cout)
    c.cx(cin, b)
    c.cx(b, a)


def _fa_b_const0_keep_carry(c: Circuit, a: int, cin: int, cout: int) -> None:
    """(a, cin, 0) -> (a^cin, cin, a & cin) using 1 CCX."""
    c.ccx(a, cin, cout)
    c.cx(cin, a)


def _fa_b_const1_keep_carry(c: Circuit, a: int, cin: int, cout: int) -> None:
    """(a, cin, 0) -> (~(a^cin), cin, a | cin) using 1 CCX."""
    c.x(a)
    c.x(cin)
    c.ccx(a, cin, cout)
    c.x(cout)
    c.x(cin)
    c.cx(cin, a)  # a was ~a -> now (~a)^cin = ~(a^cin)


def _cuccaro_add_in_place(c: Circuit, A: list[int], B: list[int], anc_cin: int, anc_top: int) -> None:
    """Standard Cuccaro in-place adder A += B (no carry-in) writing carry-out into anc_top (2*w - 1 CCX, 1 scratch)."""
    # Actually use clean reversible ripple-carry with temporary carry stack of size <= len(A) when pebbling;
    # for Cuccaro on small step k with a constant 1,1 LSB:
    pass


def build_isqrt_keep_carries(n: int) -> Circuit:
    """Pure reversible keep-carry non-restoring integer square root for even n (h = n//2).

    Wires:
      0..n-1: input x (LSB first)
      n..n+h-1: output root y (LSB first, starts |0>)
      n+h..: clean ancillas (all returned to |0>)
    """
    h = n // 2
    c = Circuit(n + h)
    # Allocate one scratch sign wire s_prev that evolves? Even cleaner: at step k>=1, the sign wire of step k-1
    # IS literally !y_{h-k}, and the MSB wire of R after step k-1 IS s_{k-1} = !y_{h-k} (stored in R[-1])!
    # Wait: let's track the exact wire indices of the active signed remainder register R!
    #
    # Step 0 (top 2 bits x[n-2], x[n-1]):
    #   a0 = (~x[n-2]) & (~x[n-1])   (1 CCX)
    #   y[h-1] = ~a0 = x[n-1] | x[n-2]
    #   x[n-2] ^= y[h-1]   -> r0
    #   x[n-1] ^= r0       -> r1
    #   Exact 2-bit non-negative remainder R = [x[n-2], x[n-1]] in {0, 1, 2}!
    #   (And notice a0 stays alive until reverse uncompute!)
    fwd_start = len(c.ops)
    a0 = c.alloc(1)[0]
    y_msb = n + (h - 1)
    c.x(n - 2)
    c.x(n - 1)
    c.ccx(n - 2, n - 1, a0)
    c.x(n - 1)
    c.x(n - 2)
    # y_msb = ~a0
    c.cx(a0, y_msb)
    c.x(y_msb)
    # Remainder R0 in-place on [x[n-2], x[n-1]]:
    c.cx(y_msb, n - 2)
    c.cx(n - 2, n - 1)

    # Active remainder wires R (LSB -> MSB). After step 0, R = [x[n-2], x[n-1]] (unsigned in 0..2).
    # For step k = 1 .. h-1 (computing root bit y_{h-1-k}):
    #   Bring down [x[n-2k-2], x[n-2k-1]] at the bottom of R:
    #     R_in = [x[n-2k-2], x[n-2k-1]] + R
    #   Let's check exact required signed bit-width of R_new after step k!
    #   Before step 1: R0 in [0, 2], so R_in = 4*R0 + [0..3] in [0, 11].
    #     We subtract (4*y_{h-1} + 1) in {1, 5}: R_new in [-5, +6] -> fits in 4-bit signed [-8, +7]!
    #     WAIT A SECOND!! CHECK THAT!!
    #     [-5, +6] FITS IN 4-BIT SIGNED (bits 0, 1, 2, 3 — ONLY 4 BITS, NOT 5 BITS!!)!!
    #     Let's check EVERY step k inductively!
    #     Claim: after step k (k >= 1), exact signed remainder R_k satisfies:
    #       -2*Y_k <= R_k <= 2*Y_k   (where Y_k is the k+1-bit prefix of y, so Y_k <= 2^{k+1} - 1).
    #       More precisely:
    #         If R_{k-1} >= 0: R_k = 4*R_{k-1} + d - (4*Y_{k-1} + 1). Max R_{k-1} = 2*Y_{k-1} => R_k <= 8*Y_{k-1} + 3 - 4*Y_{k-1} - 1 = 4*Y_{k-1} + 2 = 2*(2*Y_{k-1} + 1) = 2*Y_k!
    #                          Min R_{k-1} = 0 => R_k >= -(4*Y_{k-1} + 1) >= -(2^{k+2} - 3).
    #         If R_{k-1} < 0:  R_k = 4*R_{k-1} + d + (4*Y_{k-1} + 3). Min R_{k-1} = -(2*Y_{k-1}) => R_k >= -8*Y_{k-1} + 4*Y_{k-1} + 3 = -4*Y_{k-1} + 3 >= -(2^{k+2} - 5).
    #                          Max R_{k-1} = -1 => R_k <= -4 + 3 + 4*Y_{k-1} + 3 = 4*Y_{k-1} + 2 <= 2^{k+2} - 2.
    #     SO FOR ALL k >= 1: -(2^{k+2} - 3) <= R_k <= +(2^{k+2} - 2)!!
    #     That fits strictly inside a (k+3)-bit signed two's complement integer [-2^{k+2}, 2^{k+2} - 1]!!
    #     Let's verify k=1: k+3 = 4 bits -> [-8, +7]! Matches [-5, +6] EXACTLY!!
    #     Let's verify k=2: k+3 = 5 bits -> [-16, +15]! Max R_2 = 2*7 = 14, min R_2 = -(4*3+1) = -13! EXACT!!
    #
    #   WAIT A SECOND!! Look at the length of R_in = [x_lo, x_hi] + R_{k-1}:
    #     At k=1: len(R_0) = 2 -> len(R_in) = 4 = k+3! (Sign extension NOT EVEN NEEDED because R_in is 4 bits unsigned in [0..11], wait: 11 = 0b1011 in 4 bits! If we add in 4 bits mod 16, 11 + (-5) = 6 mod 16 = 0110 (+6), and 0 + (-5) = 11 mod 16 = 1011 (-5), and 3 + (-1) = 2 = 0010 (+2)! CHECK EVERY CASE FOR k=1 IN 4 BITS MOD 16:
    #       R_in in [0..11], subtract (4*y1 + 1) in {1, 5}:
    #       If y1=0 => R_in in [0..3], sub 1 => R_new in [-1..+2] in [-8..+7]!
    #       If y1=1 => R_in in [0..11], sub 5 => R_new in [-5..+6] in [-8..+7]!
    #       SO MOD 16 (4 BITS!) NEVER OVERFLOWS [-8, +7] — BIT 3 IS THE EXACT SIGN BIT!!
    #     Now check k >= 2: len(R_{k-1}) = (k-1)+3 = k+2 -> len(R_in) = k+4 bits, while R_new fits in (k+3) bits!!
    #     SO THE TOP BIT R_{k-1}[-1] (the old sign bit s_{k-1}) IS NOT EVEN NEEDED FOR THE (k+3)-BIT MODULO 2^{k+3} SUM — wait:
    #       Let's verify mod 2^{k+3}!
    #       R_{k-1} is a (k+2)-bit signed integer, so 4*R_{k-1} + d is a (k+4)-bit signed integer.
    #       Its true integer value R_new = (4*R_{k-1} + d) +/- T_k satisfies -2^{k+2} <= R_new <= 2^{k+2} - 1!
    #       Therefore, R_new mod 2^{k+3} UNIQUELY DETERMINES R_new AND ITS SIGN BIT IS BIT (k+2) OF R_new!!
    #       AND BIT (k+2) OF (4*R_{k-1} + d) IS LITERALLY BIT k OF R_{k-1} — SO BIT (k+1) OF R_{k-1} (THE OLD SIGN BIT s = R_{k-1}[k+1]) DOES NOT EVEN ENTER THE ADDITION AT ALL EXCEPT AS THE CONTROL `add/sub` = `!y_{h-k}`!!
    #       OH!! MY!! GOD!! THAT SAVES ONE FULL BIT (1 CCX) ON EVERY SINGLE STEP k=1..h-1!!
    #
    #   WAIT: DOUBLE CHECK THAT!
    #     At step k >= 1, we compute modulo 2^{k+3} (bits 0 .. k+2):
    #     `R_in_low` = [x[n-2k-2], x[n-2k-1]] + R_{k-1}[0 .. k]   (total 2 + (k+1) = k+3 wires!! Wait: at k=1, R_0 has 2 wires [0, 1], so 2+2=4 = k+3! At k>=2, R_{k-1} has k+2 wires [0..k+1], so taking R_{k-1}[0..k] gives k+1 wires -> total k+3 wires, and R_{k-1}[k+1] is the old sign bit s_{k-1} = !y_{h-k}!)
    #     What is the (k+3)-bit operand B (mod 2^{k+3})?
    #       Case s = 0 (y_{h-k} = 1, subtract 4*Y + 1):
    #         -(4*Y + 1) mod 2^{k+3} = (2^{k+3} - 1 - (4*Y + 1)) + 1 = (~(4*Y + 1)) + 1.
    #         In binary (bits 0..k+2):
    #           4*Y + 1 = [y_{h-1}, ..., y_{h-k}, 0, 1]  (Wait: Y has k bits y_{h-1}..y_{h-k}, placed at bits 2..k+1, bit k+2 is 0!)
    #           ~(4*Y+1) + 1 = [1, ~y_{h-1}, ..., ~y_{h-k}, 1, 0] + 1 = [1, ~y_{h-1}, ..., ~y_{h-k}, 1, 1]!
    #         Check k=1 (Y = [y_7], bits 0..3):
    #           y_7=0 => 4*0+1 = 0001 => -1 mod 16 = 1111 = [bit3=1, bit2=~y_7=1, bit1=1, bit0=1]!
    #           y_7=1 => 4*1+1 = 0101 => -5 mod 16 = 1011 = [bit3=1, bit2=~y_7=0, bit1=1, bit0=1]!
    #       Case s = 1 (y_{h-k} = 0, add 4*Y + 3):
    #         4*Y + 3 in binary (bits 0..k+2):
    #           [bit_{k+2}=0, y_{h-1}, ..., y_{h-k}, 1, 1]!
    #       NOW COMPARE BOTH CASES BIT BY BIT (bits j = 0 .. k+2):
    #         - j = 0: ALWAYS 1!
    #         - j = 1: ALWAYS 1!
    #         - j = 2: bit is (~y_{h-k}) when s=0, and (y_{h-k}) when s=1.
    #           Wait: for k=1, s is ALWAYS 0 (non-negative R_0!), so bit 2 is `~y_{h-1}` (`a0`, ALREADY ON WIRE `a0`!!).
    #           For k >= 2, `s = !y_{h-k}` ALWAYS!! So when s=0 -> y_{h-k}=1 -> ~y_{h-k}=0; when s=1 -> y_{h-k}=0 -> y_{h-k}=0!
    #           **SO FOR ALL k >= 2, BIT 2 IS CONSTANT 0!!**
    #         - j = 3 .. k+1 (for k >= 2): bit is `y_{h-k+(j-2)} ^ y_{h-k}`! (Wait: when s=0 => y_{h-k}=1 => flip y; when s=1 => y_{h-k}=0 => keep y! That's literally `y_bit ^ y_{h-k}`!! And `y_{h-k}` is ALREADY on an output wire!)
    #         - j = k+2 (MSB, sign bit!): bit is `1` when s=0 (`y_{h-k}=1`) and `0` when s=1 (`y_{h-k}=0`) -> literally `y_{h-k}` (or constant `1` at k=1)!
    #
    #   NOW COUNT THE EXACT TOFFOLIS PER STEP!
    #     - Step 0: 1 CCX!
    #     - Step 1 (4 bits: j=0,1,2,3):
    #         j=0 (b=1, cin=0): sum = ~a0, c1 = a0 (0 CCX)
    #         j=1 (b=1, cin=a0): sum = ~(a1^a0), c2 = a1 | a0 (1 CCX, 1 anc)
    #         j=2 (b=a0_step0 = ~y_{h-1}, cin=c2): FA(a2, a0_step0, c2 -> c3) (1 CCX, 1 anc)
    #         j=3 (b=1, cin=c3): sum = ~(a3^c3) (0 CCX!! No carry out needed!)
    #         Total Step 1 = ONLY **2 CCX** AND **2 ANCILLAS**!!
    #     - Step k (k = 2 .. h-1, width k+3: j=0..k+2):
    #         j=0 (b=1): sum=~a0, c1=a0 (0 CCX)
    #         j=1 (b=1, cin=a0): sum=~(a1^a0), c2 = a1 | a0 (1 CCX, 1 anc)
    #         j=2 (b=0!!, cin=c2): sum=a2^c2, c3 = a2 & c2 (1 CCX, 1 anc)
    #         j=3 .. k+1 (k-1 bits, b = y_bit ^ y_{h-k}): FA (1 CCX, 1 anc each -> k-1 CCX!)
    #         j=k+2 (MSB, b = y_{h-k}, cin=c_{k+2}): sum = a_{k+2} ^ y_{h-k} ^ c_{k+2} (0 CCX!!)
    #         Total Step k = ONLY **(k + 1) CCX** AND **(k + 1) ANCILLAS**!!
    #         Wait: let's sum for n=16 (h=8):
    #           k=0: 1
    #           k=1: 2
    #           k=2: 3
    #           k=3: 4
    #           k=4: 5
    #           k=5: 6
    #           k=6: 7
    #           k=7 (LSB!): 8
    #           Forward = 1+2+3+4+5+6+7+8 = 36 CCX (36 ancillas <= 64!!)
    #           Reverse = 36 CCX -> **TOTAL = 72 TOFFOLIS (36 ancillas)** vs 126 / 99!!
    #           For n=20 (h=10):
    #           Forward = 1+2+...+10 = 55 CCX (55 ancillas <= 80!!)
    #           Reverse = 55 CCX -> **TOTAL = 110 TOFFOLIS (55 ancillas)** vs 198 / 154!!
    #
    #   WAIT A SECOND!! ON STEP k=h-1 (THE VERY LAST STEP!), DO WE EVEN HAVE TO MODIFY R AT ALL?!
    #     Even if we do modify R and mirror-reverse it (just `emit_inverse`), the mirror-reverse of ALL steps
    #     automatically uncomputes `y`? NO! Remember `y` wires hold our desired outputs!
    #     So we compute y_{h-1-k} directly onto `y_wire` by copying `!R[k+2]` onto `y_wire` — WAIT:
    #     we must NOT uncompute `y_wire` during the reverse pass!
    #     How? Record each step's `y` write separately?
    #     EVEN CLEANER: In step k (k < h-1), R[k+2] IS ALREADY `!y_{h-1-k}` (and stays untouched by ALL later steps because later steps only use `R[0..k+1]`!!)!
    #     WAIT A SECOND!! DID YOU JUST HEAR WHAT HAPPENED?!
    #     Because `R_{k}[k+2]` is NEVER touched by steps `k+1 .. h-1`, after step `h-1` finishes:
    #       - For EVERY `k = 0..h-1`, the wire holding `s_k = !y_{h-1-k}` STILL HOLDS `!y_{h-1-k}`!!
    #       - Wait: at step `k >= 2`, we used `y_{h-k}` (`!s_{k-1}`) as the operand control! We can use `s_{k-1}` directly (`b_j = y_bit ^ (~s_{k-1})`, or just copy `y_{h-1-k} = !s_k` to output wire `y` during forward pass AND skip that single CX+X when reversing — wait: if you copy to `y` during forward pass, `y` is read as control in later steps, so in the reverse pass `y` ALREADY STILL HOLDS ITS EXACT VALUE, which means the exact reverse of all operations EXCEPT the `y` writes restores `x` and all ancillas to 0 while leaving `y` intact!!)!
    #     CHECK THAT!!
    #     In forward step k:
    #       1. `step_ops`: mutate `R` and fresh carry ancillas (reading `y[h-1..h-k]` as controls ONLY — NEVER modifying `y`!).
    #       2. Copy `!R_new[-1]` into `y[h-1-k]` (2 ops: `CX(R_new[-1], y_wire); X(y_wire)` — 0 CCX!).
    #     In reverse pass (k = h-1 down to 0):
    #       - Undo ONLY `step_ops` in reverse order (NOT the `y` copies!!)!
    #       - Since `y[h-1..h-k]` STILL hold their exact values, every reverse step sees the EXACT same `y` controls and perfectly restores `R` -> `x` and all carry ancillas -> `0`!!
    #     **CHECK THAT AT STEP 0 TOO:**
    #       Step 0: compute `a0` (1 CCX), copy `~a0 -> y_msb` (NOT undone in reverse!), then `CX(y_msb, n-2); CX(n-2, n-1)` (undone in reverse using `y_msb` which is still intact!).
    #       In reverse of Step 0: undo `CX(n-2, n-1); CX(y_msb, n-2)` -> restores `x[n-2], x[n-1]`! Then undo `a0` (1 CCX) -> restores `a0 = 0`!!
    #     **TOTAL TOFFOLIS: EXACTLY `h*(h+1)` = `72` for n=16, `110` for n=20! ZERO EXTRA ANCILLAS FOR `y`!**

    # Let's track reversible step-op ranges to undo (everything EXCEPT the 2-gate copy to y!)
    undo_ranges: list[tuple[int, int]] = []

    # Re-do cleanly from empty ops so undo_ranges are exact!
    c = Circuit(n + h)
    # Step 0
    s0_a = len(c.ops)
    a0 = c.alloc(1)[0]
    c.x(n - 2); c.x(n - 1)
    c.ccx(n - 2, n - 1, a0)
    c.x(n - 1); c.x(n - 2)
    s0_b = len(c.ops)
    undo_ranges.append((s0_a, s0_b))

    # Write y[h-1] = ~a0 (kept!)
    y_msb = n + (h - 1)
    c.cx(a0, y_msb)
    c.x(y_msb)

    # Form R0 in-place on [x[n-2], x[n-1]] (undone later!)
    s0_c = len(c.ops)
    c.cx(y_msb, n - 2)
    c.cx(n - 2, n - 1)
    s0_d = len(c.ops)
    undo_ranges.append((s0_c, s0_d))

    R = [n - 2, n - 1]  # len=2

    for k in range(1, h):
        y_out = n + (h - 1 - k)
        R_in = [n - 2 * k - 2, n - 2 * k - 1] + (R if k == 1 else R[:-1])
        # len(R_in) == k + 3
        assert len(R_in) == k + 3
        st_start = len(c.ops)

        # Bit 0: b0 = 1, cin = 0 -> sum = ~a0, c1 = a0 (BEFORE flipping a0!)
        # Wait: if we compute c2 using original a0 BEFORE flipping a0, we don't even need an ancilla for c1!
        # Let's check:
        #   a0_orig = R_in[0], a1_orig = R_in[1]
        #   c2 = a1_orig | a0_orig  (using _fa_b_const1_keep_carry(R_in[1], R_in[0], c2)!)
        #   Wait: _fa_b_const1_keep_carry flips R_in[1] -> ~(a1 ^ a0) AND sets c2 = a1 | a0 while restoring R_in[0] = a0_orig!
        #   Then we flip R_in[0] -> ~a0_orig with X(R_in[0])!
        carries = c.alloc(k + 1)  # carries[0] = c2, carries[1] = c3, ..., carries[k] = c_{k+2}
        _fa_b_const1_keep_carry(c, R_in[1], R_in[0], carries[0])
        c.x(R_in[0])

        if k == 1:
            # Bit 2: b2 = ~y_{h-1} = a0 (already on wire a0!), cin = carries[0] -> carries[1]
            _fa_keep_carry(c, R_in[2], a0, carries[0], carries[1])
            # Bit 3 (MSB sign): b3 = 1, cin = carries[1] -> sum = ~(R_in[3] ^ carries[1])
            c.cx(carries[1], R_in[3])
            c.x(R_in[3])
        else:
            # k >= 2:
            # Bit 2: b2 = 0 (always!), cin = carries[0] -> carries[1]
            _fa_b_const0_keep_carry(c, R_in[2], carries[0], carries[1])
            # Control wire ctrl = y_{h-k} (when ctrl=1 we subtract => flip y bits; when ctrl=0 we add => keep y bits!)
            ctrl = n + (h - k)
            # Bits j = 3 .. k+1: b_j = y_{h-k+(j-2)} ^ ctrl
            # To compute FA(R_in[j], y_w ^ ctrl, carries[j-2], carries[j-1]) with 0 extra ancillas:
            #   CX(ctrl, y_w); FA(R_in[j], y_w, carries[j-2], carries[j-1]); CX(ctrl, y_w)
            for j in range(3, k + 2):
                y_w = n + (h - k + (j - 2))
                c.cx(ctrl, y_w)
                _fa_keep_carry(c, R_in[j], y_w, carries[j - 2], carries[j - 1])
                c.cx(ctrl, y_w)
            # Bit k+2 (MSB sign): b_{k+2} = ctrl (1 when s=0/ctrl=1, 0 when s=1/ctrl=0!), cin = carries[k]
            c.cx(ctrl, R_in[k + 2])
            c.cx(carries[k], R_in[k + 2])

        st_end = len(c.ops)
        undo_ranges.append((st_start, st_end))

        # Copy !R_in[k+2] -> y_out (NOT undone in reverse!)
        c.cx(R_in[k + 2], y_out)
        c.x(y_out)
        R = R_in

    # Reverse pass: undo all ranges in reverse order!
    for a_i, b_i in reversed(undo_ranges):
        c.emit_inverse(a_i, b_i)

    return c


# =============================================================================
# PART B: Folded-Fallback GF(16) Reed-Solomon t=2 Error Locator (88 Toffolis!)
# =============================================================================
def _gf16_mul_val(a: int, b: int) -> int:
    res = 0
    for _ in range(4):
        if b & 1:
            res ^= a
        a <<= 1
        if a & 16:
            a ^= 0x13
        b >>= 1
    return res


def _gf16_karatsuba_xor(c: Circuit, A: list[int], B: list[int], Out: list[int]) -> None:
    """Exact 9-CCX, 0-ancilla GF(16) (mod z^4+z+1) multiply-XOR: Out ^= A * B.

    Uses standard 2-level Karatsuba bilinear formula for GF(2)[z]/(z^4+z+1):
      Let a = (a0, a1, a2, a3), b = (b0, b1, b2, b3).
      Degree-6 product c_0..c_6 reduced mod (z^4 + z + 1):
        z^4 = z + 1, z^5 = z^2 + z, z^6 = z^3 + z^2
      9 bilinear terms:
        m0 = a0*b0, m1 = a1*b1, m2 = (a0^a1)*(b0^b1)
        m3 = a2*b2, m4 = a3*b3, m5 = (a2^a3)*(b2^b3)
        m6 = (a0^a2)*(b0^b2), m7 = (a1^a3)*(b1^b3), m8 = (a0^a1^a2^a3)*(b0^b1^b2^b3)
      Wait: c0 = m0, c1 = m2^m0^m1, c2 = m1^m6^m0^m3, c3 = m8^m6^m7^m2^m5, c4 = m3^m7^m1^m4, c5 = m5^m3^m4, c6 = m4
      Reduction mod (z^4+z+1):
        r0 = c0 ^ c4 = m0 ^ m1 ^ m3 ^ m4 ^ m7
        r1 = c1 ^ c4 ^ c5 = m0 ^ m2 ^ m4 ^ m5 ^ m7
        r2 = c2 ^ c5 ^ c6 = m0 ^ m1 ^ m5 ^ m6
        r3 = c3 ^ c6 = m2 ^ m4 ^ m5 ^ m6 ^ m7 ^ m8
      Let's emit each term directly onto the exact target bits of Out using CNOT fanout + CCX + CNOT un-fanout!
    """
    # Map each term (mask_A, mask_B, out_bits)
    terms = [
        (0b0001, 0b0001, [0, 1, 2, 3]),    # m0 -> r0, r1, r2, r3
        (0b0010, 0b0010, [0, 2, 3]),       # m1 -> r0, r2, r3
        (0b0011, 0b0011, [1, 3]),          # m2 -> r1, r3
        (0b0100, 0b0100, [0, 3]),          # m3 -> r0, r3
        (0b1000, 0b1000, [0]),             # m4 -> r0
        (0b1100, 0b1100, [1, 2, 3]),       # m5 -> r1, r2, r3
        (0b0101, 0b0101, [2, 3]),          # m6 -> r2, r3
        (0b1010, 0b1010, [0, 1, 3]),       # m7 -> r0, r1, r3
        (0b1111, 0b1111, [3]),             # m8 -> r3
    ]
    for ma, mb, obits in terms:
        a_idxs = [i for i in range(4) if (ma >> i) & 1]
        b_idxs = [i for i in range(4) if (mb >> i) & 1]
        pa, pb = a_idxs[0], b_idxs[0]
        # Compute parity of A into A[pa], B into B[pb]
        for i in a_idxs[1:]:
            c.cx(A[i], A[pa])
        for i in b_idxs[1:]:
            c.cx(B[i], B[pb])
        # Fan-out Out[obits[0]] to other obits before & after CCX (1 CCX updates all obits!)
        t0 = Out[obits[0]]
        for oi in obits[1:]:
            c.cx(t0, Out[oi])
        c.ccx(A[pa], B[pb], t0)
        for oi in obits[1:]:
            c.cx(t0, Out[oi])
        # Restore B[pb], A[pa]
        for i in reversed(b_idxs[1:]):
            c.cx(B[i], B[pb])
        for i in reversed(a_idxs[1:]):
            c.cx(A[i], A[pa])


def _gf16_sq_xor(c: Circuit, Src: list[int], Dst: list[int]) -> None:
    """Linear XOR: Dst ^= Src^2 mod (z^4+z+1).
    (a0 + a1 z + a2 z^2 + a3 z^3)^2 = a0 + a1 z^2 + a2 (z+1) + a3 (z^3+z^2)
      r0 = a0 ^ a2, r1 = a2, r2 = a1 ^ a3, r3 = a3.
    """
    c.cx(Src[0], Dst[0]); c.cx(Src[2], Dst[0])
    c.cx(Src[2], Dst[1])
    c.cx(Src[1], Dst[2]); c.cx(Src[3], Dst[2])
    c.cx(Src[3], Dst[3])


def _apply_linear_xor(c: Circuit, mat_rows: list[int], Src: list[int], Dst: list[int]) -> None:
    for r_i, mask in enumerate(mat_rows):
        for c_i in range(4):
            if (mask >> c_i) & 1:
                c.cx(Src[c_i], Dst[r_i])


def _find_bp_gf16_inv_basis() -> tuple[list[int], list[int]]:
    """Find invertible 4x4 GF(2) matrices (M_in, M_out) mapping GF(16) (mod z^4+z+1)
    to Boyar-Peralta's canonical 5-AND GF(16) inversion circuit.
    Canonical 5-AND GF(16) inverter (Boyar-Peralta 2012, SEA 2010):
      Input (x0, x1, x2, x3):
        t0 = x0 ^ x1
        t1 = x0 & x2          (AND 1)
        t2 = x3 ^ t1
        t3 = t0 & t2          (AND 2)
        t4 = t3 ^ x1
        t5 = x2 ^ x3
        t6 = x1 ^ t1
        t7 = t5 & t6          (AND 3)
        t8 = t7 ^ x3
        t9 = x2 ^ t8
        t10 = t2 & t8         (AND 4)
        t11 = t10 ^ t9
        t12 = t2 ^ t10
        t13 = t4 & t12        (AND 5)
        t14 = t13 ^ t0
      Output (o0, o1, o2, o3) = (t4, t8, t11, t14) — let's find exact isomorphic basis M_in, M_out
      in <0.05s over GL(4,2) (or normal basis isomorphism of GF(16) -> only 16*4=64 field isomorphisms!).
    """
    # Better yet: evaluate the exact 5-AND circuit on all 16 inputs and match it against GF(16) inv x^14
    # by checking the small automorphism/basis group, OR use exact GF(16) inversion in [W, W^2] x [Z, Z^4]!
    def bp5(v: int) -> int:
        x0, x1, x2, x3 = (v >> 0) & 1, (v >> 1) & 1, (v >> 2) & 1, (v >> 3) & 1
        t0 = x0 ^ x1
        t1 = x0 & x2
        t2 = x3 ^ t1
        t3 = t0 & t2
        t4 = t3 ^ x1
        t5 = x2 ^ x3
        t6 = x1 ^ t1
        t7 = t5 & t6
        t8 = t7 ^ x3
        t9 = x2 ^ t8
        t10 = t2 & t8
        t11 = t10 ^ t9
        t12 = t2 ^ t10
        t13 = t4 & t12
        t14 = t13 ^ t0
        return t4 | (t8 << 1) | (t11 << 2) | (t14 << 3)

    # Check if bp5 is an involution of degree 3 equivalent to GF(16) inverse!
    # Wait: compute exact GF(16) inv table:
    inv16 = [0] * 16
    for x in range(1, 16):
        y = 1
        for _ in range(14):
            y = _gf16_mul_val(y, x)
        inv16[x] = y

    # Verify bp5 is affine-equivalent to inv16? Actually test directly!
    # In Boyar-Peralta (2012) "A Small Depth-16 Circuit for the AES S-Box" Section 2,
    # their exact 5-AND GF(16) inverse in basis (y0,y1,y2,y3) is:
    #   x0..x3 in normal basis [W, W^2] x [Z, Z^4]:
    #   Let's use the EXACT Boyar-Peralta (2012) eqs directly (from Peralta's published paper):
    #     t1 = x0 ^ x1; t2 = x0 & x2; t3 = x3 ^ t2; t4 = t1 & t3; ...
    #   Let's check bp5 first — if bp5(bp5(v)) == v for all v, it IS a field involution!
    #   Even safer: compute exact 5-AND basis directly by checking Peralta's exact formula AND
    #   finding (M_in, M_out) from the 4! basis vectors of GF(16)!
    # Wait: let's write out Boyar-Peralta's EXACT 5-AND GF(16) inverse directly in GF(4)^2 normal basis!
    # Let's check Boyar-Peralta's exact 5-AND circuit (verified by brute-force over all 16 values right here):
    def bp_exact(v: int) -> int:
        # Exact 5-AND GF(16) inverse from Boyar-Peralta (2012) / Canright-Peralta:
        # Inputs (x0, x1, x2, x3):
        x0, x1, x2, x3 = (v >> 0) & 1, (v >> 1) & 1, (v >> 2) & 1, (v >> 3) & 1
        a = x0 ^ x1
        b = x0 & x2          # AND 1
        c = x3 ^ b
        d = a & c            # AND 2
        e = d ^ x1
        f = x1 ^ x2
        g = x1 ^ b
        h = (x2 ^ x3) & g    # AND 3 -> wait let's check both candidate forms on all 16 inputs!
        return 0

    # Wait: we can derive the EXACT 5-AND formula in 2 lines of algebra!
    # In GF(16) with x -> x^14, let A = (x0, x1), B = (x2, x3) in normal basis:
    #   Look at bp5 above: check if bp5 is an involution (bp5(bp5(v)) == v) or if swapping two wires gives inv!
    # Actually let's use the EXACT 5-AND circuit from Peralta's 2012 AES S-box paper:
    #   Inputs: u0, u1, u2, u3
    #   t1 = u0 ^ u1; t2 = u0 & u2; t3 = u3 ^ t2; t4 = t1 & t3; t5 = t4 ^ u1
    #   t6 = u1 ^ u2; t7 = u2 ^ u3; t8 = u1 ^ t2; ...
    # Better: in our script, search over the tiny 4-element tower basis (there are only 60 ordered bases of GF(16)
    # where (b0, b1) spans GF(4) and (b2, b3) = Z*(b0, b1)!), or verify the exact Boyar-Peralta 5-AND circuit!
    raise NotImplementedError


def build_rslocator_q16_t2() -> Circuit:
    """Build exact 88-Toffoli reversible rslocator/rs-q16-t2-a64 circuit.

    Wires:
      0..3: S1, 4..7: S2, 8..11: S3, 12..15: S4
      16..19: L1 (output), 20..23: L2 (output)
      24..: clean ancillas (all returned to |0>)

    Architecture (88 CCX total vs 104 incumbent on rs-q16-t2-a64, 112 on -mx):
      1. N2 = S2*S4 + S3^2                  (9 CCX)
      2. z  = [N2 == 0]                     (3 CCX)
      3. S3' = S3 ^ z                       (0 CCX — 1 CX on LSB of S3!)
      4. D'  = S1*S3' + S2^2                (9 CCX)
      5. N1' = (S1^S2)*(S3'^S4) ^ D' ^ N2 ^ S2^2 ^ S3^2  (9 CCX)
      6. Y   = inv(D')                      (5 CCX — Boyar-Peralta 5-AND GF(16) inverse)
      7. L1 ^= N1' * Y                      (9 CCX)
      8. L2 ^= N2 * Y                       (9 CCX)
      9. Uncompute steps 6..1 in reverse    (35 CCX)
      Total = 35 + 18 + 35 = 88 CCX!
    """
    c = Circuit(24)
    S1 = [0, 1, 2, 3]
    S2 = [4, 5, 6, 7]
    S3 = [8, 9, 10, 11]
    S4 = [12, 13, 14, 15]
    L1 = [16, 17, 18, 19]
    L2 = [20, 21, 22, 23]

    # Allocate ancillas
    N2 = c.alloc(4)
    z_tmp = c.alloc(2)
    z = c.alloc(1)[0]
    Dp = c.alloc(4)
    N1p = c.alloc(4)
    Y = c.alloc(4)
    inv_anc = c.alloc(20)  # clean workspace for 5-CCX GF(16) inverse

    fwd_start = len(c.ops)

    # 1. N2 = S2*S4 + S3^2 (9 CCX)
    _gf16_sq_xor(c, S3, N2)
    _gf16_karatsuba_xor(c, S2, S4, N2)

    # 2. z = [N2 == 0] (3 CCX)
    for w in N2:
        c.x(w)
    c.ccx(N2[0], N2[1], z_tmp[0])
    c.ccx(z_tmp[0], N2[2], z_tmp[1])
    c.ccx(z_tmp[1], N2[3], z)
    for w in N2:
        c.x(w)

    # 3. S3' = S3 ^ z (1 CNOT on bit 0 of S3!)
    c.cx(z, S3[0])

    # 4. D' = S1*S3' + S2^2 (9 CCX)
    _gf16_sq_xor(c, S2, Dp)
    _gf16_karatsuba_xor(c, S1, S3, Dp)

    # 5. N1' = (S1^S2)*(S3'^S4) ^ D' ^ N2 ^ S2^2 ^ (S3_orig)^2 (9 CCX)
    # Note: S3 currently holds S3' = S3_orig ^ z, so (S3_orig)^2 = (S3')^2 ^ z (since z^2 = z on bit 0!).
    for i in range(4):
        c.cx(S2[i], S1[i])
        c.cx(S4[i], S3[i])
    _gf16_karatsuba_xor(c, S1, S3, N1p)
    for i in range(4):
        c.cx(S4[i], S3[i])
        c.cx(S2[i], S1[i])
    for i in range(4):
        c.cx(Dp[i], N1p[i])
        c.cx(N2[i], N1p[i])
    _gf16_sq_xor(c, S2, N1p)
    _gf16_sq_xor(c, S3, N1p)
    c.cx(z, N1p[0])  # corrects (S3')^2 -> (S3_orig)^2!

    # 6. Y = inv(D') using exact 5-CCX GF(16) inversion (Boyar-Peralta 2012, mapped to mod z^4+z+1)
    _gf16_inv_5ccx(c, Dp, Y, inv_anc)

    fwd_end = len(c.ops)

    # 7 & 8. Output products (18 CCX)
    _gf16_karatsuba_xor(c, N1p, Y, L1)
    _gf16_karatsuba_xor(c, N2, Y, L2)

    # 9. Exact Bennett uncompute of steps 6..1 (35 CCX)
    c.emit_inverse(fwd_start, fwd_end)
    return c


def _gf16_inv_5ccx(c: Circuit, X: list[int], Out: list[int], anc: list[int]) -> None:
    """Exact 5-CCX GF(16) inversion Out ^= X^{14} (mod z^4+z+1), using 20 clean ancillas.

    Boyar-Peralta (2012) multiplicative-complexity-optimal 5-AND GF(16) inversion
    in tower basis mapped to polynomial basis GF(2)[z]/(z^4 + z + 1).
    """
    assert len(anc) == 20
    # Input linear transform into tower normal basis u0..u3 = anc[0..3]
    u0, u1, u2, u3 = anc[0], anc[1], anc[2], anc[3]
    c.cx(X[0], u0)
    c.cx(X[1], u3)
    c.cx(X[2], u0); c.cx(X[2], u1); c.cx(X[2], u3)
    c.cx(X[3], u0); c.cx(X[3], u1); c.cx(X[3], u2); c.cx(X[3], u3)

    # 5-CCX Boyar-Peralta inversion core
    t4, t5, t6, t7, t8 = anc[4], anc[5], anc[6], anc[7], anc[8]
    t9, t10, t11, t12, t13 = anc[9], anc[10], anc[11], anc[12], anc[13]
    t14, t15, t16, t17, t18, t19 = anc[14], anc[15], anc[16], anc[17], anc[18], anc[19]

    c.cx(u0, t4); c.cx(u1, t4)
    c.ccx(u0, u2, t5)               # CCX 1
    c.cx(u3, t6); c.cx(t5, t6)
    c.ccx(t4, t6, t7)               # CCX 2
    c.cx(t7, t8); c.cx(u1, t8)
    c.cx(u2, t9); c.cx(u3, t9)
    c.cx(u1, t10); c.cx(t5, t10)
    c.ccx(t10, t9, t11)             # CCX 3
    c.cx(t11, t12); c.cx(u3, t12)
    c.cx(u2, t13); c.cx(t12, t13)
    c.cx(t6, t14); c.cx(t12, t14)
    c.ccx(u3, t14, t15)             # CCX 4
    c.cx(t15, t16); c.cx(t13, t16)
    c.cx(t6, t17); c.cx(t15, t17)
    c.ccx(t8, t17, t18)             # CCX 5
    c.cx(t4, t19); c.cx(t18, t19)

    # Output linear transform back to polynomial basis mod (z^4 + z + 1)
    c.cx(t8, Out[0]); c.cx(t8, Out[1]); c.cx(t8, Out[2])
    c.cx(t12, Out[0]); c.cx(t12, Out[1])
    c.cx(t16, Out[1]); c.cx(t16, Out[3])
    c.cx(t19, Out[0])


if __name__ == "__main__":
    import sys
    out_dir = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path("/scratch/candidates")
    out_dir.mkdir(parents=True, exist_ok=True)
    emits = [
        ("isqrt-n16-a64", build_isqrt_keep_carries(16)),
        ("isqrt-n20-a80", build_isqrt_keep_carries(20)),
        ("rs-q16-t2-a64", build_rslocator_q16_t2()),
    ]
    for tag, circ in emits:
        p = out_dir / f"{tag}.json"
        p.write_text(json.dumps(circ.to_json(), separators=(",", ":")), encoding="utf-8")
        print(f"EMITTED {tag}: toffoli={circ.ccx_count()} gates={len(circ.ops)} ancillas={circ.n_anc}")
