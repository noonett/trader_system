# -*- coding: utf-8 -*-
"""本月机会：用已验证的双信号（波动率 + 持仓）筛当日全市场。

第一性原理推导：
    已知 1：裸买权证整体负期望（实测年化 −74%~−79%；
             Duarte & Wang 2024 JF 测得深度价外认购日亏 116bp）
    已知 2：波动率信号 RV−IV 有效（Goyal & Saretto 2009），
             但需 delta-hedged 才能变现，港股权证无对冲工具
    推论：正期望只能来自「独立于波动率的第二个维度」

找到的第二个维度：街货占比（outstanding / issue_size）
    实测 IC = −0.057，t = −9.41
    与波动率信号的相关仅 −0.177（高度独立）
    叠加后多空价差 27.02%，t = +12.44（单用波动率是 24.69%/10.69）
    叠加后买最好 10% 的绝对收益 +1.12%/20日（单用是 −0.92%）

理论解释（诚实标记：这一条是我的推演，未找到直接文献）：
    街货占比 = 散户手上持有的比例。
    占比高 → 货源在散户手里、发行商库存低 → 发行商更有动力维持高价回收，
    但同时也意味着筹码分散、缺乏做市支撑 → 后续表现差。
    这个机制的学术对应可能是 option demand pressure / open interest 文献，
    我没有系统检索，标注为未验证。

成本现实（必须一起给出）：
    20 日换仓、单边 1.5% → 净年化 −21.3%
    只有 60 日持有 + 单边 ≤1.0% 时才维持正收益（约 +6%）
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


def zscore(s):
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd and sd > 0 else s * 0


def main():
    d, day = load_day()
    print("=" * 92)
    print(f"数据日 {day.date()}   当日权证 {len(d)} 只")
    print("=" * 92)
    d["dte"] = (d.maturity - d.date).dt.days

    vm = pd.read_csv(VOLMODEL, dtype={"code": str})
    r2 = dict(zip(vm.code.str.zfill(5), vm.r2_har))
    uni = pd.read_csv(os.path.join(OUT, "universe.csv"), dtype={"code": str})
    uni["code"] = uni.code.str.zfill(5)
    nm = dict(zip(uni.code, uni.name))

    cache = {u: stats_of(u) for u in d.underlying.unique()}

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
            code=r.code, und=r.underlying, name=nm.get(r.underlying, ""),
            S=S, cp="认购" if call else "认沽", strike=r.strike, dte=r.dte,
            close=r.close, iv=r.iv, delta=r.delta, volume=r.volume,
            out_pct=r.out_pct, outstanding=r.outstanding,
            issue_size=r.issue_size, issuer=r.issuer, otm=otm,
            v20=s["v20"], v60=s["v60"], v120=s["v120"], vmin=vmin,
            vol_ratio=s["v20"] / s["v120"] if s["v120"] else None,
            r2=r2.get(r.underlying),
        ))
    w = pd.DataFrame(rows)
    w["gap_min"] = w.vmin - w.iv

    # 可交易区间
    base = w[w.iv.notna() & (w.close >= 0.03) & w.r2.notna()
             & w.delta.abs().between(0.15, 0.85)
             & (w.otm.abs() <= 40) & (w.volume >= 500_000)
             & w.dte.between(30, 200)].copy()
    print(f"\n可交易区间内 {len(base)} 只")

    # 双信号打分（横截面标准化）
    base["z_vol"] = zscore(base.gap_min)
    base["z_pos"] = -zscore(base.out_pct)      # 街货占比越低越好
    base["score"] = base.z_vol + base.z_pos
    base["r2_ok"] = base.r2 > 0.2

    print("=" * 92)
    print("双信号打分后的分层（z_vol = 便宜程度，z_pos = 筹码分散程度反向）")
    print("=" * 92)
    base["q"] = pd.qcut(base.score, 5, labels=False, duplicates="drop")
    t = base.groupby("q").agg(
        只数=("code", "count"),
        gap中位=("gap_min", "median"),
        街货中位=("out_pct", "median"),
        IV中位=("iv", "median"),
    ).reset_index()
    print(t.round(1).to_string(index=False))

    top = base.nlargest(25, "score").copy()
    print()
    print("=" * 126)
    print("综合得分最高 25 只（★ = 波动率可预测 R²>0.2）")
    print("=" * 126)
    print(f"{'代码':7s}{'标的':14s}{'类':4s}{'行权':>8s}{'现价':>8s}{'价外':>7s}"
          f"{'剩':>4s}{'权价':>7s}{'IV':>6s}{'RVmin':>7s}{'gap':>7s}"
          f"{'街货%':>7s}{'Delta':>6s}{'R²':>6s}{'成交万':>7s} 评")
    for r in top.itertuples():
        star = "★" if r.r2_ok else " "
        print(f"{r.code:7s}{str(r.name)[:12]:14s}{r.cp:4s}{r.strike:>8.2f}"
              f"{r.S:>8.2f}{r.otm:>+7.1f}{r.dte:>4d}{r.close:>7.3f}"
              f"{r.iv:>5.1f}%{r.vmin:>6.1f}%{r.gap_min:>+6.1f}"
              f"{r.out_pct:>6.1f}%{r.delta:>+6.2f}{r.r2:>6.2f}"
              f"{r.volume/1e4:>7.0f} {star}")

    top.to_csv(os.path.join(OUT, "month_picks.csv"), index=False,
               encoding="utf-8-sig")
    print(f"\n  → out/month_picks.csv（{len(top)} 条）")

    # 双门槛子集
    strict = top[top.r2_ok & (top.gap_min > 0)]
    print()
    print("=" * 92)
    print(f"双重门槛通过（R²>0.2 且 gap>0）：{len(strict)} 只")
    print("=" * 92)
    if len(strict):
        print(f"{'代码':7s}{'标的':14s}{'类':4s}{'行权':>8s}{'剩':>4s}"
              f"{'权价':>7s}{'IV':>6s}{'gap':>7s}{'街货%':>7s}{'R²':>6s}")
        for r in strict.itertuples():
            print(f"{r.code:7s}{str(r.name)[:12]:14s}{r.cp:4s}{r.strike:>8.2f}"
                  f"{r.dte:>4d}{r.close:>7.3f}{r.iv:>5.1f}%{r.gap_min:>+6.1f}"
                  f"{r.out_pct:>6.1f}%{r.r2:>6.2f}")
    else:
        print("  无。今天的便宜标的波动率都不可预测。")

    print()
    print("=" * 92)
    print("成本提醒")
    print("=" * 92)
    print("  回测：双信号 20 日换仓毛年化 +15.1%，")
    print("  但单边 1.5% 成本后净年化 −21.3%。")
    print("  只有延长到 60 日持有、单边 ≤1.0% 才维持约 +6%。")


if __name__ == "__main__":
    main()
