# -*- coding: utf-8 -*-
"""最终一步：把「方向准确率」放进期望里，算出真实可得的期望收益。

问题：
    前面所有「方向对」的收益都是用未来信息筛出来的。
    认购·Q1·高gap = +42.55% 的意思是
    「在标的确实涨了的那些观测里」的平均收益。
    使用者事前不知道哪些会涨。

正确算法：
    对每条规则，分别算它在「方向对」与「方向错」两种结果下的收益，
    再用使用者的方向准确率 p 加权：
        E = p × r_对 + (1−p) × r_错
    并解出 E=0 时的 p，即最低要求的准确率。

三条规则：
    认购 → 低 ROE（Q1）
    认沽 → 中高 ROE（Q3、Q4）
    每条内部再取 gap 最高 20%
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    d = pd.read_pickle(os.path.join(OUT, "bt_2d.pkl"))
    d["date"] = pd.to_datetime(d["date"])
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    uv = (d.groupby(["underlying", "di"]).S.first().reset_index()
          .sort_values(["underlying", "di"]))
    uv["und_fwd"] = uv.groupby("underlying").S.shift(-20) / uv.S - 1
    d = d.merge(uv[["underlying", "di", "und_fwd"]], on=["underlying", "di"],
                how="left")
    d = d.dropna(subset=["und_fwd"])

    # 每条规则：品种 + ROE 档
    rules = {
        "认购·ROE Q1": (True, 0),
        "认沽·ROE Q3": (False, 2),
        "认沽·ROE Q4": (False, 3),
    }

    print("=" * 100)
    print("各规则在「方向对 / 方向错」两种结果下的收益")
    print("=" * 100)
    print(f"  {'规则':16s}{'方向对':>10s}{'方向错':>10s}{'样本对':>8s}{'样本错':>8s}"
          f"{'平衡准确率':>10s}")
    rows = []
    for nm, (is_call, rq) in rules.items():
        s = d[(d.call == is_call) & (d.roe_q == rq)]
        if not len(s):
            continue
        # 方向对：认购需涨、认沽需跌
        right = s[(s.und_fwd > 0)] if is_call else s[(s.und_fwd <= 0)]
        wrong = s[(s.und_fwd <= 0)] if is_call else s[(s.und_fwd > 0)]

        def top_ret(sub):
            vals = []
            for _, g in sub.groupby("date"):
                if len(g) < 5:
                    continue
                n = max(int(len(g) * 0.20), 3)
                vals.append(g.nlargest(n, "gap").ret.mean())
            return pd.Series(vals).dropna()

        r_ok = top_ret(right)
        r_no = top_ret(wrong)
        if len(r_ok) < 10 or len(r_no) < 5:
            continue
        a, b = r_ok.mean(), r_no.mean()
        p_be = -b / (a - b) if (a - b) != 0 else np.nan
        rows.append(dict(rule=nm, up=a, dn=b, n_up=len(r_ok), n_dn=len(r_no),
                         p_be=p_be))
        print(f"  {nm:16s}{a*100:>+9.2f}%{b*100:>+9.2f}%{len(r_ok):>8d}"
              f"{len(r_no):>8d}{p_be*100:>9.1f}%")

    print()
    print("=" * 100)
    print("给定方向准确率下的期望收益（20 日）")
    print("=" * 100)
    print(f"  {'规则':16s}" + "".join(f"{'p='+str(int(x*100))+'%':>11s}"
                                     for x in (0.5, 0.55, 0.6, 0.65, 0.7)))
    for r in rows:
        line = f"  {r['rule']:16s}"
        for p in (0.5, 0.55, 0.6, 0.65, 0.7):
            e = p * r["up"] + (1 - p) * r["dn"]
            line += f"{e*100:>+10.1f}%"
        print(line)

    print()
    print("=" * 100)
    print("结论")
    print("=" * 100)
    if rows:
        pmin = min(r["p_be"] for r in rows)
        pmax = max(r["p_be"] for r in rows)
        print(f"  最低方向准确率要求：{pmin*100:.1f}% ~ {pmax*100:.1f}%")
        print(f"  （低于这个区间，规则的方向错误部分会吃掉全部收益）")
        print()
        print("  与之前「全品种统一选券」的 50% 门槛相比：")
        print("    统一选券：需要 50%")
        print(f"    加入 ROE 分层后：需要 {pmin*100:.0f}%~{pmax*100:.0f}%")
        if pmin > 0.5:
            print("    → ROE 分层提高了门槛，不是降低了。因为它放大了方向正确与错误之间的差距。")
        else:
            print("    → ROE 分层降低了门槛。")

    # 稳健性：剔除极端值后
    print()
    print("=" * 100)
    print("稳健性：把单日收益 winsorize 到 ±200% 后重算")
    print("=" * 100)
    print(f"  {'规则':16s}{'方向对':>10s}{'方向错':>10s}{'平衡准确率':>10s}")
    for nm, (is_call, rq) in rules.items():
        s = d[(d.call == is_call) & (d.roe_q == rq)]
        if not len(s):
            continue
        right = s[(s.und_fwd > 0)] if is_call else s[(s.und_fwd <= 0)]
        wrong = s[(s.und_fwd <= 0)] if is_call else s[(s.und_fwd > 0)]

        def top_ret_w(sub):
            vals = []
            for _, g in sub.groupby("date"):
                if len(g) < 5:
                    continue
                n = max(int(len(g) * 0.20), 3)
                v = g.nlargest(n, "gap").ret.mean()
                vals.append(min(max(v, -2.0), 2.0))
            return pd.Series(vals).dropna()

        a, b = top_ret_w(right).mean(), top_ret_w(wrong).mean()
        p_be = -b / (a - b) if (a - b) != 0 else np.nan
        print(f"  {nm:16s}{a*100:>+9.2f}%{b*100:>+9.2f}%{p_be*100:>9.1f}%")


if __name__ == "__main__":
    main()
