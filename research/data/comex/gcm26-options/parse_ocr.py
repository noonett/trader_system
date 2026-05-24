#!/usr/bin/env python3
"""Parse OCR'd Barchart GCM26 Volatility & Greeks PDF into a CSV.

Columns: Strike, Type, Latest, IV, Delta, Gamma, Theta, Vega, IV_Skew, Last_Trade
"""

import csv
import glob
import re
import sys

# Match a data row. The OCR output uses varying whitespace; columns are:
# Strike  Type  Latest  IV%  Delta  Gamma  Theta  Vega  IV_Skew%  Date  Icon
# Examples:
# 4,500.00          Call         44.20s        15.49%         0.4892          0.0028          7.7960          1.7989         -22.14%         05/22/26      i
# 7,825.00          Put          +3,301.80s    0.00%         -0.9998          0.0000          0.7875          0.0000          22.14%         05/22/26      i
#
# OCR quirks:
#  - leading + on Latest is a render artifact ("price up triangle" rasterized to +)
#  - some IV columns may show "0,00%" (comma instead of dot) — normalize
#  - some final icon chars are noisy ("E", "t", "Ey", "f", "'")
#  - "0,0000" comma decimal — normalize

NUM = r"[+-]?[\d,]+\.?\d*"
PCT = r"[+-]?[\d,]+\.?\d*%"
ROW_RE = re.compile(
    r"^\s*"
    r"(?P<strike>[\d,]+\.\d{2})"
    r"\s+(?P<typ>Call|Put)"
    r"\s+[+]?(?P<latest>[\d,]+\.\d+)s?"
    r"\s+(?P<iv>[\d,]+\.?\d*[%])"
    r"\s+(?P<delta>[+-]?[\d,]+\.\d+)"
    r"\s+(?P<gamma>[+-]?[\d,]+\.\d+)"
    r"\s+(?P<theta>[+-]?[\d,]+\.\d+)"
    r"\s+(?P<vega>[+-]?[\d,]+\.\d+)"
    r"\s+(?P<ivskew>[+-]?[\d,]+\.?\d*[%])"
    r"\s+(?P<date>\d{2}/\d{2}/\d{2})",
    re.IGNORECASE,
)


def clean_num(s: str) -> str:
    """Clean OCR-tainted numbers: ',' decimal → '.' decimal; remove thousand commas in floats."""
    s = s.strip().replace("+", "")
    # If exactly one comma and no dot, treat as decimal separator
    if "," in s and "." not in s:
        # but it could be a thousands separator before integer
        # heuristic: number like "0,0000" -> "0.0000"
        if re.match(r"^-?\d{1,2},\d{3,5}$", s):
            s = s.replace(",", ".")
    # Otherwise remove all commas (thousand separators)
    s_no_comma = s.replace(",", "")
    return s_no_comma


def clean_pct(s: str) -> str:
    s = s.replace(",", ".").replace("%", "").strip().lstrip("+")
    return s


def main() -> None:
    pages = sorted(glob.glob("/tmp/pdf_extract/page-*.txt"))
    rows = []
    parse_failures = 0
    for path in pages:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = ROW_RE.search(line)
                if not m:
                    # try a more lenient version (ignore some OCR noise between columns)
                    continue
                d = m.groupdict()
                try:
                    strike = clean_num(d["strike"])
                    latest = clean_num(d["latest"])
                    iv = clean_pct(d["iv"])
                    delta = clean_num(d["delta"])
                    gamma = clean_num(d["gamma"])
                    theta = clean_num(d["theta"])
                    vega = clean_num(d["vega"])
                    ivskew = clean_pct(d["ivskew"])
                except Exception as e:
                    parse_failures += 1
                    continue
                rows.append({
                    "Strike": strike,
                    "Type": d["typ"].capitalize(),
                    "Latest": latest,
                    "IV_pct": iv,
                    "Delta": delta,
                    "Gamma": gamma,
                    "Theta": theta,
                    "Vega": vega,
                    "IV_Skew_pct": ivskew,
                    "Last_Trade": d["date"],
                    "Source_Page": path.rsplit("/", 1)[1].replace(".txt", ""),
                })
    out_path = "/tmp/pdf_extract/gcm26_vol_greeks.csv"
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["Strike", "Type", "Latest", "IV_pct", "Delta", "Gamma", "Theta", "Vega", "IV_Skew_pct", "Last_Trade", "Source_Page"],
        )
        w.writeheader()
        w.writerows(rows)
    print(f"Parsed rows: {len(rows)} (parse failures: {parse_failures})")
    print(f"Output: {out_path}")
    # Sanity: count Call/Put
    calls = sum(1 for r in rows if r["Type"] == "Call")
    puts = sum(1 for r in rows if r["Type"] == "Put")
    print(f"Calls={calls}  Puts={puts}")
    # Strike range
    strikes = sorted(set(float(r["Strike"]) for r in rows))
    print(f"Strike range: {strikes[0]} .. {strikes[-1]} (unique={len(strikes)})")


if __name__ == "__main__":
    main()
