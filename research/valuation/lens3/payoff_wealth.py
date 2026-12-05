# -*- coding: utf-8 -*-
"""财富路径自举：正确估计复利后的真实收益。

为什么之前错了：
    我用 E = p×r_对 + (1−p)×r_错，再算 (1+E)^(252/h) − 1。
    这对右偏分布是错的：算术均值 +4% 不等于每期复利 +4%。
    期权收益极度右偏（少数几倍、多数归零），算术均值与几何均值差距巨大。
    必须先构造每条财富路径，再取中位数。

做法：
    对每个非重叠期间 k（di // h）：
        以概率 p 抽「方向对」→ 从该期间方向对的实现收益里抽一个
        以概率 1−p 抽「方向错」→ 从方向错的实现收益里抽一个
    扣往返成本，连乘得到期末财富。
    重复 2000 次，报告 5% / 50% / 95% 分位。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
HORIZONS = (5, 10, 20)
BANDS = {
    "认购·ROE 0~5%": (True, 0, 5),
    "认沽·ROE 10~20%": (False, 10, 20),
    "认沽·ROE >20%": (False, 20, 1e9),
}
COST = 0.01          # 单边
PS = (0.50, 0.55, 0.60)
N_SIM = 2000


def main():
    print(f"成本假设：单边 {COST*100:.0f}%（往返 {2*COST*100:.0f}%）")
    print("方法：按非重叠期间自举财富路径，报告分位数（不是算术年均）")
    print()
    for h in HORIZONS:
        p = os.path.join(OUT, f"panel_h{h}.pkl")
        if not os.path.exists(p):
            continue
        eq = pd.read_pickle(p)
        eq["date"] = pd.to_datetime(eq["date"])
        if "di" not in eq.columns:
            continue
        print("=" * 104)
        print(f"持有期 h = {h} 日   一年约 {252//h} 次")
        print("=" * 104)
        for nm, (is_call, lo, hi) in BANDS.items():
            s = eq[(eq.call == is_call) & (eq.roe >= lo) & (eq.roe < hi)
                   & (eq.gap_q == 4)].copy()
            if not len(s):
                continue
            s["period"] = s.di // h
            ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
            no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
            # 每期的实现收益
            ra = ok.groupby("period").ret.mean().values
            rb = no.groupby("period").ret.mean().values
            if len(ra) < 3 or len(rb) < 3:
                continue
            n_per = len(ra) + len(rb)
            rng = np.random.default_rng(3)
            print(f"\n  【{nm}】期间数 对 {len(ra)} / 错 {len(rb)}   "
                  f"对收益均值 {ra.mean()*100:+.1f}%  错 {rb.mean()*100:+.1f}%")
            print(f"    {'p':>5s}{'期末财富 5%':>13s}{'中位':>11s}{'95%':>12s}"
                  f"{'中位年化':>11s}{'正收益概率':>11s}")
            for pp in PS:
                finals = []
                for _ in range(N_SIM):
                    w = 1.0
                    for _ in range(n_per):
                        if rng.random() < pp:
                            r = ra[rng.integers(0, len(ra))]
                        else:
                            r = rb[rng.integers(0, len(rb))]
                        w *= (1 + r - 2 * COST)
                        if w <= 0:
                            w = 0
                            break
                    finals.append(w)
                f = np.array(finals)
                med = np.median(f)
                ann = (med ** (252 / (h * n_per)) - 1) * 100 if med > 0 and n_per > 0 else -100
                print(f"    {pp*100:>4.0f}%{np.percentile(f,5):>12.2f}x"
                      f"{med:>10.2f}x{np.percentile(f,95):>11.2f}x"
                      f"{ann:>+10.0f}%{(f>1).mean()*100:>10.0f}%")
        print()

    print("=" * 104)
    print("解读")
    print("=" * 104)
    print("  「期末财富」是这段样本期内的累计倍数，不是年化。")
    print("  「中位年化」由中位财富按样本长度折算。")
    print("  「正收益概率」是财富 >1 的模拟比例。")
    print("  若 5% 分位 <1，说明有 5% 的概率这段样本里是亏的。")
    print("  这里没有考虑：52% 权证 20 天后无成交导致的收益高估。")


if __name__ == "__main__":
    main()
