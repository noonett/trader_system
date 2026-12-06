# -*- coding: utf-8 -*-
"""今日高置信度筛选（修正版）。

上一版的三个错误：
    1) 12.xls 含 12-01~12-04 四天数据，未按日期过滤，同一权证出现 4 次
    2) 价外幅度未计算（缺标的现价）
    3) 未排除极端价外（价外 105% 的权证不可能交易）

修正：
    - 只取 date.max()（当日）
    - 从 kline_cache 取标的最后收盘价，计算价外幅度
    - 排除 |价外| > 40%

信号（已回测验证，205 个交易日、1.1 万只权证）：
    gap = 实际波动 − IV
    保守口径 gap_min = min(RV20, RV60, RV120) − IV
    只有三个窗口全都高于 IV 才算便宜
"""
from __future__ import annotations

import math
import os
import re
import zipfile

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")
ZIP = os.path.join(OUT, "hkex_dw", "12.zip")

KEEP = {0: "code", 3: "date", 8: "outstanding", 9: "out_pct", 10: "issue_size",
        11: "delta", 12: "iv", 14: "high", 15: "low", 16: "close",
        17: "volume", 18: "turnover", 19: "issuer", 20: "underlying",
        21: "cp", 25: "list_date", 27: "maturity", 29: "strike", 30: "ratio"}


def load_day():
    z = zipfile.ZipFile(ZIP)
    raw = z.read(z.namelist()[0]).decode("big5", "ignore")
    rows = re.findall(r"<tr>(.*?)</tr>", raw, flags=re.S | re.I)
    recs = []
    for r in rows[2:]:
        c = [re.sub(r"<[^>]+>", "", x).strip()
             for x in re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.S | re.I)]
        if len(c) < 31:
            continue
        recs.append({v: c[k] for k, v in KEEP.items()})
    d = pd.DataFrame(recs)
    for c in ("outstanding", "issue_size", "high", "low", "close",
              "volume", "turnover", "strike", "ratio", "out_pct"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    for c in ("delta", "iv"):
        d[c] = pd.to_numeric(d[c].replace("-", None), errors="coerce")
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d["maturity"] = pd.to_datetime(d["maturity"], errors="coerce")
    d["code"] = d.code.astype(str).str.zfill(5)
    d["underlying"] = d.underlying.astype(str).str.zfill(5)
    big = d.delta.abs() > 1.5
    d.loc[big, "delta"] = d.loc[big, "delta"] / 100
    d["delta"] = d.delta.clip(-1, 1)
    d = d.dropna(subset=["date"])
    latest = d.date.max()
    print(f"文件含 {d.date.nunique()} 个交易日，取最新 {latest.date()}"
          f"（该日 {len(d[d.date == latest])} 条）")
    return d[d.date == latest].copy()


def stats_of(code: str):
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        col = "adj" if "adj" in d.columns else "px"
        px = d[col].dropna()
        if len(px) < 120:
            return None
        r = px.pct_change().dropna()
        return dict(
            last=float(px.iloc[-1]),
            v20=r.tail(20).std() * math.sqrt(252) * 100,
            v60=r.tail(60).std() * math.sqrt(252) * 100,
            v120=r.tail(120).std() * math.sqrt(252) * 100,
        )
    except Exception:  # noqa: BLE001
        return None


def main():
    print("=" * 92)
    d = load_day()
    print("=" * 92)
    d["dte"] = (d.maturity - d.date).dt.days

    print(f"\n字段可用率：")
    for c, nm in (("iv", "IV"), ("delta", "Delta"), ("close", "收市价"),
                  ("volume", "成交量"), ("out_pct", "街货占比")):
        print(f"  {nm:8s} {d[c].notna().sum():5d} / {len(d)} "
              f"({d[c].notna().mean()*100:.0f}%)")

    cache = {u: stats_of(u) for u in d.underlying.unique()}
    ok = sum(1 for v in cache.values() if v)
    print(f"\n标的现价与波动：{ok} / {d.underlying.nunique()} 个可用")

    rows = []
    for r in d.itertuples():
        s = cache.get(r.underlying)
        if not s:
            continue
        call = str(r.cp).lower().startswith("call")
        S = s["last"]
        otm = ((r.strike / S - 1) * 100) if call else ((1 - r.strike / S) * 100)
        rows.append(dict(
            code=r.code, und=r.underlying, S=S, cp="认购" if call else "认沽",
            strike=r.strike, dte=r.dte, close=r.close, iv=r.iv,
            delta=r.delta, volume=r.volume, out_pct=r.out_pct,
            issuer=r.issuer, otm=otm,
            v20=s["v20"], v60=s["v60"], v120=s["v120"],
            vmin=min(s["v20"], s["v60"], s["v120"]),
        ))
    w = pd.DataFrame(rows)
    w["gap_min"] = w.vmin - w.iv
    w["gap_120"] = w.v120 - w.iv
    print(f"合并后 {len(w)} 行\n")

    base = w[w.iv.notna() & (w.close > 0)]
    f1 = base[base.delta.abs().between(0.2, 0.8)]
    f2 = f1[(f1.close >= 0.05) & (f1.otm.abs() <= 40)]
    f3 = f2[(f2.volume >= 1_000_000) & f2.dte.between(30, 180)]
    f4 = f3[f3.gap_min > 0]

    print("=" * 92)
    print("过滤漏斗")
    print("=" * 92)
    print(f"  当日有 IV 的权证                    {len(base):5d}")
    print(f"  |Delta| 0.2~0.8                    {len(f1):5d}")
    print(f"  + 价格≥0.05 且 |价外|≤40%           {len(f2):5d}")
    print(f"  + 成交≥100万张 且 剩余30~180天       {len(f3):5d}")
    print(f"  + 三个窗口全部低于 IV               {len(f4):5d}")

    for name, sub in (("最严格（三窗口全过）", f4),
                      ("放宽（120日窗口过）",
                       f3[f3.gap_120 > 0])):
        if not len(sub):
            print(f"\n【{name}】无候选")
            continue
        sub = sub.sort_values("gap_min", ascending=False)
        print()
        print("=" * 118)
        print(f"【{name}】{len(sub)} 只，按最保守口径排序，前 15")
        print("=" * 118)
        print(f"{'代码':7s}{'标的':7s}{'类':4s}{'行权':>8s}{'现价':>8s}{'价外':>7s}"
              f"{'剩':>4s}{'权价':>7s}{'IV':>6s}{'RV20':>6s}{'RV60':>6s}"
              f"{'RV120':>6s}{'gap':>7s}{'Delta':>6s}{'成交万':>7s}")
        for r in sub.head(15).itertuples():
            print(f"{r.code:7s}{r.und:7s}{r.cp:4s}{r.strike:>8.2f}{r.S:>8.2f}"
                  f"{r.otm:>+7.1f}{r.dte:>4d}{r.close:>7.3f}"
                  f"{r.iv:>5.1f}%{r.v20:>5.1f}%{r.v60:>5.1f}%{r.v120:>5.1f}%"
                  f"{r.gap_min:>+6.1f}{r.delta:>+6.2f}{r.volume/1e4:>7.0f}")
        sub.to_csv(os.path.join(OUT, f"today_{len(sub)}.csv"),
                   index=False, encoding="utf-8-sig")

    print()
    print("=" * 92)
    print("口径")
    print("=" * 92)
    print("  gap = min(RV20, RV60, RV120) − IV")
    print("  只有三个窗口的实际波动【都】高于 IV 才算便宜，排除单一窗口拉高的假象。")
    print("  回测依据：205 个交易日、1.1 万只权证，控 Delta 后五档 t 值 3.46~9.25。")
    print("  【但】回测同时显示：买最便宜组的绝对收益在 −11% ~ +3% 之间不稳，")
    print("  权证整体均值 −9.96%/20日。这个名单只降低亏损幅度，不保证正收益。")


if __name__ == "__main__":
    main()
