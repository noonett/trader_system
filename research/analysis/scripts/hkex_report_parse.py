#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parse HKEX Daily Market Report (dqecYYMMDD.htm, Big5 <pre> text) -> per-strike option rows."""
import argparse, json, os, re
from collections import defaultdict

ROW_RE = re.compile(r"(認購|認沽)\s+(\d{2})\s*年\s*(\d{2})\s*月\s*(\d{2})\s*日\s+([\d.,]+)\s+")
SEC_RE = re.compile(r'<A NAME="([A-Z0-9]+)">')
HEAD_RE = re.compile(r"([A-Z0-9]{2,5})\s*-\s*(\S+?)\s+收市價\s+港元\$\s*([\d.,]+)")

def to_num(tok):
    if tok is None: return None
    tok = tok.strip()
    if tok in ("-", "--", "#", "N/A", ""): return None
    tok = tok.replace(",", "")
    try: return float(tok)
    except ValueError: return None

def parse(text):
    marks = [(m.group(1), m.start()) for m in SEC_RE.finditer(text)]
    out = {}
    for i, (code, start) in enumerate(marks):
        end = marks[i+1][1] if i+1 < len(marks) else len(text)
        body = text[start:end]
        head = HEAD_RE.search(body)
        if not head: continue
        rows = []
        matches = list(ROW_RE.finditer(body))
        for j, m in enumerate(matches):
            typ = m.group(1)
            exp = "20%s-%s-%s" % (m.group(2), m.group(3), m.group(4))
            strike = to_num(m.group(5))
            tail_end = matches[j+1].start() if j+1 < len(matches) else len(body)
            tail = re.split(r"認購總計|認沽總計|<A NAME=", body[m.end():tail_end])[0]
            toks = [t for t in re.split(r"\s+", tail.strip()) if t]
            if len(toks) < 9: continue
            rows.append({"type": "call" if typ == "認購" else "put", "expiry": exp, "strike": strike,
                         "settle": to_num(toks[3]), "settle_chg": to_num(toks[4]), "iv": to_num(toks[5]),
                         "volume": to_num(toks[6]), "oi": to_num(toks[7]), "oi_chg": to_num(toks[8])})
        out[head.group(1)] = {"name": head.group(2), "spot": to_num(head.group(3)), "rows": rows}
    return out

def summarise(cls, d, top=10):
    rows = d["rows"]
    if not rows: return "%s: no per-strike rows" % cls
    exps = sorted({r["expiry"] for r in rows})
    out = ["%s %s spot=%s expiries=%s" % (cls, d["name"], d["spot"], exps)]
    for exp in exps:
        sub = [r for r in rows if r["expiry"] == exp]
        co = sum(r["oi"] or 0 for r in sub if r["type"] == "call")
        po = sum(r["oi"] or 0 for r in sub if r["type"] == "put")
        vols = sum(r["volume"] or 0 for r in sub)
        out.append("  %s strikes=%d CallOI=%.0f PutOI=%.0f Vol=%.0f" % (exp, len({r['strike'] for r in sub}), co, po, vols))
        byk = defaultdict(lambda: [0, 0])
        for r in sub: byk[r["strike"]][0 if r["type"] == "call" else 1] += r["oi"] or 0
        for k, (c, p) in sorted(byk.items(), key=lambda kv: kv[1][0]+kv[1][1], reverse=True)[:top]:
            out.append("    K=%8s CallOI=%8.0f PutOI=%8.0f" % (k, c, p))
    return "\n".join(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html"); ap.add_argument("--class", dest="cls", action="append")
    ap.add_argument("--list", action="store_true"); ap.add_argument("--json"); ap.add_argument("--csv-dir")
    a = ap.parse_args()
    text = open(a.html, "rb").read().decode("big5", errors="replace")
    data = parse(text)
    if a.list:
        for k in sorted(data): print("%s\t%s\t%s\t%d" % (k, data[k]["name"], data[k]["spot"], len(data[k]["rows"])))
        return
    targets = a.cls or sorted(data)
    for cls in targets:
        print(summarise(cls, data[cls]) if cls in data else "%s: NOT FOUND" % cls); print()
    if a.json:
        json.dump({k: data[k] for k in targets if k in data}, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("JSON -> %s" % a.json)
    if a.csv_dir:
        os.makedirs(a.csv_dir, exist_ok=True)
        stem = os.path.basename(a.html).replace(".html", "")
        for cls in targets:
            if cls not in data: continue
            p = os.path.join(a.csv_dir, "hkex_%s_%s.csv" % (cls, stem))
            with open(p, "w", encoding="utf-8") as f:
                f.write("class,type,expiry,strike,settle,settle_chg,iv,volume,oi,oi_chg\n")
                for r in sorted(data[cls]["rows"], key=lambda x: (x["expiry"], x["strike"], x["type"])):
                    f.write("%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n" % (cls, r["type"], r["expiry"], r["strike"], r["settle"], r["settle_chg"], r["iv"], r["volume"], r["oi"], r["oi_chg"]))
            print("CSV -> %s" % p)

if __name__ == "__main__":
    main()