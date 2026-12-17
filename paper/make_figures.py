#!/usr/bin/env python3
"""Generate Figures 1 and 2 of paper/main.tex as pure vector PDFs.

Run from the repository root:

    python3 paper/make_figures.py          # writes paper/figures/*.pdf
    python3 paper/make_figures.py --png    # also writes 300-DPI PNG previews

Every plotted value is computed from the circuit files and receipts of this repository:

    arithmetic/candidates/*.json            8 candidate circuits (CCX, op, MX and ancilla counts)
    arithmetic/incumbents/a_*.json          12 archived incumbent circuits (CCX counts)
    arithmetic/snapshots/*.json             dated leaderboard snapshots and their manifest
    aes/candidates/*.json                   6 AES candidates (expanded CCX, Toffoli depth, gates, qubits)
    aes/a_1799.json .. aes/a_1804.json      6 archived AES baselines (same metrics)
    aes/lb_*.json                           dated AES leaderboard snapshots
    SHA256SUMS                              digests of every file above

The check functions recompute every count, delta and percentage from the circuit files and
snapshots against Python constants matching paper/main.tex (the script does not parse the LaTeX
source) and stop the run on any disagreement. Figures are drawn at their placed width (6.50 in)
with 8.5 pt Liberation Sans text (DejaVu Sans for monospaced math text), so labels print at true
size. Toffoli depth follows the QArena rule: a gate
takes the largest level among its wires, plus one if it is a Toffoli gate, and gives that level
to all of its wires; UNCALL replays a block in reverse order.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ARITH = ROOT / "arithmetic"
AES = ROOT / "aes"
OUT = ROOT / "paper" / "figures"
SUMS_PATH = ROOT / "SHA256SUMS"

WIDTH = 6.50  # inches: US Letter with 1 in side margins

BLACK = "#000000"
GRID = "#5a6772"
# Okabe-Ito colors
BLUE = "#0072B2"
SKY = "#56B4E9"
ORANGE = "#E69F00"
VERMILLION = "#D55E00"
GREEN = "#009E73"

# ------------------------------------------------------------------ numbers printed in paper/main.tex
# (suite, instance, candidate file, incumbent file, incumbent CCX, our CCX, our ops, our ancillas,
#  our MX records, printed percent change)
ARITH_BOARDS = [
    ("intsqrt", "isqrt-n20-a80", "isqrt-n20-a80.json", "a_1883.json", 198, 110, 816, 55, 0, -44.4),
    ("intsqrt", "isqrt-n16-a64", "isqrt-n16-a64.json", "a_1879.json", 126, 72, 528, 36, 0, -42.9),
    ("intsqrt", "isqrt-n20-a80-mx", "isqrt-n20-a80.json", "a_1882.json", 154, 110, 816, 55, 0, -28.6),
    ("intsqrt", "isqrt-n16-a64-mx", "isqrt-n16-a64.json", "a_1878.json", 99, 72, 528, 36, 0, -27.3),
    ("intsqrt", "isqrt-n16-a16", "isqrt-n16-a16.json", "a_1877.json", 126, 100, 680, 16, 0, -20.6),
    ("intsqrt", "isqrt-n20-a20", "isqrt-n20-a20.json", "a_1881.json", 198, 164, 1168, 20, 0, -17.2),
    ("intsqrt", "isqrt-n16-a16-mx", "isqrt-n16-a16-mx.json", "a_1876.json", 99, 86, 619, 16, 14, -13.1),
    ("intsqrt", "isqrt-n20-a20-mx", "isqrt-n20-a20-mx.json", "a_1880.json", 154, 137, 1038, 20, 27, -11.0),
    ("rslocator", "rs-q16-t2-a64", "rs-q16-t2-a64.json", "a_3428.json", 104, 88, 698, 39, 0, -15.4),
    ("rslocator", "rs-q16-t2-a64-mx", "rs-q16-t2-a64.json", "a_3495.json", 112, 88, 698, 39, 0, -21.4),
    ("rslocator", "rs-q32-t2-a96", "rs-q32-t2-a96.json", "a_3488.json", 146, 140, 1904, 37, 0, -4.1),
    ("rslocator", "rs-q32-t2-a96-mx", "rs-q32-t2-a96.json", "a_3519.json", 196, 140, 1904, 37, 0, -28.6),
]
# Literature-reference rows of the wide intsqrt snapshots (user lit-munoz-coreas-thapliyal).
LIT_REFERENCE = {"isqrt-n20-a80": 608, "isqrt-n20-a80-mx": 608, "isqrt-n16-a64": 424, "isqrt-n16-a64-mx": 424}
LIT_RATIOS = {"isqrt-n20-a80": 5.53, "isqrt-n16-a64": 5.89}

# (tag, instance, key bytes, baseline file, snapshot file, declared workspace A,
#  our CCX, our depth, our gates, baseline CCX, baseline depth, baseline qubits, baseline gates,
#  simulation vectors in verify_aes_all.py, printed CCX percent, printed depth percent)
AES_BOARDS = [
    ("aes128_wide", "aes128-exact-wide-v1", 16, "a_1800.json", "lb_wide.json", 7644,
     10940, 82, 337812, 12440, 172, 8576, 371136, 12, -12.1, -52.3),
    ("aes128_narrow", "aes128-exact-narrow-v1", 16, "a_1799.json", "lb_narrow.json", 512,
     22280, 3220, 686000, 26496, 3673, 896, 749648, 12, -15.9, -12.3),
    ("aes192_wide", "aes192-exact-wide-v1", 24, "a_1802.json", "lb_aes192-exact-wide-v1.json", 8572,
     12284, 96, 383175, 13976, 196, 9664, 420010, 10, -12.1, -51.0),
    ("aes192_narrow", "aes192-exact-narrow-v1", 24, "a_1801.json", "lb_aes192-exact-narrow-v1.json", 512,
     27058, 2440, 783223, 31648, 4240, 960, 898368, 10, -14.5, -42.5),
    ("aes256_wide", "aes256-exact-wide-v1", 32, "a_1804.json", "lb_aes256-exact-wide-v1.json", 10284,
     15196, 112, 472845, 17304, 220, 11648, 517624, 10, -12.2, -49.1),
    ("aes256_narrow", "aes256-exact-narrow-v1", 32, "a_1803.json", "lb_aes256-exact-narrow-v1.json", 512,
     34282, 2828, 966757, 39376, 5408, 1024, 1115086, 10, -12.9, -47.7),
]
PAPER_TOTAL_SIM_UPDATES = 38_345_744
PAPER_BASELINE_CLEAN_CCX, PAPER_BASELINE_CLEAN_ANC = 46, 16
PAPER_BASELINE_GARBAGE_CCX, PAPER_BASELINE_GARBAGE_ANC = 32, 96
PAPER_OUR_CLEAN_CCX = 43                     # 9-ancilla compact and 71-ancilla parallel clean blocks
PAPER_OUR_GARBAGE_BLOCK = (84, 28, 28)       # (ancillas, garbage wires, CCX) of the wide garbage block

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Liberation Sans", "DejaVu Sans"],
    "mathtext.fontset": "custom",
    "mathtext.rm": "Liberation Sans",
    "mathtext.it": "Liberation Sans:italic",
    "mathtext.bf": "Liberation Sans:bold",
    "mathtext.cal": "Liberation Sans",
    "mathtext.sf": "Liberation Sans",
    "mathtext.tt": "DejaVu Sans",
    "mathtext.fallback": None,
    "font.size": 8.5,
    "axes.titlesize": 9,
    "axes.titlepad": 5,
    "axes.labelsize": 8.5,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "legend.fontsize": 8.5,
    "text.color": BLACK,
    "axes.edgecolor": BLACK,
    "axes.labelcolor": BLACK,
    "xtick.color": BLACK,
    "ytick.color": BLACK,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "xtick.major.size": 3,
    "ytick.major.size": 3,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.axisbelow": True,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
})


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"Receipt check failed: {message}")


def pct(new: int, old: int) -> float:
    return 100.0 * (new - old) / old


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ circuit metrics
def arith_metrics(path: Path) -> dict[str, int]:
    data = load(path)
    ops = data["ops"]
    return {
        "ancillas": data["ancillas"],
        "ops": len(ops),
        "toffoli": sum(1 for g in ops if g[0] == "CCX"),
        "mx": sum(1 for g in ops if g[0] == "MX"),
    }


def aes_metrics(path: Path, key_bytes: int) -> dict:
    """Expanded Toffoli count, Toffoli depth, expanded gate count and qubits of an aes-xor-v1 file."""
    data = load(path)
    require(data["format"] == "aes-xor-v1", f"{path.name}: format aes-xor-v1")
    workspace = data["ancillas"]
    blocks = data["blocks"]
    n_qubits = 8 * key_bytes + 256 + workspace
    level = [0] * n_qubits
    block_ccx = [sum(1 for g in b["ops"] if g[0] == "CCX") for b in blocks]
    toffoli = 0
    gates = 0
    for g in data["ops"]:
        op = g[0]
        if op == "X":
            gates += 1
        elif op == "CX":
            a, t = g[1], g[2]
            m = level[a] if level[a] >= level[t] else level[t]
            level[a] = level[t] = m
            gates += 1
        elif op in ("CALL", "UNCALL"):
            block = blocks[g[1]]
            wmap = g[2]
            seq = block["ops"] if op == "CALL" else reversed(block["ops"])
            for bg in seq:
                bop = bg[0]
                if bop == "CX":
                    a, t = wmap[bg[1]], wmap[bg[2]]
                    m = level[a] if level[a] >= level[t] else level[t]
                    level[a] = level[t] = m
                elif bop == "CCX":
                    a, b, t = wmap[bg[1]], wmap[bg[2]], wmap[bg[3]]
                    m = level[a]
                    if level[b] > m:
                        m = level[b]
                    if level[t] > m:
                        m = level[t]
                    m += 1
                    level[a] = level[b] = level[t] = m
                elif bop != "X":
                    raise SystemExit(f"{path.name}: unsupported block op {bop}")
            gates += len(block["ops"])
            toffoli += block_ccx[g[1]]
        else:
            raise SystemExit(f"{path.name}: unsupported or forbidden outer record {op}")
    return {
        "ancillas": workspace,
        "qubits": n_qubits,
        "toffoli": toffoli,
        "toffoli_depth": max(level),
        "gates": gates,
        "blocks": [(b["kind"], b["ancillas"], b.get("garbage", 0), c) for b, c in zip(blocks, block_ccx)],
    }


# ------------------------------------------------------------------ receipt checks
def check_sums(paths: list[Path]) -> None:
    sums = {}
    for line in SUMS_PATH.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1]] = parts[0]
    for path in paths:
        rel = path.relative_to(ROOT).as_posix()
        require(rel in sums, f"{rel} listed in SHA256SUMS")
        require(sha256_file(path) == sums[rel], f"{rel} matches SHA256SUMS")


def check_arithmetic() -> list[dict]:
    manifest = load(ARITH / "snapshots" / "snapshot_manifest.json")
    rows = []
    for suite, inst, cand_fn, inc_fn, inc_ccx, our_ccx, our_ops, our_anc, our_mx, printed_pct in ARITH_BOARDS:
        cand = arith_metrics(ARITH / "candidates" / cand_fn)
        require(cand["toffoli"] == our_ccx, f"{inst}: candidate CCX {cand['toffoli']} vs {our_ccx}")
        require(cand["ops"] == our_ops, f"{inst}: candidate op records {cand['ops']} vs {our_ops}")
        require(cand["ancillas"] == our_anc, f"{inst}: candidate ancillas {cand['ancillas']} vs {our_anc}")
        require(cand["mx"] == our_mx, f"{inst}: candidate MX records {cand['mx']} vs {our_mx}")

        inc = arith_metrics(ARITH / "incumbents" / inc_fn)
        require(inc["toffoli"] == inc_ccx, f"{inst}: incumbent {inc_fn} CCX {inc['toffoli']} vs {inc_ccx}")

        entry = manifest[inst]
        snap_path = ARITH / "snapshots" / f"lb_{suite}_{inst}.json"
        require(sha256_file(snap_path) == entry["sha256"], f"{inst}: snapshot digest matches manifest")
        require(entry["top_id"] == int(inc_fn[2:6]), f"{inst}: manifest top_id {entry['top_id']} is {inc_fn}")
        require(entry["top_score"]["toffoli"] == inc_ccx, f"{inst}: manifest top toffoli {entry['top_score']['toffoli']}")
        snap = load(snap_path)
        require(snap["instance"] == inst, f"{inst}: snapshot instance name")
        top = snap["best_per_user"][0]
        require(top["id"] == entry["top_id"] and top["score"]["toffoli"] == inc_ccx, f"{inst}: snapshot rank-1 row")
        if inst in LIT_REFERENCE:
            lit = [u for u in snap["best_per_user"] if u["user"] == "lit-munoz-coreas-thapliyal"]
            require(len(lit) == 1 and lit[0]["score"]["toffoli"] == LIT_REFERENCE[inst],
                    f"{inst}: literature-reference row {LIT_REFERENCE[inst]} CCX")
        if inst in LIT_RATIOS:
            require(abs(LIT_REFERENCE[inst] / our_ccx - LIT_RATIOS[inst]) < 0.005, f"{inst}: ratio {LIT_RATIOS[inst]}x")

        change = pct(our_ccx, inc_ccx)
        require(abs(change - printed_pct) < 0.05, f"{inst}: percent change {change:.2f} vs printed {printed_pct}")
        rows.append({"suite": suite, "instance": inst, "incumbent": inc_ccx, "ours": our_ccx, "pct": change})
    return rows


def check_aes() -> list[dict]:
    rows = []
    total_updates = 0
    for (tag, inst, kb, base_fn, lb_fn, workspace, our_ccx, our_depth, our_gates,
         base_ccx, base_depth, base_qubits, base_gates, vectors, printed_pct, printed_depth_pct) in AES_BOARDS:
        ours = aes_metrics(AES / "candidates" / f"{inst}.json", kb)
        require(ours["ancillas"] == workspace, f"{inst}: workspace {ours['ancillas']} vs {workspace}")
        require(ours["toffoli"] == our_ccx, f"{inst}: expanded CCX {ours['toffoli']} vs {our_ccx}")
        require(ours["toffoli_depth"] == our_depth, f"{inst}: Toffoli depth {ours['toffoli_depth']} vs {our_depth}")
        require(ours["gates"] == our_gates, f"{inst}: expanded gates {ours['gates']} vs {our_gates}")
        our_qubits = 8 * kb + 256 + workspace
        if "narrow" in inst:
            require(workspace == 512 and our_qubits == base_qubits, f"{inst}: narrow cap 512 and equal qubits")
        for kind, anc, garb, ccx in ours["blocks"]:
            if garb == 0:
                require(ccx == PAPER_OUR_CLEAN_CCX and anc in (9, 71), f"{inst}: clean {kind} block {anc} anc has {ccx} CCX")
            elif anc == PAPER_OUR_GARBAGE_BLOCK[0]:
                require((anc, garb, ccx) == PAPER_OUR_GARBAGE_BLOCK, f"{inst}: wide garbage block {(anc, garb, ccx)}")

        base = aes_metrics(AES / base_fn, kb)
        lb = load(AES / lb_fn)
        top = lb["best_per_user"][0]
        require(top["id"] == int(base_fn[2:6]), f"{lb_fn}: rank-1 id {top['id']} is {base_fn}")
        for field, value in (("toffoli", base_ccx), ("toffoli_depth", base_depth), ("qubits", base_qubits), ("gates", base_gates)):
            require(top["score"][field] == value, f"{lb_fn}: rank-1 {field} {top['score'][field]} vs {value}")
            require(base[field] == value, f"{base_fn}: recomputed {field} {base[field]} vs {value}")
        for kind, anc, garb, ccx in base["blocks"]:
            if garb == 0:
                require((anc, ccx) == (PAPER_BASELINE_CLEAN_ANC, PAPER_BASELINE_CLEAN_CCX), f"{base_fn}: clean block {(anc, ccx)}")
            elif "wide" in inst:
                require((anc, ccx) == (PAPER_BASELINE_GARBAGE_ANC, PAPER_BASELINE_GARBAGE_CCX), f"{base_fn}: garbage block {(anc, ccx)}")

        change = pct(our_ccx, base_ccx)
        depth_change = pct(our_depth, base_depth)
        require(abs(change - printed_pct) < 0.05, f"{inst}: CCX percent {change:.2f} vs printed {printed_pct}")
        require(abs(depth_change - printed_depth_pct) < 0.05, f"{inst}: depth percent {depth_change:.2f} vs printed {printed_depth_pct}")
        total_updates += vectors * our_gates
        rows.append({
            "instance": inst, "ours": our_ccx, "baseline": base_ccx, "pct": change,
            "our_depth": our_depth, "base_depth": base_depth, "depth_pct": depth_change,
            "our_qubits": our_qubits, "base_qubits": base_qubits, "blocks": ours["blocks"],
        })
    require(total_updates == PAPER_TOTAL_SIM_UPDATES, f"64-vector gate updates {total_updates:,} vs {PAPER_TOTAL_SIM_UPDATES:,}")
    return rows


# ------------------------------------------------------------------ drawing helpers
def add_axes_inches(fig, left: float, bottom: float, width: float, height: float):
    fig_w, fig_h = fig.get_size_inches()
    return fig.add_axes([left / fig_w, bottom / fig_h, width / fig_w, height / fig_h])


def add_grid(ax, axis: str = "x") -> None:
    ax.grid(axis=axis, linestyle="--", linewidth=0.5, color=GRID, alpha=0.35)


def save(fig, name: str, png: bool) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    pdf_path = OUT / f"{name}.pdf"
    fig.savefig(pdf_path, metadata={"CreationDate": None})
    print(f"Generated {pdf_path.relative_to(ROOT)}")
    if png:
        png_path = OUT / f"{name}.png"
        fig.savefig(png_path, dpi=300)
        print(f"Generated {png_path.relative_to(ROOT)}")
    plt.close(fig)


def paired_barh(ax, rows, old_key, new_key, label_fmt, bar_h=0.36, floor=0.0):
    """Two bars per row (incumbent above, this work below); `floor` is the left edge on log axes."""
    ys = list(range(len(rows)))
    ax.barh([y - bar_h / 2 for y in ys], [r[old_key] - floor for r in rows], left=floor, height=bar_h,
            color=SKY, edgecolor=BLACK, linewidth=0.5, zorder=3)
    ax.barh([y + bar_h / 2 for y in ys], [r[new_key] - floor for r in rows], left=floor, height=bar_h,
            color=BLUE, edgecolor=BLACK, linewidth=0.5, zorder=3)
    for y, r in zip(ys, rows):
        anchor = max(r[old_key], r[new_key])
        ax.text(anchor, y + bar_h * 0.15, "  " + label_fmt(r), ha="left", va="center", zorder=5)
    ax.set_yticks(ys)
    ax.set_yticklabels([r["instance"] for r in rows])
    ax.set_ylim(len(rows) - 0.4, -0.6)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)


# ------------------------------------------------------------------ Figure 1
def fig1_toffoli_reductions(arith: list[dict], aes: list[dict], png: bool) -> None:
    height = 3.20
    fig = plt.figure(figsize=(WIDTH, height))

    # (a) Twelve arithmetic boards.
    ax = add_axes_inches(fig, 1.15, 0.42, 2.05, 2.18)
    paired_barh(ax, arith, "incumbent", "ours", lambda r: f"{r['ours']} ({r['pct']:+.1f}%)")
    ax.set_xlim(0, 385)
    ax.set_xticks([0, 50, 100, 150, 200])
    ax.set_xlabel("Toffoli (CCX) count")
    ax.set_title("(a) intsqrt and rslocator, 12 boards")
    add_grid(ax)

    # (b) Six AES boards.
    ax = add_axes_inches(fig, 4.55, 0.42, 1.55, 2.18)
    aes_k = [{**r, "ours_k": r["ours"] / 1000.0, "base_k": r["baseline"] / 1000.0} for r in aes]
    paired_barh(ax, aes_k, "base_k", "ours_k", lambda r: f"{r['ours']:,} ({r['pct']:+.1f}%)", bar_h=0.34)
    ax.set_xlim(0, 88)
    ax.set_xticks([0, 10, 20, 30, 40])
    ax.set_xlabel("Toffoli (CCX) count, thousands")
    ax.set_title("(b) aes, 6 boards")
    add_grid(ax)
    fig.legend(handles=[Patch(facecolor=SKY, edgecolor=BLACK, linewidth=0.5, label="archived incumbent"),
                        Patch(facecolor=BLUE, edgecolor=BLACK, linewidth=0.5, label="this work")],
               loc="upper center", bbox_to_anchor=(0.54, 0.99), ncol=2, frameon=False,
               handlelength=1.2, handletextpad=0.5, columnspacing=1.5)
    save(fig, "fig1_toffoli_reductions", png)


# ------------------------------------------------------------------ Figure 2
def fig2_aes_depth_qubits(aes: list[dict], png: bool) -> None:
    height = 2.80
    fig = plt.figure(figsize=(WIDTH, height))

    # (a) Toffoli depth on a logarithmic axis.
    ax = add_axes_inches(fig, 1.42, 0.46, 1.70, 1.72)
    paired_barh(ax, aes, "base_depth", "our_depth", lambda r: f"{r['our_depth']:,} ({r['depth_pct']:+.1f}%)",
                bar_h=0.34, floor=10.0)
    ax.set_xscale("log")
    ax.set_xlim(10, 400_000)
    ax.set_xticks([10, 100, 1000, 10000])
    ax.set_xticklabels(["10", "100", "1,000", "10,000"])
    ax.minorticks_off()
    ax.set_xlabel("Toffoli depth (QArena rule)")
    ax.set_title("(a) Toffoli depth")
    add_grid(ax)

    # (b) Total qubits on a logarithmic axis; narrow boards are pinned at the 512-ancilla cap.
    ax = add_axes_inches(fig, 4.05, 0.46, 1.55, 1.72)

    def qubit_label(r):
        delta = r["our_qubits"] - r["base_qubits"]
        return f"{r['our_qubits']:,} ({delta:+,})" if delta else f"{r['our_qubits']:,} (equal, cap)"

    paired_barh(ax, aes, "base_qubits", "our_qubits", qubit_label, bar_h=0.34, floor=500.0)
    ax.set_yticklabels([])
    ax.set_xscale("log")
    ax.set_xlim(500, 700_000)
    ax.set_xticks([1000, 10000])
    ax.set_xticklabels(["1,000", "10,000"])
    ax.minorticks_off()
    ax.set_xlabel("Total qubits (k + 256 + A)")
    ax.set_title("(b) Qubits")
    add_grid(ax)
    fig.legend(handles=[Patch(facecolor=SKY, edgecolor=BLACK, linewidth=0.5, label="archived baseline"),
                        Patch(facecolor=BLUE, edgecolor=BLACK, linewidth=0.5, label="this work")],
               loc="upper center", bbox_to_anchor=(0.56, 0.99), ncol=2, frameon=False,
               handlelength=1.2, handletextpad=0.5, columnspacing=1.5)
    save(fig, "fig2_aes_depth_qubits", png)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the vector figures of paper/main.tex")
    parser.add_argument("--png", action="store_true", help="also write 300-DPI PNG previews")
    args = parser.parse_args()

    for family in ("Liberation Sans", "DejaVu Sans"):
        font_manager.findfont(family, fallback_to_default=False)  # raises ValueError if absent

    used = [ARITH / "snapshots" / "snapshot_manifest.json"]
    used += [ARITH / "candidates" / b[2] for b in ARITH_BOARDS]
    used += [ARITH / "incumbents" / b[3] for b in ARITH_BOARDS]
    used += [ARITH / "snapshots" / f"lb_{b[0]}_{b[1]}.json" for b in ARITH_BOARDS]
    used += [AES / "candidates" / f"{b[1]}.json" for b in AES_BOARDS]
    used += [AES / b[3] for b in AES_BOARDS] + [AES / b[4] for b in AES_BOARDS]
    check_sums(sorted(set(used)))

    arith = check_arithmetic()
    aes = check_aes()
    print("Receipt checks passed: 8 arithmetic candidates, 12 incumbents and 12 snapshots; "
          "6 AES candidates and 6 baselines recomputed (CCX, Toffoli depth, gates, qubits); "
          f"{PAPER_TOTAL_SIM_UPDATES:,} gate updates over 64 vectors")
    for r in aes:
        inventory = ", ".join(f"{k} anc={a} garb={g} ccx={c}" for k, a, g, c in r["blocks"])
        print(f"  {r['instance']}: blocks [{inventory}]")
    fig1_toffoli_reductions(arith, aes, args.png)
    fig2_aes_depth_qubits(aes, args.png)


if __name__ == "__main__":
    main()
