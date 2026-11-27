#!/usr/bin/env python3
"""Verify exact inventory and SHA-256 integrity of arithmetic/MANIFEST.sha256."""
from __future__ import annotations
import hashlib, pathlib, sys

BASE = pathlib.Path(__file__).resolve().parent


def sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def collect_inventory() -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(BASE.rglob("*")):
        if not p.is_file():
            continue
        if "__pycache__" in p.parts or p.name == "MANIFEST.sha256" or p.suffix == ".pyc":
            continue
        out[p.relative_to(BASE).as_posix()] = sha256(p)
    return out


def main() -> int:
    write_mode = "--write" in sys.argv[1:]
    disk = collect_inventory()
    manifest_p = BASE / "MANIFEST.sha256"
    if write_mode:
        lines = [f"{disk[rel]}  {rel}" for rel in sorted(disk)]
        manifest_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"MANIFEST_WRITTEN: {len(lines)} entries")
        return 0
    if not manifest_p.exists():
        raise SystemExit("MANIFEST.sha256 missing; run with --write first")
    expected: dict[str, str] = {}
    for ln in manifest_p.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        h, rel = ln.split("  ", 1)
        expected[rel] = h
    if set(expected.keys()) != set(disk.keys()):
        missing = sorted(set(expected) - set(disk))
        extra = sorted(set(disk) - set(expected))
        raise SystemExit(f"MANIFEST inventory mismatch: missing={missing} extra={extra}")
    for rel, exp_h in sorted(expected.items()):
        if disk[rel] != exp_h:
            raise SystemExit(f"MANIFEST hash mismatch for {rel}: expected {exp_h}, got {disk[rel]}")
    print(f"CHECK_HASHES_OK: exact inventory {len(expected)}/{len(expected)} verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
