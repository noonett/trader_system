"""从发行商成交记录直接测执行成本，并重算规则在成本后的表现。

数据来源
--------
港交所 DWRC 每日档案里的两对字段（原始 .xls 实为 big5 HTML 表）：

    第 5 列  Average Price per Warrants（买入权证平均价）
             = 发行商当日买入的均价 = 投资者**卖出**拿到的价（bid 侧）
    第 7 列  Average Price per Warrants（卖出权证平均价）
             = 发行商当日卖出的均价 = 投资者**买入**付出的价（ask 侧）

这是全项目唯一的执行成本直接证据 —— 不是估算，是发行商自己的成交记录。

必须承认的局限
--------------
这两个数是**当日均价**，不是同一时点的双边报价。所以 (sell_px − buy_px)
里混了当天标的的走势：标的上午跌、发行商先买后卖，价差就被人为放大；
标的上涨则相反，实测有 53% 的观测算出来是负价差。

因此单条记录的价差不能用。跨大量权证取中位数后，走势那一项会互相对冲，
剩下的部分才是可用的摩擦成本估计 —— 但它仍然是**上界**，因为对冲不完全。

三种口径一起报，避免只挑对我有利的那个：
    ① 发行商双边成交价差（中位）
    ② 当日振幅 (high − low) / vwap（上界更松）
    ③ 最小跳动 / 价格（机械下限）
"""
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from alpha.lens3 import dwcore
from alpha.lens3 import sample
from alpha.lens3 import stats as st

H = 20

def with_cost(df: pd.DataFrame, s: float) -> pd.Series:
    """净收益：入场价×(1+s/2)，出场价×(1−s/2)。s 为相对价差的绝对中位。"""
    entry = df.price * (1 + s / 2) if "price" in df.columns else df.vwap * (1 + s / 2)
    exit_ = (df.price * (1 + df.ret)) * (1 - s / 2) if "price" in df.columns \
        else (df.vwap * (1 + df.ret)) * (1 - s / 2)
    return exit_ / entry - 1




def main() -> int:
    # 这里直接用原始层，不用 sample.panel()，是**故意的**：
    # 本模块第 ①②③ 节测的是「全部权证」的价差与振幅（描述性统计），
    # 而 sample.panel 只保留 IV 可反解、vwap>0 的子集。
    # 换成统一面板会让样本变少、数字改变，那不是重构而是改口径。
    # 第 ④ 节的重算才用 sample.panel，那里必须和规则同一宇宙。
    pan = dwcore.build_panel()

    # ---------------------------------------------------------------- ① 发行商价差
    m = pan[(pan.buy_px > 0) & (pan.sell_px > 0)
            & (pan.buy_n > 0) & (pan.sell_n > 0) & (pan.vwap > 0)].copy()
    mid = (m.sell_px + m.buy_px) / 2
    m["s_issuer"] = (m.sell_px - m.buy_px) / mid

    print("=" * 84)
    print("① 发行商双边成交价（ask − bid）/ mid")
    print("=" * 84)
    print(f"  可用样本 {len(m):,} 行（占全样本 {len(m) / len(pan) * 100:.1f}%）")
    print(f"  中位 {m.s_issuer.median() * 100:+.2f}%   "
          f"均值 {m.s_issuer.mean() * 100:+.2f}%   "
          f"绝对中位 {m.s_issuer.abs().median() * 100:.2f}%")
    print(f"  负值占比 {(m.s_issuer < 0).mean() * 100:.1f}% —— 当日标的走势所致，不代表负价差")
    print()
    print("  按价格分组（绝对中位）：")
    m["pb"] = pd.cut(m.vwap, [0, 0.05, 0.1, 0.2, 0.5, 99])
    for k, g in m.groupby("pb", observed=True):
        print(f"    价格 {str(k):14s} n={len(g):>8,}  "
              f"绝对中位 {g.s_issuer.abs().median() * 100:>6.2f}%")

    # ---------------------------------------------------------------- ② 振幅
    d = pan[pan.vwap > 0].copy()
    d["range"] = (d.high - d.low) / d.vwap
    rng = d.range.replace([np.inf, -np.inf], np.nan).dropna()
    print()
    print("=" * 84)
    print("② 当日振幅 (high − low) / vwap —— 更松的上界")
    print("=" * 84)
    print(f"  n={len(rng):,}  中位 {rng.median() * 100:.2f}%  "
          f"25/75 {rng.quantile(0.25) * 100:.2f}/{rng.quantile(0.75) * 100:.2f}%")

    # ---------------------------------------------------------------- ③ 最小跳动
    print()
    print("=" * 84)
    print("③ 最小跳动 0.001 / 价格 —— 机械下限（与发行商无关）")
    print("=" * 84)
    for lo, hi in ((0.03, 0.05), (0.05, 0.1), (0.1, 0.2), (0.2, 0.5)):
        s = d[(d.vwap >= lo) & (d.vwap < hi)].vwap
        if len(s):
            print(f"  价格 [{lo},{hi})  n={len(s):>8,}  "
                  f"一个跳动占中位价 {0.001 / s.median() * 100:>5.2f}%")

    # ---------------------------------------------------------------- 成本后重算
    print()
    print("=" * 84)
    print("④ 把成本打进规则：买入付 ask、卖出拿 bid")
    print("=" * 84)


    w, calw = sample.panel(h=H)
    w["price"] = w["vwap"]          # panel 给的是 vwap，这里统一成 price

    med_abs = float(m.s_issuer.abs().median())
    scen = [("无成本（原口径，VWAP 进出）", 0.0),
            ("最小跳动 0.001（机械下限）", 0.001),
            ("发行商价差 25% 分位", float(m.s_issuer.abs().quantile(0.25))),
            ("发行商价差中位（主口径）", med_abs),
            ("发行商价差 75% 分位（悲观）", float(m.s_issuer.abs().quantile(0.75))),
            # 固定档位：文档要引用同一个数，必须能从一个命令重算出来。
            # 2% / 3% 是零售窝轮典型报价价差；15% 是振幅 75% 分位的悲观值。
            ("固定 2%（零售报价区间内）", 0.02),
            ("固定 3%（典型报价）", 0.03),
            ("固定 5%", 0.05),
            ("固定 15%（极端悲观）", 0.15)]

    print(f"  {'场景':30s}{'相对价差':>10s}{'put_two R':>12s}{'put_v5 R':>12s}{'平均收益':>10s}")
    for lab, s in scen:
        row = [lab, f"{s * 100:.2f}%"]
        rets = {}
        for rule in ("put_two", "put_v5"):
            sub = sample.select(w, rule)
            if not len(sub):
                row += ["—", "—"]
                continue
            sub = sub.copy()
            sub["ret"] = with_cost(sub, s)
            ev = st.evaluate(sub, cal=calw, h=H, boot=400)
            row.append(f"{ev['R']:.2f}" if ev else "—")
            rets[rule] = ev
        v5 = rets.get("put_v5")
        row.append(f"{v5['mret']:+.1f}%" if v5 else "—")
        print(f"  {row[0]:30s}{row[1]:>10s}{row[2]:>12s}{row[3]:>12s}{row[4]:>10s}")

    print()
    print("  判读：若「发行商价差中位」那行的 R 仍显著大于 1，规则在成本后依然成立；")
    print("        若跌到 1 附近或以下，此前所有 R 都是未计成本的幻觉。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
