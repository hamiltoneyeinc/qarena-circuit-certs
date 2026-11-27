# QArena Exact Coherent AES-128, AES-192, and AES-256 Oracle Candidates (`aes-xor-v1`)

Independently dual-verified reversible circuit candidates for all **6 QArena `/b/aes`** boards (`aes128`, `aes192`, `aes256` wide and narrow), generated deterministically and clean-room relative to QArena's archived baselines (`a_1799.json`–`a_1804.json`) by `build_aes_all_opt.py` (which reproduces the earlier `build_aes128_opt.py` AES-128 outputs byte for byte).

## Comparison Against Archived Leaderboard Snapshots (`2026-11-27 07:50 ET` AES-128; `10:29 ET` AES-192/256)

| Board | Archived #1 Baseline (`lb_*.json`) | **Our Candidate** | Reduction | Dual `V1 == Blind V2` |
|---|---|---|---|---|
| `aes128-exact-wide-v1` | `a_1800.json`: `12,440` CCX, depth `172`, `8,576` q., `371,136` gates | **`10,940` CCX, depth `82`, `8,028` q., `337,812` gates** | **`-1,500` CCX (`-12.1%`), `-90` depth (`-52.3%`), `-548` q.** | PASS (`12` FIPS/rand + `64`-vec depth) |
| `aes128-exact-narrow-v1` | `a_1799.json`: `26,496` CCX, depth `3,673`, `896` q. (`512` anc.), `749,648` gates | **`22,280` CCX, depth `3,220`, `896` q. (`512` anc.), `686,000` gates** | **`-4,216` CCX (`-15.9%`), `-453` depth (`-12.3%`)** | PASS (`12` FIPS/rand + `64`-vec depth) |
| `aes192-exact-wide-v1` | `a_1802.json`: `13,976` CCX, depth `196`, `9,664` q., `420,010` gates | **`12,284` CCX, depth `96`, `9,020` q., `383,175` gates** | **`-1,692` CCX (`-12.1%`), `-100` depth (`-51.0%`), `-644` q.** | PASS (`10` FIPS/rand + `64`-vec depth) |
| `aes192-exact-narrow-v1` | `a_1801.json`: `31,648` CCX, depth `4,240`, `960` q. (`512` anc.), `898,368` gates | **`27,058` CCX, depth `2,440`, `960` q. (`512` anc.), `783,223` gates** | **`-4,590` CCX (`-14.5%`), `-1,800` depth (`-42.5%`)** | PASS (`10` FIPS/rand + `64`-vec depth) |
| `aes256-exact-wide-v1` | `a_1804.json`: `17,304` CCX, depth `220`, `11,648` q., `517,624` gates | **`15,196` CCX, depth `112`, `10,796` q., `472,845` gates** | **`-2,108` CCX (`-12.2%`), `-108` depth (`-49.1%`), `-852` q.** | PASS (`10` FIPS/rand + `64`-vec depth) |
| `aes256-exact-narrow-v1` | `a_1803.json`: `39,376` CCX, depth `5,408`, `1,024` q. (`512` anc.), `1,115,086` gates | **`34,282` CCX, depth `2,828`, `1,024` q. (`512` anc.), `966,757` gates** | **`-5,094` CCX (`-12.9%`), `-2,580` depth (`-47.7%`)** | PASS (`10` FIPS/rand + `64`-vec depth) |

*Note: Live QArena platform rank and server-side verifier acceptance are reported strictly from official platform receipts upon upload.*

## Key Algorithmic Improvements
1. **Conjugated Leaf-Product Clean S-Box (`43` Toffolis vs `46` in `a_1799`–`a_1804`):**
   - Uses affine AND/XOR masks derived from two AES S-box straight-line programs published by the NIST Circuit Complexity Project (`https://github.com/usnistgov/Circuits`): the 28-AND depth-4 circuit (`aes-sbox-a28-ad4-g153-gd15-xx125-29.circ.txt`, credited to **Milad Nasr**) and the 29-AND circuit (`aes-sbox-a29-ad5-g184-gd16-xx155-26.circ.txt`, credited to **`umizame`**).
   - Conjugating the target byte `y` by an invertible linear layer lets linearly independent leaf AND gates write directly into `y` without uncomputation overhead, yielding a `43`-Toffoli depth-`8` (`71`-ancilla) clean S-box and `28`-Toffoli depth-`4` (`84`-ancilla) garbage S-box for wide circuits, plus compact `9`-ancilla clean (`43` CCX) and variable-cleanup streaming S-boxes for narrow circuits.
2. **Wide Schedules (`aes128/192/256-exact-wide-v1`):** Overlap final-round key-expansion S-boxes (via an isolated 4-byte copy + word-prefix conjugation on `Y`) with the penultimate state round and (for AES-256) expand the alternating key-ring half concurrently with the state layer, cutting Toffoli count by `12.1%–12.2%`, Toffoli depth by `49.1%–52.3%`, and qubits by `548–852`.
3. **Narrow Schedules (`aes128/192/256-exact-narrow-v1`, exact `512` ancillas):** Retain 10 bytes (AES-128) or 7 bytes (AES-192/256) at round `Nr - 5`, run three out-of-place rounds, and stream rounds `Nr - 1` and `Nr` one 32-bit column at a time using mixed-garbage streaming blocks (`31` retained garbage + `9` reusable scratch wires for AES-192/256), cutting `12.9%–15.9%` Toffolis and `12.3%–47.7%` depth at zero extra qubits.

## Standalone Verification (~8 seconds, zero dependencies)
```bash
python3 aes/verify_aes_all.py
```
Verifies all 6 candidates and all 6 archived baselines under `verifier_aes_v1.py` and independently authored blind `verifier_aes_v2.py`, replays 64 expanded FIPS-197 Appendix B/C.1/C.2/C.3 and random vectors across all 6 boards (`38,345,744` total gate updates), checks 24/24 adversarial negative tampers across all failure classes (semantic, key-width, ancilla bounds, block cleanup, garbage dependence on `y`, top-level `CCX`, dirty `CALL` ancilla, `UNCALL` mismatch, operand aliasing, target-to-target `CX`, ancilla on key wire, boolean/float wires, duplicate and unknown JSON keys), and confirms byte-for-byte deterministic regeneration of all 6 candidate JSONs from `build_aes_all_opt.py`.

## Licensing
- Candidate circuit JSONs (`aes/candidates/*.json`): **CC-BY-4.0** (matching QArena's default upload license).
- Generators and verifiers: **MIT License**.
- Archived QArena baselines (`a_1799.json`–`a_1804.json`): **Apache-2.0** (see root `NOTICE` and `LICENSE-APACHE-2.0`).
