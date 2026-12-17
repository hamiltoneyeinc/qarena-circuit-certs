# Verified Toffoli-Count Reductions for Reversible Arithmetic and the Coherent AES-128/192/256 Oracle Family on QArena

**Author:** Christopher Hamilton (Independent Researcher, ORCID [0009-0007-5367-8615](https://orcid.org/0009-0007-5367-8615))  
**Contact:** `christopherhamiltonresearch@gmail.com`  
**Zenodo DOI (`v1.1.0`):** [`10.5281/zenodo.25334770`](https://doi.org/10.5281/zenodo.25334770) (Concept DOI: [`10.5281/zenodo.24595562`](https://doi.org/10.5281/zenodo.24595562); previous `v1.0.1`: [`10.5281/zenodo.24598971`](https://doi.org/10.5281/zenodo.24598971))  
**Preprint PDF (13 pages, v1.1.0):** [`paper/main.pdf`](paper/main.pdf) (SHA-256 `37ba0c6894ad49fe6a026affadc6e7a9ffd20bfa045472747352c2d60d602bbd`; [LaTeX source](paper/main.tex), [bibliography](paper/references.bib), [figure script](paper/make_figures.py))

## Abstract

QArena hosts exact, self-contained reversible-circuit benchmarks with deterministic verifiers, which removes the interface ambiguities that make published quantum arithmetic and cipher costs hard to compare. This paper reports constructive Toffoli-count reductions on all 18 instances of three QArena fault-tolerant suites: the eight integer square-root boards, the four two-error Reed-Solomon error-locator boards, and the six exact coherent AES encryption oracle boards (AES-128, AES-192 and AES-256, each in a wide and a narrow workspace). A keep-carry non-restoring recursion reaches h(h+1) Toffolis for the square root (72 at n=16, 110 at n=20), which is 11.0% to 44.4% below the archived incumbents. Folded fallback handling and mirror uncomputation give 88 and 140 Toffolis for the GF(16) and GF(32) locators. For AES, conjugated leaf-product S-boxes derived from two straight-line programs of the NIST Circuit Complexity Project, combined with round-overlap and column-streamed scheduling, reduce Toffoli counts by 12.1% to 15.9% and Toffoli depth by up to 52.3%: 10,940 (wide) and 22,280 (narrow) for AES-128, 12,284 and 27,058 for AES-192, and 15,196 and 34,282 for AES-256. Every circuit is accepted by two independently authored deterministic verifiers and replayed against the archived incumbents, with 64 gate-by-gate FIPS 197 and random-vector simulations across the six AES candidates (12 per AES-128 board and 10 per AES-192/256 board) and 50 adversarial tampers (24 AES and 26 arithmetic) rejected by both verifiers. The circuits are constructive upper bounds under QArena's exact interface, not optimality claims.

> **Verification & Scope Discipline:** All baseline comparisons below reference archived QArena leaderboard snapshots (documented capture times `2026-11-27 04:39 ET` for `intsqrt`/`rslocator`; `2026-11-27 07:50 ET` for `aes128`; `2026-11-27 10:29 ET` for `aes192`/`aes256`; the JSON files themselves store submission creation dates `2026-11-17` and `2026-11-22` in AES, and `2026-11-18, 22, 23, 26, 27` in arithmetic). None of these circuits is claimed to be globally optimal; they are constructive upper bounds under QArena's exact gate and total-qubit (`<= 16,384` wide AES; `<= 512` ancillas narrow AES) specifications.

## Dated Live QArena Receipts (`2026-11-27`, Account `christopherhamilton_r`)

All **18/18** candidates pass both independent offline verifiers (`V1` and blind `V2`). On `2026-11-27` (not re-queried for `v1.1.0`), **9/18** were submitted under QArena's `3`/problem/UTC-day limit and accepted at Rank `#1`:
- **`intsqrt` (3/8):** [`#23`](https://qarena.ai/b/intsqrt/s/23) (`isqrt-n20-a80`, `110` CCX), [`#24`](https://qarena.ai/b/intsqrt/s/24) (`isqrt-n16-a64`, `72` CCX), [`#25`](https://qarena.ai/b/intsqrt/s/25) (`isqrt-n20-a80-mx`, `110` CCX).
- **`rslocator` (3/4):** [`#26`](https://qarena.ai/b/rslocator/s/26) (`rs-q32-t2-a96`, `140` CCX), [`#27`](https://qarena.ai/b/rslocator/s/27) (`rs-q16-t2-a64`, `88` CCX), [`#28`](https://qarena.ai/b/rslocator/s/28) (`rs-q32-t2-a96-mx`, `140` CCX).
- **`aes` (3/6):** [`#14`](https://qarena.ai/b/aes/s/14) (`aes128-exact-wide-v1`, `10,940` CCX, depth `82`), [`#15`](https://qarena.ai/b/aes/s/15) (`aes128-exact-narrow-v1`, `22,280` CCX), [`#16`](https://qarena.ai/b/aes/s/16) (`aes192-exact-wide-v1`, `12,284` CCX, depth `96`).

## Verified Results Summary (`18 / 18` Boards Dual-Verified Offline)

| Suite | Instance | Archived Incumbent `CCX` | **Our `CCX`** | Reduction | Ops / Depth | Workspace | Upstream Attribution |
|---|---|---:|---:|---:|---|---|---|
| `intsqrt` | `isqrt-n20-a80` | 198 (`lit-munoz-coreas-thapliyal`: 608) | **110** | **-44.4%** (`5.53x` vs 608) | 816 ops | 55 anc. | Independent |
| `intsqrt` | `isqrt-n16-a64` | 126 (`lit-munoz-coreas-thapliyal`: 424) | **72** | **-42.9%** (`5.89x` vs 424) | 528 ops | 36 anc. | Independent |
| `intsqrt` | `isqrt-n20-a80-mx` | 154 (`lit-munoz-coreas-thapliyal`: 608) | **110** | **-28.6%** | 816 ops | 55 anc. | Independent (unitary) |
| `intsqrt` | `isqrt-n16-a64-mx` | 99 (`lit-munoz-coreas-thapliyal`: 424) | **72** | **-27.3%** | 528 ops | 36 anc. | Independent (unitary) |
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

## Standalone Verification & Manuscript Build (Python `3.10+`)

```bash
# 1. Verify cryptographic checksums across the entire repository (~1 s)
sha256sum -c SHA256SUMS
python3 arithmetic/check_hashes.py

# 2. Verify all 6 AES boards + 6 baselines + 64 FIPS-197 B/C.1/C.2/C.3 & random vectors + 24 tampers + determinism (~8 s)
python3 aes/verify_aes_all.py

# 3. Verify all 12 arithmetic boards + 12 incumbents + 26 MX/RZ/PZ tampers (V1 == blind V2; ~8 min on single CPU core)
python3 arithmetic/verify_all.py --mx-tampers

# 4. Regenerate pure vector figures (requires matplotlib with Liberation Sans and DejaVu Sans) and deterministic PDF
python3 paper/make_figures.py
(cd paper && export SOURCE_DATE_EPOCH=1797465600 && pdflatex main && bibtex main && pdflatex main && pdflatex main)
```

Circuit generators shipped in this repository:
- [`arithmetic/pilot1_chunk1.py`](arithmetic/pilot1_chunk1.py) and [`arithmetic/pilot1_chunk2.py`](arithmetic/pilot1_chunk2.py) deterministically generate all 8 arithmetic candidate JSON files.
- [`aes/build_aes_all_opt.py`](aes/build_aes_all_opt.py) deterministically generates all 6 AES-128/192/256 candidate JSON files (and reproduces the earlier [`aes/build_aes128_opt.py`](aes/build_aes128_opt.py) outputs byte for byte).

## Release History

- **v1.1.0** (2026-12-17, `10.5281/zenodo.25334770`): Upgrades `paper/main.pdf` to Rule 18 house style (13 pages, two pure vector figures via `paper/make_figures.py`, verified author-year bibliography with DOIs/URLs) and discloses all six forensic checks in Table 7 (`<= 16,384` total wide AES cap; `lit-munoz-coreas-thapliyal` snapshot attribution; AES-128 wide `best_per_user` second row ID 2148; snapshot creation vs documented capture dates; `v1.0.1` / `7ffa9dd` DOI metadata sync; preserved `LICENSE-DATA` template wording). Zero changes to any circuit file, verifier, generator, snapshot, or `arithmetic/MANIFEST.sha256`.
- **v1.0.0 / v1.0.1** (2026-11-27, `10.5281/zenodo.24598971`): Initial tag `v1.0.0` and Zenodo version of record `v1.0.1` with all 18 verified boards, dual verifiers, dated snapshots, and companion manuscript.

## Methodology, Licenses & Contact

- **Methodology:** Circuit schedules, algebraic simplifications, and independently authored specification verifiers were developed in a verifier-gated multi-model workflow (not peer-reviewed). Every candidate circuit is accepted strictly upon agreement of two independently authored deterministic verifiers (`V1` and blind `V2`), positive incumbent replays, full-vector simulation, and adversarial tamper suites.
- **Original Python generators, verifiers, and figure script:** MIT License ([`LICENSE`](LICENSE)).
- **Original candidate circuit JSONs and technical manuscript:** CC-BY-4.0 ([`LICENSE-DATA`](LICENSE-DATA)).
- **Redistributed archived QArena incumbent JSONs:** Preserve original Apache-2.0 ([`LICENSE-APACHE-2.0`](LICENSE-APACHE-2.0)) or CC-BY-4.0 terms; see [`NOTICE`](NOTICE) for complete per-file provenance and upstream S-box credits (NIST Circuit Complexity Project, Milad Nasr, and `umizame`).
- **Contact:** Christopher Hamilton (`christopherhamiltonresearch@gmail.com`).

## Citation (BibTeX)

```bibtex
@software{hamilton2026qarena,
  author  = {Hamilton, Christopher},
  title   = {Verified {Toffoli}-Count Reductions for Reversible Arithmetic and the Coherent {AES-128/192/256} Oracle Family on {QArena}},
  year    = {2026},
  version = {1.1.0},
  doi     = {10.5281/zenodo.25334770},
  url     = {https://github.com/hamiltoneyeinc/qarena-circuit-certs}
}
```
