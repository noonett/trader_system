# -*- coding: utf-8 -*-
"""认沽证机会：在「有认沽证覆盖」的标的里，找 L2 看跌 + 赔率高的组合。

为什么反过来做：
    先选看跌标的再找认沽证 → 一个都找不到（我的看跌标的都不在覆盖池里）
    先看谁有认沽证，再在里面找看跌逻辑 → 这才可执行

输出：out/put_opps.csv
    每行 = 一个标的 + 它最好的一张认沽证
    字段含 L2 看跌强度、认沽证赔率、保本点、盈亏比
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2 = os.path.join(OUT, "l2.csv")
PUTS = os.path.join(OUT, "puts_all.csv")
ISS = ("摩通|摩利|法兴|汇丰|国君|中银|花旗|瑞银|法巴|信证|华泰|高盛|麦银|"
       "巴银|东亚|海通|星展|大和|交银|建银|招银|农银|工银|汇理|瑞信|德银")
ALIAS = {
    "阿里": "09988", "腾讯": "00700", "小米": "01810", "美团": "03690",
    "联想": "00992", "中芯": "00981", "比迪": "01211", "宁德": "03750",
    "华虹": "01347", "快手": "01024", "平安": "02318", "泡玛": "09992",
    "汇丰": "00005", "友邦": "01299", "港交": "00388", "建行": "00939",
    "中油": "00857", "海油": "00883", "智谱": "02513", "网易": "09999",
    "长和": "00001", "工行": "01398", "中行": "03988", "农行": "01288",
    "招行": "03968", "京东": "09618", "百度": "09888", "吉利": "00175",
    "理想": "02015", "蔚来": "09866", "小鹏": "09868", "药明": "02269",
    "金沙": "01928", "银娱": "00027", "安踏": "02020", "华住": "01179",
    "海底捞": "06862", "农夫": "09633", "李宁": "02331", "舜宇": "02382",
    "瑞声": "02018", "紫金": "02899", "神华": "01088", "中移动": "00941",
}
MOVE = 0.10


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def main():
    d = pd.read_csv(L2, dtype={"code": str})
    d["code"] = d.code.str.zfill(5)
    m = d.set_index("code")
    puts = pd.read_csv(PUTS, dtype={"code": str})

    def pfx(nm):
        r = re.match(r"^(.{2,3}?)(?:" + ISS + r")", str(nm))
        return r.group(1) if r else None

    puts["pfx"] = puts.name.map(pfx)
    puts["u"] = puts.pfx.map(lambda x: ALIAS.get(x) if x else None)
    puts = puts.dropna(subset=["u"])
    puts = puts[(puts.dte >= 25) & (puts.dte <= 200)]

    print(f"认沽证 {len(puts)} 只，覆盖 {puts.u.nunique()} 个标的\n")

    rows = []
    for code, g in puts.groupby("u"):
        if code not in m.index:
            continue
        s = m.loc[code]
        S0 = float(s.l1_price) if pd.notna(s.l1_price) else None
        if not S0 or S0 <= 0:
            continue
        g = g.copy()
        # 到期时正股跌 10% 的收益
        ST = S0 * (1 - MOVE)
        g["intrinsic"] = (g.K - ST).clip(lower=0) / g.ratio
        g["ret10"] = (g.intrinsic / g.px - 1) * 100
        # 保本点与保本概率（用 delta 反推不完全，这里用简化的对数正态近似）
        g["be"] = g.K - g.px * g.ratio
        best = g.nlargest(1, "ret10").iloc[0]

        # L2 看跌强度：PB 分位越高越贵，ROE 越低越差
        pct = s.l2_pb_pct_8y if pd.notna(s.l2_pb_pct_8y) else None
        roe = s.l2_roe if pd.notna(s.l2_roe) else None
        score = None
        if pct is not None and roe is not None:
            score = round(pct - roe, 1)     # 分位高 + ROE 低 = 分数高
        rows.append(dict(
            code=code, name=s.l1_name, S0=S0,
            pb=s.l2_pb, roe=roe, pb_pct=pct, yoy=s.l2_yoy,
            bear_score=score,
            warrant=best.code, wname=best.name, K=best.K, dte=int(best.dte),
            px=best.px, delta=best.delta, eff_lev=best.eff_lev,
            be=round(best.be, 2), ret10=round(best.ret10, 0),
        ))

    o = pd.DataFrame(rows)
    o.to_csv(os.path.join(OUT, "put_opps.csv"), index=False, encoding="utf-8-sig")

    print("=" * 96)
    print("有认沽证覆盖的标的（按 L2 看跌强度排序：PB分位 − ROE）")
    print("=" * 96)
    print(f"{'代码':7s}{'名称':13s}{'PB':>7s}{'ROE':>8s}{'分位':>6s}{'看跌分':>7s}"
          f"{'最佳认沽证':>13s}{'剩':>5s}{'跌10%':>8s}{'有效杠杆':>9s}")
    for r in o.sort_values("bear_score", ascending=False).itertuples():
        print(f"{r.code:7s}{str(r.name)[:12]:13s}{r.pb:>7.2f}"
              f"{(f'{r.roe:.1f}%' if pd.notna(r.roe) else '—'):>8s}"
              f"{(f'{int(r.pb_pct)}%' if pd.notna(r.pb_pct) else '—'):>6s}"
              f"{(f'{r.bear_score:.0f}' if pd.notna(r.bear_score) else '—'):>7s}"
              f"{r.warrant:>13s}{r.dte:>5d}{r.ret10:>+7.0f}%"
              f"{(f'{r.eff_lev:.1f}x' if pd.notna(r.eff_lev) else '—'):>9s}")

    # ---- 过滤数据问题并做综合排序
    clean = o[(o.pb.notna()) & (o.roe.notna()) & (o.roe > -50)
              & (o.eff_lev.notna()) & (o.eff_lev > 0) & (o.ret10 > -50)
              & (o.pb_pct.notna())].copy()
    clean["综合"] = (clean.bear_score.rank(ascending=False)
                     + clean.ret10.rank(ascending=False))
    clean = clean.sort_values("综合")
    clean.to_csv(os.path.join(OUT, "put_ranked.csv"), index=False,
                 encoding="utf-8-sig")

    hdr = (f"{'代码':7s}{'名称':13s}{'分位':>6s}{'ROE':>8s}{'看跌分':>7s}"
           f"{'认沽证':>9s}{'剩':>5s}{'跌10%赚':>9s}{'杠杆':>8s}{'综合':>6s}")
    print()
    print("=" * 96)
    print("综合排序：L2 看跌强度 + 认沽证赔率（数据不完整已剔除）")
    print("=" * 96)
    print(hdr)
    for r in clean.head(15).itertuples():
        print(f"{r.code:7s}{str(r.name)[:12]:13s}{int(r.pb_pct):>5d}%"
              f"{r.roe:>7.1f}%{r.bear_score:>7.0f}{r.warrant:>9s}{r.dte:>5d}"
              f"{r.ret10:>+8.0f}%{r.eff_lev:>7.1f}x{r.综合:>6.0f}")
    print()
    print(f"合格 {len(clean)} / {len(o)} 只标的")


if __name__ == "__main__":
    main()
