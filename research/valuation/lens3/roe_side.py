# -*- coding: utf-8 -*-
"""认购与认沽要用不同的财务筛选——因为赔付是非对称的。

为什么必须分开：
    平均收益是线性的，期权赔付是截断的：
        认购赔付 ∝ E[max(S_T/S_0 − 1, 0)]
        认沽赔付 ∝ E[max(1 − S_T/S_0, 0)]
    一只「平均会涨、但偶尔暴跌」的股票，认购赔付可能很差；
    而一只「平均会跌、但偶尔暴涨」的股票，认沽赔付也可能很差。
    用平均收益做筛选会同时误导两边。

ROE 分档的实测基础（roe_dir）：
    Q1（ROE 最低）上涨占比 38.2%，上涨时 +30.80%，下跌时 −17.42%
    Q5（ROE 最高）上涨占比 47.4%，上涨时 +19.19%，下跌时 −11.97%
    即低 ROE 弹性大，两个方向都放大。

本脚本计算：
    每个 ROE 档的认购期望赔付 E[(r)^+] 与认沽期望赔付 E[(−r)^+]
    并给出「给定方向，该选哪一档 ROE」
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    d = pd.read_csv(os.path.join(OUT, "backtest_panel.csv"),
                    usecols=["date", "code", "roe", "net_margin",
                             "ocf_sales", "pb", "fwd"])
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["roe", "fwd"]).copy()

    def q5(s):
        try:
            return pd.qcut(s, 5, labels=False, duplicates="drop")
        except Exception:  # noqa: BLE001
            return pd.Series(np.nan, index=s.index)

    d["q"] = d.groupby("date")["roe"].transform(q5)
    d = d[d.q.notna()].copy()

    # 注意：backtest_panel 的 fwd 已经是小数（0.0162 = 1.62%），不要再除 100
    r = d.fwd.astype(float)
    d["call_pay"] = r.clip(lower=0)          # 认购：只取正收益
    d["put_pay"] = (-r).clip(lower=0)        # 认沽：只取跌幅
    d["mean_ret"] = r

    print("=" * 96)
    print("ROE 分档：认购期望赔付 vs 认沽期望赔付")
    print("=" * 96)
    print(f"  {'档':5s}{'样本':>7s}{'ROE中位':>9s}{'平均收益':>10s}"
          f"{'认购赔付':>10s}{'认沽赔付':>10s}  偏向")
    t = d.groupby("q").agg(n=("fwd", "size"), roe=("roe", "median"),
                           mean=("mean_ret", "mean"),
                           callp=("call_pay", "mean"),
                           putp=("put_pay", "mean"))
    for idx, row in t.iterrows():
        bias = "认购" if row.callp > row.putp else "认沽"
        ratio = row.callp / row.putp if row.putp > 0 else np.nan
        print(f"  Q{int(idx)+1:<4d}{int(row.n):>7d}{row.roe:>8.1f}%"
              f"{row['mean']*100:>+9.2f}%{row.callp*100:>9.2f}%"
              f"{row.putp*100:>9.2f}%  {bias}占优 {ratio:.2f}x")

    print()
    print("=" * 96)
    print("给定方向，该选哪一档 ROE")
    print("=" * 96)
    best_call = t.callp.idxmax() + 1
    best_put = t.putp.idxmax() + 1
    print(f"  买认购：期望赔付最高的是 Q{int(best_call)}"
          f"（{t.loc[best_call-1,'callp']*100:.2f}%）")
    print(f"  买认沽：期望赔付最高的是 Q{int(best_put)}"
          f"（{t.loc[best_put-1,'putp']*100:.2f}%）")
    print()
    print("  各档的认购/认沽赔付比（>1 = 该档更适合买认购）：")
    for idx, row in t.iterrows():
        ratio = row.callp / row.putp if row.putp > 0 else np.nan
        bar = "█" * max(int(ratio * 10), 1)
        print(f"    Q{int(idx)+1}  {ratio:5.2f}x  {bar}")

    # 加入「剔除亏损股」的对照
    print()
    print("=" * 96)
    print("二、按财务健康度分组（更适合实操的粗筛）")
    print("=" * 96)
    groups = [
        ("高ROE(>15)", d[d.roe > 15]),
        ("ROE 0~15", d[(d.roe > 0) & (d.roe <= 15)]),
        ("ROE<0 但现金好", d[(d.roe < 0) & (d.ocf_sales > 0)]),
        ("ROE<0 且现金差", d[(d.roe < 0) & (d.ocf_sales <= 0)]),
        ("ROE<0 且净利率<0", d[(d.roe < 0) & (d.net_margin < 0)]),
    ]
    print(f"  {'组':18s}{'样本':>8s}{'平均':>9s}{'认购赔付':>10s}"
          f"{'认沽赔付':>10s}{'更适合':>8s}")
    for nm, s in groups:
        if len(s) < 500:
            continue
        cp, pp = s.call_pay.mean(), s.put_pay.mean()
        print(f"  {nm:18s}{len(s):>8d}{s.mean_ret.mean()*100:>+8.2f}%"
              f"{cp*100:>9.2f}%{pp*100:>9.2f}%"
              f"{'认购' if cp > pp else '认沽':>8s}")

    # 波动维度：弹性
    print()
    print("=" * 96)
    print("三、结论")
    print("=" * 96)
    print("  认购赔付 = E[max(涨幅,0)]，认沽赔付 = E[max(跌幅,0)]")
    print("  两者之比 = 该档股票「上涨尾部」相对「下跌尾部」的厚度。")
    print()
    print("  实操含义：")
    print("    买认购 → 选赔付比高的档（上涨尾部厚）")
    print("    买认沽 → 选认沽赔付绝对值高的档（下跌尾部厚）")
    print("  注意两者可能不是同一批股票，这正是认购与认沽要分开筛的原因。")


if __name__ == "__main__":
    main()
