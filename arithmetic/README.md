# QArena Exact Reversible Arithmetic (`intsqrt` & `rslocator`, 12/12 Boards)

Eight distinct reversible circuits improving all 12 archived QArena board incumbents (`2026-11-27 04:39 ET`) across `intsqrt` (8 boards) and `rslocator t=2` (4 boards) by **4.1% to 44.4%** fewer Toffoli (`CCX`) gates.

## Standalone Replay & Verification (Python `3.10+`, ~8 minutes)
```bash
python3 arithmetic/check_hashes.py
python3 arithmetic/verify_all.py --mx-tampers
```
- **Deterministic Generators:** `pilot1_chunk1.py` (wide `intsqrt` + GF(16) `rslocator`) and `pilot1_chunk2.py` (tight-ancilla `intsqrt` + GF(32) `rslocator`) deterministically emit all 8 candidate JSON files.
- **Dual Independent Verifiers:** Primary bit-parallel simulator `verifier_v1.py` and independently authored blind specification-only verifier `verifier_v2.py` agree on all 12/12 candidates and all 12/12 archived incumbents (`8` distinct baseline files).
- **Adversarial Tampers:** Both verifiers reject all 26/26 `MX/RZ/PZ` liveness, inactive-control, and phase-record ordering tampers (`verify_all.py --mx-tampers`).
- **Off-Promise Unitarity:** Both `rslocator` circuits (`rs-q16-t2-a64.json` across all `65,536` inputs and `rs-q32-t2-a96.json` across all `1,048,576` inputs) restore all input and ancilla wires cleanly even on unpromised syndrome tuples.

## Key Constructions
1. **`intsqrt` wide (`isqrt-n16-a64`, `isqrt-n20-a80`, and `-mx`):** Keep-carry modulo-$2^{k+3}$ non-restoring recursion reaches exact $h(h+1)$ Toffolis (`72` at $n=16$, `110` at $n=20$), strictly improving both unitary and `-mx` wide boards without needing measurements.
2. **`intsqrt` tight (`isqrt-n16-a16`, `isqrt-n20-a20`, and `-mx`):** In-place Cuccaro carry-only final step plus persistent-ancilla pebbling (`100` / `164` unitary) and streaming `MX/RZ/PZ` phase-polynomial uncomputation (`86` with 14 triples / `137` with 27 triples).
3. **`rslocator` GF(16) (`88` Toffolis; `Builds-On: rslocator#19`):** Folds the degeneracy indicator $z = [N_2 = 0]$ ($N_2 = S_2 S_4 + S_3^2$) into $S_3' = S_3 \oplus z$ with a single CNOT plus Karatsuba product reuse, 5-AND GF(16) inversion, and Bennett mirror uncomputation.
4. **`rslocator` GF(32) (`140` Toffolis; `Builds-On: rslocator#21`):** Retains the three intermediate AND-tree wires of $z = [N_2 = 0]$ on ancillas `64..66` (`37/96` ancillas) to enable direct mirror uncomputation (-6 Toffolis, -132 total ops vs `rslocator#21`).

See root `NOTICE` for full per-file incumbent licensing and attribution.
