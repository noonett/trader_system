# -*- coding: utf-8 -*-
"""单张权证完整条款测算 + 多张对比。

与 warrants.py 的区别：
    这里只算少数几张，但每一项都算全——
    保本点、保本概率（用已实现波动率，不用 IV）、时间衰减、多档情景收益、盈亏比。

用法：
    python -m lens3.warrant_compare 26674 14444
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import sys

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")
L2 = os.path.join(OUT, "l2.csv")
R, Q = 0.040, 0.010
S = requests.Session()
S.trust_env = False
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def fetch(code: str) -> dict | None:
    try:
        r = S.get(f"https://qt.gtimg.cn/q=hk{code}", headers=H, timeout=15,
                  proxies={"http": None, "https": None})
        f = r.text.split('"')[1].split("~")
        if len(f) < 64:
            return None
        return dict(code=code, name=f[46], px=float(f[3]), K=float(f[45]),
                    ratio=float(f[44]), exp=f[47], typ=f[63],
                    delta=f[50], eff_lev=f[51])
    except Exception:  # noqa: BLE001
        return None


def realized_vol(code: str, days: int = 60) -> float | None:
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        r = d.px.pct_change().dropna().tail(days)
        return float(r.std() * math.sqrt(252))
    except Exception:  # noqa: BLE001
        return None


def analyze(w: dict, S0: float, sig: float):
    today = dt.date.today()
    exp = dt.date.fromisoformat(w["exp"])
    T = (exp - today).days / 365.0
    dte = (exp - today).days
    call = w["typ"] == "QZ-CALL"
    K, ratio, mid = w["K"], w["ratio"], w["px"]
    sign = 1 if call else -1          # 方向：看涨为正，看跌为负

    # 保本点
    be = (K + mid * ratio) if call else (K - mid * ratio)
    need = (be / S0 - 1) * 100

    # 保本概率（用已实现波动率）
    if sig and T > 0 and be > 0:
        d2 = (math.log(S0 / be) + (R - Q - 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
        p_be = ncdf(d2) if call else ncdf(-d2)
    else:
        p_be = None

    # 时间衰减：每日权利金损耗（用 BS 近似日度 theta）
    # 简化：到期价值不变的前提下，把 T 减一天看价格变化
    def bs_price(TT):
        if TT <= 0 or not sig:
            return max(0.0, (S0 - K) if call else (K - S0))
        d1 = (math.log(S0 / K) + (R - Q + 0.5 * sig ** 2) * TT) / (sig * math.sqrt(TT))
        d2_ = d1 - sig * math.sqrt(TT)
        if call:
            return S0 * math.exp(-Q * TT) * ncdf(d1) - K * math.exp(-R * TT) * ncdf(d2_)
        return K * math.exp(-R * TT) * ncdf(-d2_) - S0 * math.exp(-Q * TT) * ncdf(-d1)

    px_now = bs_price(T) / ratio
    px_1d = bs_price(max(T - 1 / 365, 1e-9)) / ratio
    theta = (px_1d - px_now) / mid * 100 if mid else None       # 每日 %

    # 多档情景
    scen = {}
    for mv in (-0.20, -0.10, -0.05, 0.0, 0.05, 0.10):
        ST = S0 * (1 + mv)
        intr = (max(ST - K, 0) if call else max(K - ST, 0)) / ratio
        scen[mv] = (intr / mid - 1) * 100

    return dict(dte=dte, be=be, need=need, p_be=p_be, theta=theta,
                scen=scen, call=call, delta=calc_delta(S0, K, T, sig, call))


def calc_delta(S0, K, T, sig, call):
    """行情给的 Delta 字段在部分权证上明显失真（如看跌证显示 +1.75），改用 BS 自己算。"""
    if sig and T > 0 and K > 0 and S0 > 0:
        d1 = (math.log(S0 / K) + (R - Q + 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
        return math.exp(-Q * T) * ncdf(d1) if call else -math.exp(-Q * T) * ncdf(-d1)
    if call:
        return 1.0 if S0 > K else 0.0
    return 1.0 if S0 < K else 0.0


def main(codes: list[str]):
    l2 = pd.read_csv(L2, dtype={"code": str})
    l2["code"] = l2.code.str.zfill(5)
    pxmap = dict(zip(l2.code, l2.l1_price))
    nm = dict(zip(l2.code, l1_name := l2.l1_name))

    # 标的映射（权证简称 → 代码）
    UND = {"中油": "00857", "海油": "00883", "腾讯": "00700", "友邦": "01299",
           "联想": "00992", "小米": "01810", "比迪": "01211", "中芯": "00981",
           "华虹": "01347", "平安": "02318", "工行": "01398", "阿里": "09988",
           "美团": "03690", "京东": "09618", "泡玛": "09992", "宁德": "03750",
           "瑞声": "02018", "快手": "01024", "理想": "02015", "小鹏": "09868",
           "港交": "00388", "汇丰": "00005", "网易": "09999", "紫金": "02899",
           "吉利": "00175", "药明": "02269", "百度": "09888", "金沙": "01928"}

    out = []
    for c in codes:
        w = fetch(c)
        if not w:
            print(f"{c} 取不到")
            continue
        u = next((v for k, v in UND.items() if w["name"].startswith(k)), None)
        if not u or u not in pxmap:
            print(f"{c} {w['name']} 找不到标的")
            continue
        S0 = float(pxmap[u])
        sig = realized_vol(u)
        a = analyze(w, S0, sig)
        out.append((w, u, S0, sig, a))

    for w, u, S0, sig, a in out:
        print("=" * 74)
        print(f"{w['code']} {w['name']}   （标的 {u} {nm.get(u,'?')} 现价 {S0:.2f}）")
        print("=" * 74)
        print(f"  行权价 {w['K']:.2f}   换股比率 {w['ratio']:.0f}   "
              f"权利金 {w['px']}   剩余 {a['dte']} 天")
        vol_txt = f"{sig*100:.1f}%" if sig else "—"
        print(f"  Delta {a['delta']:+.3f}   有效杠杆 {w['eff_lev']}x   "
              f"已实现波动率 {vol_txt}")
        print(f"  保本点 {a['be']:.2f}（需{'涨' if a['call'] else '跌'} "
              f"{abs(a['need']):.2f}%）   保本概率 {a['p_be']*100:.1f}%")
        print(f"  时间衰减 {a['theta']:+.2f}%/天" if a['theta'] is not None else "")
        print()
        print("  情景收益（到期）：")
        for mv, v in a["scen"].items():
            tag = "保本" if abs(v) < 1 else ("赚" if v > 0 else "亏")
            print(f"    正股{mv*100:+.0f}%  →  {v:+8.1f}%   {tag}")
        print()

    # 盈亏比对比表
    print("=" * 74)
    print("对比：以「正股有利方向 10%」为目标、「权利金 −40%」为止损")
    print("=" * 74)
    print(f"{'代码':8s}{'标的':10s}{'剩余':>5s}{'保本概率':>9s}"
          f"{'10%收益':>9s}{'盈亏比':>8s}{'日衰减':>9s}")
    for w, u, S0, sig, a in out:
        key = 0.10 if a["call"] else -0.10        # 有利方向
        ret = a["scen"][key]
        # 真实亏损：看下一档不利情景；若已是 -100%，说明没有中间状态
        adj = (-0.05 if a["call"] else 0.05)
        loss = a["scen"][adj]
        rr = abs(ret) / abs(loss) if loss < 0 else None
        print(f"{w['code']:8s}{nm.get(u,'?')[:9]:10s}{a['dte']:>5d}"
              f"{a['p_be']*100:>8.1f}%{ret:>+8.0f}%"
              f"{(f'{rr:.2f}' if rr else '—'):>8s}"
              f"{(f'{a['theta']:+.2f}%/d' if a['theta'] is not None else '—'):>9s}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a.isdigit()]
    main(args or ["26674", "14444"])
