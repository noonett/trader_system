# -*- coding: utf-8 -*-
"""最终版高置信度筛选：同时要求「便宜」与「波动可预测」。

为什么必须加第二道门：
    前一步筛出的候选全是华虹、中芯这类高波动半导体的认购。
    它们的 gap 大，是因为近期波动（RV20 120%）远高于长期（RV120 96%）——
    这是「波动率正在上升」的特征。
    而我的波动率预测模型在这两只上 R² 只有 0.085 / 0.157，属不可用级别。
    也就是说：我无法判断这个高波动会持续还是会回落。
    若回落，IV 77% 反而是贵的。

所以最终门槛是双重的：
    ① 价格便宜：min(RV20,RV60,RV120) > IV
    ② 波动可预测：该标的的 HAR 样本外 R² > 0.2
    两者同时满足，才叫高置信度。

另外加入「波动率稳定性」检查：
    RV20 与 RV120 的比值若 > 1.5，说明波动在剧烈变化，均值回复方向不明。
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
VOLMODEL = os.path.join(OUT, "vol_model_v2.csv")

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
    # 只取最新一天
    return d[d.date == d.date.max()].copy(), d.date.max()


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
        return dict(last=float(px.iloc[-1]),
                    v20=r.tail(20).std() * math.sqrt(252) * 100,
                    v60=r.tail(60).std() * math.sqrt(252) * 100,
                    v120=r.tail(120).std() * math.sqrt(252) * 100)
    except Exception:  # noqa: BLE001
        return None


def main():
    global d
    d, day = load_day()
    print("=" * 90)
    print(f"数据日 {day.date()}   当日权证 {len(d)} 只")
    print("=" * 90)
    d["dte"] = (d.maturity - d.date).dt.days

    # 波动可预测性
    vm = pd.read_csv(VOLMODEL, dtype={"code": str})
    r2 = dict(zip(vm.code.str.zfill(5), vm.r2_har))
    print(f"\n波动率预测模型可用标的 {len(r2)} 个（样本外 R²）")

    cache = {u: stats_of(u) for u in d.underlying.unique()}
    for u in d.underlying.unique():
        cache[u] = cache[u]
    print(f"标的价格/波动可算 {sum(1 for v in cache.values() if v)} / "
          f"{d.underlying.nunique()}")

    rows = []
    for r in d.itertuples():
        s = cache.get(r.underlying)
        if not s:
            continue
        call = str(r.cp).lower().startswith("call")
        S = s["last"]
        otm = ((r.strike / S - 1) * 100) if call else ((1 - r.strike / S) * 100)
        vmin = min(s["v20"], s["v60"], s["v120"])
        rows.append(dict(
            code=r.code, und=r.underlying, S=S, cp="认购" if call else "认沽",
            strike=r.strike, dte=r.dte, close=r.close, iv=r.iv,
            delta=r.delta, volume=r.volume, out_pct=r.out_pct,
            issuer=r.issuer, otm=otm,
            v20=s["v20"], v60=s["v60"], v120=s["v120"], vmin=vmin,
            vol_ratio=s["v20"] / s["v120"] if s["v120"] else None,
            r2=r2.get(r.underlying),
        ))
    w = pd.DataFrame(rows)
    w["gap_min"] = w.vmin - w.iv
    print(f"合并 {len(w)} 行\n")

    base = w[w.iv.notna() & (w.close > 0) & (w.r2.notna())]
    a = base[base.delta.abs().between(0.2, 0.8)]
    b = a[(a.close >= 0.05) & (a.otm.abs() <= 40)]
    c = b[(b.volume >= 1_000_000) & b.dte.between(30, 180)]
    e = c[c.gap_min > 0]
    f = e[e.r2 > 0.2]                                  # 波动可预测
    g2 = f[f.vol_ratio.between(0.6, 1.5)]              # 波动未剧烈变化

    print("=" * 90)
    print("双重门槛过滤漏斗")
    print("=" * 90)
    print(f"  有 IV 且有波动预测数据              {len(base):5d}")
    print(f"  |Delta| 0.2~0.8                    {len(a):5d}")
    print(f"  + 价≥0.05 且 |价外|≤40%             {len(b):5d}")
    print(f"  + 成交≥100万 且 30~180天            {len(c):5d}")
    print(f"  + 三窗口全低于 IV（价格便宜）        {len(e):5d}")
    print(f"  + 该标的波动率预测 R² > 0.2         {len(f):5d}   ← 第一道硬门槛")
    print(f"  + RV20/RV120 在 0.6~1.5（波动稳定）  {len(g2):5d}   ← 第二道硬门槛")

    for name, sub in (("【最终】双重门槛", g2),
                      ("仅价格便宜", e)):
        if not len(sub):
            print(f"\n{name}：无候选")
            continue
        sub = sub.sort_values("gap_min", ascending=False)
        print()
        print("=" * 118)
        print(f"{name}：{len(sub)} 只")
        print("=" * 118)
        print(f"{'代码':7s}{'标的':7s}{'类':4s}{'行权':>8s}{'现价':>8s}{'价外':>7s}"
              f"{'剩':>4s}{'权价':>7s}{'IV':>6s}{'RVmin':>7s}{'gap':>7s}"
              f"{'Delta':>6s}{'R²':>6s}{'波动比':>6s}{'成交万':>7s}")
        for r in sub.head(20).itertuples():
            rr = f"{r.r2:.2f}" if pd.notna(r.r2) else "—"
            vr = f"{r.vol_ratio:.2f}" if pd.notna(r.vol_ratio) else "—"
            print(f"{r.code:7s}{r.und:7s}{r.cp:4s}{r.strike:>8.2f}{r.S:>8.2f}"
                  f"{r.otm:>+7.1f}{r.dte:>4d}{r.close:>7.3f}"
                  f"{r.iv:>5.1f}%{r.vmin:>6.1f}%{r.gap_min:>+6.1f}"
                  f"{r.delta:>+6.2f}{rr:>6s}{vr:>6s}{r.volume/1e4:>7.0f}")
        if name.startswith("【最终】"):
            sub.to_csv(os.path.join(OUT, "final_high_conf.csv"), index=False,
                       encoding="utf-8-sig")
            print(f"\n  → out/final_high_conf.csv（{len(sub)} 条）")

    # 被排除的高 R² 缺失标的，说明原因
    if len(e) and not len(f):
        print()
        print("=" * 90)
        print("价格便宜但因波动不可预测而被排除的标的")
        print("=" * 90)
        t = e.groupby("und").agg(权证数=("code", "count"),
                                 gap中位=("gap_min", "median"),
                                 R2=("r2", "first"),
                                 波动比=("vol_ratio", "first")
                                 ).reset_index().sort_values("gap中位",
                                                             ascending=False)
        print(t.round(2).to_string(index=False))
        print(f"\n  这些标的「看起来便宜」是因为近期波动高，但我的模型无法判断")
        print(f"  这个高波动会持续还是回落。R² 低于 0.2 意味着预测基本无效。")

    print()
    print("=" * 90)
    print("说明")
    print("=" * 90)
    print("  第一道门（价格便宜）来自回测：控 Delta 后五档 t 值 3.46~9.25。")
    print("  第二道门（波动可预测）来自 HAR 模型样本外检验：R² > 0.2 才可用。")
    print("  两道门同时通过，才认为「便宜」不是测量误差。")


if __name__ == "__main__":
    main()
