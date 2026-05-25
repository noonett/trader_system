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

FIELDS = {
    "Open_Interest_All": 7,
    "Prod_Merc_Positions_Long_All": 8,
    "Prod_Merc_Positions_Short_All": 9,
    "Swap_Positions_Long_All": 10,
    "Swap__Positions_Short_All": 11,
    "Swap__Positions_Spread_All": 12,
    "M_Money_Positions_Long_All": 13,
    "M_Money_Positions_Short_All": 14,
    "M_Money_Positions_Spread_All": 15,
    "Other_Rept_Positions_Long_All": 16,
    "Other_Rept_Positions_Short_All": 17,
    "Other_Rept_Positions_Spread_All": 18,
    "NonRept_Positions_Long_All": 20,
    "NonRept_Positions_Short_All": 21,
    "Traders_Tot_All": 114,
}


def parse_row(line: str, code: str):
    if f",{code}," not in line and f',{code},' not in line:
        return None
    # CFTC code column index 3
    parts = []
    cur = []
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
    if len(parts) < 22:
        return None
    if parts[3] != code:
        return None
    row = {"date": parts[2]}

    def to_int(s: str) -> int:
        s = s.replace(" ", "").strip()
        if not s or s == ".":
            return 0
        return int(float(s))

    for name, idx in FIELDS.items():
        row[name] = to_int(parts[idx])
    return row


def extract(code: str, years=(2024, 2025, 2026)):
    rows = []
    for y in years:
        path = DATA_DIR / f"f_year_{y}.txt"
        with open(path, encoding="utf-8", errors="replace") as f:
            header = f.readline()
            for line in f:
                r = parse_row(line, code)
                if r:
                    rows.append(r)
    rows.sort(key=lambda r: r["date"])
    # dedupe by date
    dedup = {}
    for r in rows:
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


if __name__ == "__main__":
    main()
