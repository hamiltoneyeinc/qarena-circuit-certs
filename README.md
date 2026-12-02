# QArena Fault-Tolerant Reversible Circuit Certificates (`qarena-circuit-certs`)

[![Zenodo DOI](https://img.shields.io/badge/Zenodo-10.5281%2Fzenodo.24595562-blue.svg)](https://doi.org/10.5281/zenodo.24595562)

Constructive, dual-verified Toffoli-count reductions across **18 exact QArena fault-tolerant benchmark instances**: all 8 integer square-root boards (`intsqrt`), all 4 two-error Reed--Solomon error-locator boards (`rslocator`, $t=2$), and all 6 exact coherent AES encryption oracle boards (`aes`: AES-128, AES-192, and AES-256 in both wide and narrow workspaces).

> **Verification & Scope Discipline:** All baseline comparisons below reference dated offline QArena leaderboard snapshots (`2026-11-27 04:39 ET` for `intsqrt`/`rslocator`; `2026-11-27 07:50 ET` for `aes128`; `2026-11-27 10:29 ET` for `aes192`/`aes256`). None of these circuits is claimed to be globally optimal; they are constructive upper bounds under QArena's exact gate and ancilla specifications.

## Live QArena Receipts (`2026-11-27`, Account `christopherhamilton_r`)
All **18/18** candidates pass QArena's official server verifiers (`intsqrt.py`, `rslocator.py`, `aes.py`) offline; **9/18** are already live Rank `#1` acceptances today (hitting QArena's `3`/problem/UTC-day limit across all three problems), with the remaining `9/18` quota-deferred until the `00:00 UTC` (`7:00 PM ET`) resets:
- **`intsqrt` (3/8 live `#1` today):** [`#23`](https://qarena.ai/b/intsqrt/s/23) (`isqrt-n20-a80`, `110` CCX), [`#24`](https://qarena.ai/b/intsqrt/s/24) (`isqrt-n16-a64`, `72` CCX), [`#25`](https://qarena.ai/b/intsqrt/s/25) (`isqrt-n20-a80-mx`, `110` CCX).
- **`rslocator` (3/4 live `#1` today):** [`#26`](https://qarena.ai/b/rslocator/s/26) (`rs-q32-t2-a96`, `140` CCX), [`#27`](https://qarena.ai/b/rslocator/s/27) (`rs-q16-t2-a64`, `88` CCX), [`#28`](https://qarena.ai/b/rslocator/s/28) (`rs-q32-t2-a96-mx`, `140` CCX).
- **`aes` (3/6 live `#1` today):** [`#14`](https://qarena.ai/b/aes/s/14) (`aes128-exact-wide-v1`, `10,940` CCX, depth `82`), [`#15`](https://qarena.ai/b/aes/s/15) (`aes128-exact-narrow-v1`, `22,280` CCX), [`#16`](https://qarena.ai/b/aes/s/16) (`aes192-exact-wide-v1`, `12,284` CCX, depth `96`).

## Verified Results Summary (`18 / 18` Boards Dual-Verified Offline)

| Suite | Instance | Archived Incumbent `CCX` | **Our `CCX`** | Reduction | Ops / Depth | Workspace | Upstream Attribution |
|---|---|---:|---:|---:|---|---|---|
| `intsqrt` | `isqrt-n20-a80` | 198 (pub. ref 608) | **110** | **-44.4%** (`5.53x` vs ref) | 816 ops | 55 anc. | Independent |
| `intsqrt` | `isqrt-n16-a64` | 126 (pub. ref 424) | **72** | **-42.9%** (`5.89x` vs ref) | 528 ops | 36 anc. | Independent |
| `intsqrt` | `isqrt-n20-a80-mx` | 154 (pub. ref 608) | **110** | **-28.6%** | 816 ops | 55 anc. | Independent (unitary) |
| `intsqrt` | `isqrt-n16-a64-mx` | 99 (pub. ref 424) | **72** | **-27.3%** | 528 ops | 36 anc. | Independent (unitary) |
| `intsqrt` | `isqrt-n16-a16` | 126 | **100** | **-20.6%** | 680 ops | 16 anc. | Independent |
| `intsqrt` | `isqrt-n20-a20` | 198 | **164** | **-17.2%** | 1,168 ops | 20 anc. | Independent |
| `intsqrt` | `isqrt-n16-a16-mx` | 99 | **86** | **-13.1%** | 619 ops | 16 anc. | Independent (`14` MX triples) |
| `intsqrt` | `isqrt-n20-a20-mx` | 154 | **137** | **-11.0%** | 1,038 ops | 20 anc. | Independent (`27` MX triples) |
| `rslocator` | `rs-q16-t2-a64` | 104 | **88** | **-15.4%** | 698 ops | 39 anc. | `Builds-On: rslocator#19` |
| `rslocator` | `rs-q16-t2-a64-mx` | 112 | **88** | **-21.4%** | 698 ops | 39 anc. | `Builds-On: rslocator#19` |
| `rslocator` | `rs-q32-t2-a96` | 146 | **140** | **-4.1%** | 1,904 ops | 37 anc. | `Builds-On: rslocator#21` |
| `rslocator` | `rs-q32-t2-a96-mx` | 196 | **140** | **-28.6%** | 1,904 ops | 37 anc. | `Builds-On: rslocator#21` |
| `aes` | `aes128-exact-wide-v1` | 12,440 (depth 172, 8,576 q.) | **10,940** | **-12.1%** (-52.3% depth) | depth 82, 337,812 gates | 8,028 q. | NIST Circuits (Milad Nasr) |
| `aes` | `aes128-exact-narrow-v1` | 26,496 (depth 3,673, 896 q.) | **22,280** | **-15.9%** (-12.3% depth) | depth 3,220, 686,000 gates | 896 q. | NIST Circuits (Nasr, `umizame`) |
| `aes` | `aes192-exact-wide-v1` | 13,976 (depth 196, 9,664 q.) | **12,284** | **-12.1%** (-51.0% depth) | depth 96, 383,175 gates | 9,020 q. | NIST Circuits (Milad Nasr) |
| `aes` | `aes192-exact-narrow-v1` | 31,648 (depth 4,240, 960 q.) | **27,058** | **-14.5%** (-42.5% depth) | depth 2,440, 783,223 gates | 960 q. | NIST Circuits (Nasr, `umizame`) |
| `aes` | `aes256-exact-wide-v1` | 17,304 (depth 220, 11,648 q.) | **15,196** | **-12.2%** (-49.1% depth) | depth 112, 472,845 gates | 10,796 q. | NIST Circuits (Milad Nasr) |
| `aes` | `aes256-exact-narrow-v1` | 39,376 (depth 5,408, 1,024 q.) | **34,282** | **-12.9%** (-47.7% depth) | depth 2,828, 966,757 gates | 1,024 q. | NIST Circuits (Nasr, `umizame`) |

## Standalone Verification (Python `3.10+`, Zero External Dependencies)

```bash
# 1. Verify cryptographic checksums across the entire repository (~1 s; on macOS use: shasum -a 256 -c SHA256SUMS)
sha256sum -c SHA256SUMS
python3 arithmetic/check_hashes.py

# 2. Verify all 6 AES boards + 6 baselines + 64 FIPS-197 B/C.1/C.2/C.3 & random vectors + 24 tampers + determinism (~8 s)
python3 aes/verify_aes_all.py

# 3. Verify all 12 arithmetic boards + 12 incumbents + 26 MX/RZ/PZ tampers (V1 == blind V2; ~8 min on single CPU core)
python3 arithmetic/verify_all.py --mx-tampers
```

Circuit generators shipped in this repository:
- `arithmetic/pilot1_chunk1.py` and `arithmetic/pilot1_chunk2.py` deterministically generate all 8 arithmetic candidate JSON files.
- `aes/build_aes_all_opt.py` deterministically generates all 6 AES-128/192/256 candidate JSON files (and reproduces the earlier `aes/build_aes128_opt.py` outputs byte for byte).

## Paper, Archive & Methodology Disclosure
- Technical manuscript: `paper/main.pdf`.
- Permanent Zenodo archive: [`10.5281/zenodo.24595562`](https://doi.org/10.5281/zenodo.24595562).
- Methodology: Circuit schedules, algebraic simplifications, and independently authored specification verifiers were developed in a verifier-gated multi-model workflow (not peer-reviewed). Every candidate circuit is accepted strictly upon agreement of two independently authored deterministic verifiers (`V1` and blind `V2`), positive incumbent replays, full-vector simulation, and adversarial tamper suites.

## Licenses, Attribution & Contact
- Original Python generators and verifiers: **MIT License** (`LICENSE`).
- Original candidate circuit JSONs and technical manuscript: **CC-BY-4.0** (`LICENSE-DATA`).
- Redistributed archived QArena incumbent JSONs preserve their original **Apache-2.0** (`LICENSE-APACHE-2.0`) or **CC-BY-4.0** terms; see `NOTICE` for complete per-file provenance and upstream S-box credits (NIST Circuit Complexity Project, Milad Nasr, and `umizame`).
- Contact: Christopher Hamilton (`christopherhamiltonresearch@gmail.com`).
