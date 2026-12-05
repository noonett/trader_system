# -*- coding: utf-8 -*-
"""Generic markdown splitter: any table longer than MAXROWS is broken into
multiple tables (header repeated), and the document is cut into sequential
chunks that Feishu will accept.

Usage: python split_md.py <input.md> <outdir> [maxrows]
"""
from __future__ import annotations

import os
import sys

MAXROWS = int(sys.argv[3]) if len(sys.argv) > 3 else 26


def is_table_row(s: str) -> bool:
    return s.startswith("|") and s.rstrip().endswith("|")


def main():
    src, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    for f in os.listdir(outdir):
        if f.endswith(".md"):
            os.remove(os.path.join(outdir, f))

    with open(src, encoding="utf-8") as f:
        lines = f.read().split("\n")

    blocks = []          # list of list-of-lines, each block self-contained
    cur = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if is_table_row(ln) and i + 1 < len(lines) and set(lines[i + 1].replace("|", "").strip()) <= set("-: "):
            hdr, sep = ln, lines[i + 1]
            body = []
            j = i + 2
            while j < len(lines) and is_table_row(lines[j]):
                body.append(lines[j])
                j += 1
            for k in range(0, max(1, len(body)), MAXROWS):
                if cur:
                    blocks.append(cur)
                    cur = []
                blk = []
                if k > 0:
                    blk.append(f"*（接上表）*")
                    blk.append("")
                blk += [hdr, sep] + body[k:k + MAXROWS]
                blk.append("")
                blocks.append(blk)
            i = j
            continue
        cur.append(ln)
        i += 1
    if cur:
        blocks.append(cur)

    # merge consecutive non-table blocks
    merged = []
    for b in blocks:
        if merged and not any(is_table_row(x) for x in b) and not any(is_table_row(x) for x in merged[-1]):
            merged[-1] += b
        else:
            merged.append(b)

    n = 0
    for b in merged:
        text = "\n".join(b).strip("\n")
        if not text.strip():
            continue
        n += 1
        p = os.path.join(outdir, f"c{n:02d}.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(f"wrote {n} chunks -> {outdir}")


if __name__ == "__main__":
    main()
