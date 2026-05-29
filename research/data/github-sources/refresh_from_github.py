#!/usr/bin/env python3
"""Refresh COT + GitHub datasets. Uses CFTC direct when curl works."""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CFTC_DIR = ROOT / "data" / "cftc" / "disaggregated-futures-only"
MIRROR = ROOT / "data" / "github-mirror" / "datasets"
DATASETS_MIRROR = ROOT / "data" / "datasets-mirror"

CFTC_ZIP = "https://www.cftc.gov/files/dea/history/fut_disagg_txt_2026.zip"

URLS = {
    "vix-daily.csv": "https://raw.githubusercontent.com/datasets/finance-vix/main/data/vix-daily.csv",
    "gold-prices-monthly.csv": "https://raw.githubusercontent.com/datasets/gold-prices/main/data/monthly.csv",
    "sp500-monthly.csv": "https://raw.githubusercontent.com/datasets/s-and-p-500/main/data/data.csv",
    "us10y-monthly.csv": "https://raw.githubusercontent.com/datasets/bond-yields-us-10y/main/data/monthly.csv",
}


def curl(url: str, dest: Path) -> None:
    cmd = ["curl", "-sL", "-A", "Mozilla/5.0", "-o", str(dest), url]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"curl failed: {url}\n{r.stderr}")
    if dest.stat().st_size < 100:
        raise RuntimeError(f"download too small: {dest}")


def fetch_cftc_2026() -> None:
    CFTC_DIR.mkdir(parents=True, exist_ok=True)
    zpath = CFTC_DIR / "fut_disagg_txt_2026.zip"
    print(f"fetch CFTC 2026 -> {zpath}")
    curl(CFTC_ZIP, zpath)
    with zipfile.ZipFile(zpath) as zf:
        with zf.open("f_year.txt") as src, open(CFTC_DIR / "f_year_2026.txt", "wb") as dst:
            shutil.copyfileobj(src, dst)
    print(f"  -> {CFTC_DIR / 'f_year_2026.txt'}")


def extract_cot(code: str, out: Path) -> None:
  py = ROOT / "analysis" / "scripts" / "extract_cot_disagg.py"
  mjs = ROOT / "analysis" / "scripts" / "extract_cot_disagg.mjs"
  if shutil.which("python") or shutil.which("python3"):
      exe = "python3" if shutil.which("python3") else "python"
      subprocess.check_call([exe, str(py), "--code", code, "--out", str(out)])
  elif shutil.which("node"):
      subprocess.check_call(["node", str(mjs), "--code", code, "--out", str(out)])
  else:
      raise RuntimeError("need python or node to extract COT")


def main() -> int:
    try:
        fetch_cftc_2026()
    except Exception as e:
        print(f"CFTC fetch skipped: {e}")

    MIRROR.mkdir(parents=True, exist_ok=True)
    for name, url in URLS.items():
        dest = MIRROR / name
        print(f"fetch {name} ...")
        curl(url, dest)
        print(f"  -> {dest} ({dest.stat().st_size} bytes)")

    DATASETS_MIRROR.mkdir(parents=True, exist_ok=True)
    mapping = {
        "vix-daily.csv": "vix-daily.csv",
        "gold-prices-monthly.csv": "gold-prices-monthly.csv",
        "sp500-monthly.csv": "sp500.csv",
        "us10y-monthly.csv": "us10y-monthly.csv",
    }
    for src_name, dst_name in mapping.items():
        shutil.copy2(MIRROR / src_name, DATASETS_MIRROR / dst_name)

    out = ROOT / "analysis" / "gold_cot_disagg_2024_2026.csv"
    print("extract gold COT 088691 ...")
    extract_cot("088691", out)
    print(f"  -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
