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
    return bs_q(S0, K, T, sig, call, Q)


def bs_q(S0, K, T, sig, call, q):
    """带股息率参数的 BS。单独拆出来是为了做 q 的敏感性分析。"""
    if T <= 0 or sig <= 0 or S0 <= 0 or K <= 0:
        return max(0.0, (S0 - K) if call else (K - S0))
    d1 = (math.log(S0 / K) + (R - q + 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
    d2 = d1 - sig * math.sqrt(T)
    if call:
        return S0 * math.exp(-q * T) * ncdf(d1) - K * math.exp(-R * T) * ncdf(d2)
    return K * math.exp(-R * T) * ncdf(-d2) - S0 * math.exp(-q * T) * ncdf(-d1)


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
        if len(r) < 20:
            return None
        return float(r.std() * math.sqrt(252))
    except Exception:  # noqa: BLE001
        return None


def realized_vol_multi(code: str):
    """三个窗口的已实现波动率。窗口不同结论是否一致，是稳健性的第一道检验。"""
    return {d: realized_vol(code, d) for d in (20, 60, 120)}


def realized_vol_weekly(code: str):
    """用非重叠 5 日收益算的波动率。

    为什么必须另算一套：
        日收益 RV 含买卖价差跳动（bid-ask bounce）+ 隔夜跳空，
        对流动性一般的中盘股会系统性高估。实测 2026-12-05：
        联想 日 RV 83.0% vs 5日 RV 60.5%（比值 1.37）、
        中芯 62.1% vs 48.8%（1.27）、汇丰 29.8% vs 23.8%（1.25）。
        而腾讯 0.86、小米 0.78 —— 这两只反而日 RV 低估。
        若只用日 RV，排名会系统性地偏向「噪声大」的标的。
    """
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        w = d.px.iloc[::-1].iloc[::5][::-1]      # 每 5 个交易日取一个点
        r = w.pct_change().dropna().tail(24)
        if len(r) < 12:
            return None
        return float(r.std() * math.sqrt(252 / 5))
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
    weekly_cache: dict[str, float | None] = {}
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
            vol_cache[u] = realized_vol_multi(u)
        vv = vol_cache[u]
        rv = vv.get(60)
        if not rv or rv <= 0.02:
            continue
        per_share = r.px * r.ratio
        # 稳健性检验一：股息率敏感性（认购/认沽行权价不重叠，平价公式反解不了 q）
        ev_by_q = {}
        for qv in (0.00, 0.01, 0.05, 0.08):
            fair_q = bs_q(S0, r.K, T, rv, call, qv)
            ev_by_q[qv] = (fair_q / per_share - 1) * 100
        ev = ev_by_q[Q]
        ev_lo, ev_hi = min(ev_by_q.values()), max(ev_by_q.values())
        q_stable = (ev_lo > 0) or (ev_hi < 0)

        # 稳健性检验二：波动率窗口敏感性（20 / 60 / 120 日）
        ev_by_win = {}
        for win, sv in vv.items():
            if sv and sv > 0.02:
                ev_by_win[win] = (bs_q(S0, r.K, T, sv, call, Q) / per_share - 1) * 100
        v_lo = min(ev_by_win.values()) if ev_by_win else None
        v_hi = max(ev_by_win.values()) if ev_by_win else None
        v_stable = (v_lo is not None and v_hi is not None
                    and ((v_lo > 0) or (v_hi < 0)))

        # 稳健性检验三：流动性（仙证买卖价差可达 10%，实际不可成交）
        liquid = r.px >= 0.025

        # 稳健性检验四：近期波动是否异常放大
        # 若 RV20 远高于 RV120，说明刚发生一次性事件（暴跌/暴涨），
        # 用这个 RV 当预测会高估未来波动，制造假的「权证便宜」。
        r20, r120 = vv.get(20), vv.get(120)
        vol_spike = bool(r20 and r120 and r120 > 0 and r20 / r120 > 1.5)

        # 稳健性检验五（最关键）：换 5 日收益重新估波动率，EV 是否仍为正
        rvw = None
        if u not in vol_cache or "weekly" not in str(vol_cache[u]):
            pass
        wcache = weekly_cache.get(u)
        if wcache is None:
            wcache = realized_vol_weekly(u)
            weekly_cache[u] = wcache
        rvw = wcache
        if rvw and rvw > 0.02:
            ev_weekly = (bs_q(S0, r.K, T, rvw, call, Q) / per_share - 1) * 100
        else:
            ev_weekly = None
        # 双轨：日 RV 与 5日 RV 都要 EV>0，才算「真便宜」
        weekly_ok = bool(ev_weekly is not None and ev_weekly > 0)

        stable = q_stable and v_stable and liquid and not vol_spike and weekly_ok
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
                        ev=round(ev, 1), ev_lo=round(ev_lo, 1),
                        ev_hi=round(ev_hi, 1),
                        ev_v_lo=round(v_lo, 1) if v_lo is not None else None,
                        ev_v_hi=round(v_hi, 1) if v_hi is not None else None,
                        liquid=liquid, q_stable=q_stable, v_stable=v_stable,
                        vol_spike=vol_spike, stable=stable, be=round(be, 2),
                        ev_weekly=round(ev_weekly, 1) if ev_weekly is not None else None,
                        rv_weekly=round(rvw * 100, 1) if rvw else None,
                        p_be=round(p_be * 100, 1) if p_be else None,
                        turnover=turn.get(u)))

    o = pd.DataFrame(out)
    o.to_csv(os.path.join(OUT, "warrant_rank.csv"), index=False, encoding="utf-8-sig")
    print(f"可分析 {len(o)} 只（剩余 20-250 天、价内外 20% 内）\n", flush=True)

    for typ in ("认购", "认沽"):
        allt = o[o.typ == typ]
        s = allt[allt.stable].nlargest(top, "ev")
        print("=" * 116)
        print(f"{typ}：五重稳健性过滤后 Top{top}")
        print(f"  共 {len(allt)} 只 → q稳健 {allt.q_stable.sum()} → "
              f"+窗口稳健 {(allt.q_stable & allt.v_stable).sum()} → "
              f"+流动性 {(allt.q_stable & allt.v_stable & allt.liquid).sum()} → "
              f"+无波动异常 {(allt.q_stable & allt.v_stable & allt.liquid & ~allt.vol_spike).sum()} → "
              f"+5日RV也正 {len(allt[allt.stable])}")
        print("=" * 116)
        print(f"{'代码':8s}{'名称':17s}{'标的':11s}{'剩':>4s}{'价外%':>6s}"
              f"{'RV日':>5s}{'RV周':>5s}{'IV':>4s}{'EV日':>6s}{'EV周':>6s}"
              f"{'q区间':>11s}{'保本':>6s}{'价':>7s}")
        for r in s.itertuples():
            qr = f"{r.ev_lo:+.0f}~{r.ev_hi:+.0f}%"
            ew = f"{r.ev_weekly:+.0f}%" if r.ev_weekly is not None else "—"
            rw = f"{r.rv_weekly:.0f}" if r.rv_weekly is not None else "—"
            print(f"{r.code:8s}{str(r.name)[:16]:17s}{str(r.und_name)[:10]:11s}"
                  f"{r.dte:>4d}{r.otm:>6.1f}{(f'{r.rv:.0f}'):>5s}{rw:>5s}"
                  f"{(f'{r.iv:.0f}' if r.iv else '—'):>4s}{r.ev:>+5.0f}%"
                  f"{ew:>6s}{qr:>11s}"
                  f"{(f'{r.p_be:.0f}%' if r.p_be else '—'):>6s}{r.px:>7.3f}")
        print()

    o.to_csv(os.path.join(OUT, "warrant_top.csv"), index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
