#!/usr/bin/env python3
"""Extract one CFTC Disaggregated Futures Only commodity to weekly CSV."""

import argparse
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "cftc" / "disaggregated-futures-only"

COLS_OUT = [
    "date",
    "Open_Interest_All",
    "Prod_Merc_Positions_Long_All",
    "Prod_Merc_Positions_Short_All",
    "Swap_Positions_Long_All",
    "Swap__Positions_Short_All",
    "Swap__Positions_Spread_All",
    "M_Money_Positions_Long_All",
    "M_Money_Positions_Short_All",
    "M_Money_Positions_Spread_All",
    "Other_Rept_Positions_Long_All",
    "Other_Rept_Positions_Short_All",
    "Other_Rept_Positions_Spread_All",
    "NonRept_Positions_Long_All",
    "NonRept_Positions_Short_All",
    "Traders_Tot_All",
]

FIELD_NAMES = [c for c in COLS_OUT if c != "date"]


def split_csv_line(line: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    in_q = False
    for ch in line:
        if ch == '"':
            in_q = not in_q
            continue
        if ch == "," and not in_q:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return parts


def header_index(header_line: str) -> dict[str, int]:
    cols = split_csv_line(header_line)
    return {name: i for i, name in enumerate(cols)}


def to_int(s: str) -> int:
    s = s.replace(" ", "").strip()
    if not s or s == ".":
        return 0
    return int(float(s))


def parse_row(parts: list[str], code: str, idx: dict[str, int]):
    if len(parts) < 22 or parts[idx["CFTC_Contract_Market_Code"]] != code:
        return None
    row = {"date": parts[idx["Report_Date_as_YYYY-MM-DD"]]}
    for name in FIELD_NAMES:
        row[name] = to_int(parts[idx[name]])
    return row


def extract(code: str, years=(2024, 2025, 2026)):
    dedup: dict[str, dict] = {}
    for y in years:
        path = DATA_DIR / f"f_year_{y}.txt"
        with open(path, encoding="utf-8", errors="replace") as f:
            idx = header_index(f.readline())
            for line in f:
                parts = split_csv_line(line)
                r = parse_row(parts, code, idx)
                if r:
                    dedup[r["date"]] = r
    return [dedup[k] for k in sorted(dedup)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, help="CFTC contract code e.g. 088691")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    rows = extract(args.code)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS_OUT)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(f"Wrote {len(rows)} weeks → {out}")
    if rows:
        last = rows[-1]
        print(f"Latest: {last['date']}, OI={last['Open_Interest_All']}")


if __name__ == "__main__":
    main()
