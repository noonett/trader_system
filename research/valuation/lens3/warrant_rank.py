# -*- coding: utf-8 -*-
"""全市场权证排序（只看认购/认沽，不掺正股观点）。

排序指标——期望值：
    用标的的**已实现波动率**（近 60 日）算出权证的公允价值，
    与市价比较：
        EV = 公允价 / (市价 × 换股比率) − 1
    EV > 0  → 权证比实际波动便宜（买方有利）
    EV < 0  → 权证偏贵（卖方有利）

为什么用已实现波动率而不是 IV：
    IV 是从市价反解出来的，用它算公允价永远等于市价，EV 恒为 0，
    什么也筛不出来。用已实现波动率才有「贵 / 便宜」的判断。

输出：
    out/warrant_rank.csv   全部权证及其 EV
    out/warrant_top.csv    认购/认沽各 Top N
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re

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


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(S0, K, T, sig, call):
    if T <= 0 or sig <= 0 or S0 <= 0 or K <= 0:
        return max(0.0, (S0 - K) if call else (K - S0))
    d1 = (math.log(S0 / K) + (R - Q + 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
    d2 = d1 - sig * math.sqrt(T)
    if call:
        return S0 * math.exp(-Q * T) * ncdf(d1) - K * math.exp(-R * T) * ncdf(d2)
    return K * math.exp(-R * T) * ncdf(-d2) - S0 * math.exp(-Q * T) * ncdf(-d1)


def iv_solve(px, S0, K, T, call):
    lo, hi = 0.01, 5.0
    try:
        if bs(S0, K, T, lo, call) > px or bs(S0, K, T, hi, call) < px:
            return None
    except Exception:  # noqa: BLE001
        return None
    for _ in range(60):
        m = (lo + hi) / 2
        if bs(S0, K, T, m, call) < px:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def realized_vol(code: str, days: int = 60):
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        r = d.px.pct_change().dropna().tail(days)
        if len(r) < 30:
            return None
        return float(r.std() * math.sqrt(252))
    except Exception:  # noqa: BLE001
        return None


def scan():
    rows = []
    for start in range(10000, 40100, 200):
        codes = [str(i) for i in range(start, start + 200)]
        try:
            r = S.get("https://qt.gtimg.cn/q=" + ",".join("hk" + c for c in codes),
                      headers=H, timeout=20, proxies={"http": None, "https": None})
        except Exception:  # noqa: BLE001
            continue
        for line in r.text.split(";"):
            if '="' not in line:
                continue
            body = line.split('"')[1]
            if not body:
                continue
            f = body.split("~")
            if len(f) < 64 or f[63] not in ("QZ-CALL", "QZ-PUT"):
                continue
            try:
                px = float(f[3]); K = float(f[45]); ratio = float(f[44])
            except Exception:  # noqa: BLE001
                continue
            if px <= 0 or K <= 0 or ratio <= 0:
                continue
            rows.append(dict(code=f[2], name=f[46], typ=f[63], px=px, K=K,
                             ratio=ratio, exp=f[47]))
    return pd.DataFrame(rows)


def main(top: int = 12):
    l2 = pd.read_csv(L2, dtype={"code": str})
    l2["code"] = l2.code.str.zfill(5)
    pxmap = dict(zip(l2.code, l2.l1_price))
    nm = dict(zip(l2.code, l2.l1_name))
    turn = dict(zip(l2.code, l2.l1_turnover))

    print("扫描全市场权证…", flush=True)
    w = scan()
    print(f"认购+认沽 {len(w)} 只", flush=True)

    w["pfx"] = w.name.map(lambda n: (re.match(r"^(.{2,3}?)(?:" + ISS + r")", str(n)) or
                                     [None, None])[1] if re.match(r"^(.{2,3}?)(?:" + ISS + r")", str(n)) else None)
    w["u"] = w.pfx.map(lambda x: ALIAS.get(x) if x else None)
    w = w.dropna(subset=["u"])

    today = dt.date.today()
    vol_cache: dict[str, float | None] = {}
    out = []
    for r in w.itertuples():
        u = r.u
        if u not in pxmap:
            continue
        S0 = float(pxmap[u])
        if not S0 or S0 <= 0:
            continue
        try:
            T = (dt.date.fromisoformat(r.exp) - today).days / 365.0
            dte = (dt.date.fromisoformat(r.exp) - today).days
        except Exception:  # noqa: BLE001
            continue
        if dte < 20 or dte > 250:
            continue
        call = r.typ == "QZ-CALL"
        otm = ((r.K - S0) / S0 * 100) if call else ((S0 - r.K) / S0 * 100)
        if abs(otm) > 20:          # 只看价内外 20% 以内
            continue
        if u not in vol_cache:
            vol_cache[u] = realized_vol(u)
        rv = vol_cache[u]
        if not rv or rv <= 0.02:
            continue
        per_share = r.px * r.ratio
        fair = bs(S0, r.K, T, rv, call)          # 用已实现波动率的公允价
        ev = (fair / per_share - 1) * 100
        iv = iv_solve(per_share, S0, r.K, T, call)
        # 保本点与保本概率
        be = (r.K + r.px * r.ratio) if call else (r.K - r.px * r.ratio)
        if be > 0 and T > 0:
            d2 = (math.log(S0 / be) + (R - Q - 0.5 * rv ** 2) * T) / (rv * math.sqrt(T))
            p_be = ncdf(d2) if call else ncdf(-d2)
        else:
            p_be = None
        out.append(dict(code=r.code, name=r.name, typ="认购" if call else "认沽",
                        und=u, und_name=nm.get(u, "?"), S0=S0, K=r.K, ratio=r.ratio,
                        dte=dte, px=r.px, otm=round(otm, 1),
                        rv=round(rv * 100, 1),
                        iv=round(iv * 100, 1) if iv else None,
                        ev=round(ev, 1), be=round(be, 2),
                        p_be=round(p_be * 100, 1) if p_be else None,
                        turnover=turn.get(u)))

    o = pd.DataFrame(out)
    o.to_csv(os.path.join(OUT, "warrant_rank.csv"), index=False, encoding="utf-8-sig")
    print(f"可分析 {len(o)} 只（剩余 20-250 天、价内外 20% 内）\n", flush=True)

    for typ in ("认购", "认沽"):
        s = o[o.typ == typ].nlargest(top, "ev")
        print("=" * 100)
        print(f"{typ}：按期望值（用已实现波动率算公允价）排序 Top{top}")
        print("=" * 100)
        print(f"{'代码':8s}{'名称':18s}{'标的':12s}{'剩':>4s}{'价外%':>7s}"
              f"{'RV':>6s}{'IV':>6s}{'EV':>8s}{'保本概率':>9s}{'价':>8s}")
        for r in s.itertuples():
            print(f"{r.code:8s}{str(r.name)[:17]:18s}{str(r.und_name)[:11]:12s}"
                  f"{r.dte:>4d}{r.otm:>7.1f}{(f'{r.rv:.0f}'):>6s}"
                  f"{(f'{r.iv:.0f}' if r.iv else '—'):>6s}{r.ev:>+7.0f}%"
                  f"{(f'{r.p_be:.0f}%' if r.p_be else '—'):>9s}{r.px:>8.3f}")
        print()

    o.to_csv(os.path.join(OUT, "warrant_top.csv"), index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
