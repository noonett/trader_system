#!/usr/bin/env python3
"""Refresh analysis data from GitHub raw (no CFTC direct required)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIRROR = ROOT / "data" / "github-mirror" / "datasets"
MIRROR.mkdir(parents=True, exist_ok=True)

URLS = {
    "vix-daily.csv": "https://raw.githubusercontent.com/datasets/finance-vix/main/data/vix-daily.csv",
    "gold-prices-monthly.csv": "https://raw.githubusercontent.com/datasets/gold-prices/main/data/monthly.csv",
    "sp500-monthly.csv": "https://raw.githubusercontent.com/datasets/s-and-p-500/main/data/data.csv",
    "us10y-monthly.csv": "https://raw.githubusercontent.com/datasets/bond-yields-us-10y/main/data/monthly.csv",
}


def curl(url: str, dest: Path) -> None:
    r = subprocess.run(["curl", "-sL", "-o", str(dest), url], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"curl failed: {url}\n{r.stderr}")
    if dest.stat().st_size < 100:
        raise RuntimeError(f"download too small: {dest}")


def main() -> int:
    for name, url in URLS.items():
        dest = MIRROR / name
        print(f"fetch {name} ...")
        curl(url, dest)
        print(f"  -> {dest} ({dest.stat().st_size} bytes)")

    script = ROOT / "analysis" / "scripts" / "extract_cot_disagg.py"
    out = ROOT / "analysis" / "gold_cot_disagg_2024_2026.csv"
    if script.exists():
        print("extract gold COT 088691 ...")
        subprocess.check_call([sys.executable, str(script), "--code", "088691", "--out", str(out)])
        print(f"  -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
