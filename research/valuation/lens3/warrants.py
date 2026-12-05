# -*- coding: utf-8 -*-
"""lens3.warrants —— 港股权证 L2 扫描 + 盈亏比排序。

盈亏比定义（向交易员口径）：
    持有到期，正股朝有利方向走 MOVE 时的收益率
    最大亏损固定为 -100%（权利金归零）
    盈亏比 = 情景收益率 / 100

纪律：
    这里的输出是 **L2 指标 + 情景测算**，不含方向判断。
    「哪张适合买」属于 L3，必须落到账本。
"""
from __future__ import annotations

import datetime as dt
import math
import os
import sys
import time

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
R, Q = 0.040, 0.010
MOVE = 0.10          # 情景：正股有利方向 10%

UND = {"01211": "比亚迪", "01810": "小米", "03750": "宁德时代",
       "01347": "华虹半导体", "00981": "中芯国际", "00700": "腾讯控股"}
KEYS = {"比迪": "01211", "小米": "01810", "宁德": "03750",
        "华虹": "01347", "中芯": "00981", "腾讯": "00700"}

S = requests.Session()
S.trust_env = False
H_SINA = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn"}
H_TX = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(S0, K, T, sig, call):
    if T <= 0 or sig <= 0:
        return max(0.0, (S0 - K) if call else (K - S0))
    d1 = (math.log(S0 / K) + (R - Q + 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
    d2 = d1 - sig * math.sqrt(T)
    if call:
        return S0 * math.exp(-Q * T) * ncdf(d1) - K * math.exp(-R * T) * ncdf(d2)
    return K * math.exp(-R * T) * ncdf(-d2) - S0 * math.exp(-Q * T) * ncdf(-d1)


def dl(S0, K, T, sig, call):
    if T <= 0 or sig <= 0:
        return (1.0 if S0 > K else 0.0) if call else (-1.0 if S0 < K else 0.0)
    d1 = (math.log(S0 / K) + (R - Q + 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
    return (math.exp(-Q * T) * ncdf(d1)) if call else (-math.exp(-Q * T) * ncdf(-d1))


def iv_solve(px, S0, K, T, call):
    lo, hi = 0.01, 4.0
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


def scan(lo_code=10000, hi_code=40001):
    """从新浪扫权证代码区间，按名称筛出目标标的。"""
    rows = []
    for start in range(lo_code, hi_code, 200):
        q = ",".join("hk" + str(i) for i in range(start, start + 200))
        try:
            r = S.get("https://hq.sinajs.cn/list=" + q, headers=H_SINA, timeout=15,
                      proxies={"http": None, "https": None})
            txt = r.text
        except Exception:  # noqa: BLE001
            continue
        for line in txt.strip().split("\n"):
            if '="' not in line:
                continue
            code = line.split("=")[0].replace("var hq_str_hk", "").strip()
            b = line.split('"')[1]
            if not b:
                continue
            f = b.split(",")
            if len(f) < 18:
                continue
            cn = f[1]
            tgt = next((v for k, v in KEYS.items() if k in cn), None)
            if not tgt:
                continue
            typ = "认沽" if "沽" in cn else ("认购" if "购" in cn else None)
            if not typ:
                continue
            rows.append(dict(code=code, name=cn, target=tgt, typ=typ, last=f[17]))
        time.sleep(0.15)
    return pd.DataFrame(rows).drop_duplicates(subset=["code"])


def tx_batch(codes):
    out = {}
    for i in range(0, len(codes), 20):
        for _ in range(3):
            try:
                r = S.get("https://qt.gtimg.cn/q=" + ",".join("hk" + c for c in codes[i:i + 20]),
                          headers=H_TX, timeout=15, proxies={"http": None, "https": None})
                for line in r.text.split(";"):
                    if '="' not in line:
                        continue
                    c = line.split("=")[0].replace("v_hk", "").strip()
                    b = line.split('"')[1]
                    if b:
                        out[c] = b.split("~")
                break
            except Exception:  # noqa: BLE001
                time.sleep(1.0)
    return out


def build(top_n: int = 6) -> pd.DataFrame:
    today = dt.date.today()
    d = scan()
    d = d[d.last >= (today - dt.timedelta(days=14)).strftime("%Y/%m/%d")]
    print(f"近两周有成交 {len(d)} 只", flush=True)
    q = tx_batch(sorted(set(d.code)))
    uq = tx_batch(list(UND))
    S0 = {k: float(v[3]) for k, v in uq.items()}

    rows = []
    for r in d.itertuples():
        f = q.get(r.code)
        if not f:
            continue
        try:
            n = f[1]
            i = f.index(n, 2)
            K = float(f[i - 1]); ratio = float(f[i - 2]); exp = f[i + 1]
            bid = float(f[9]) if f[9] else 0.0
            ask = float(f[10]) if f[10] else 0.0
            px = float(f[3])
        except Exception:  # noqa: BLE001
            continue
        mid = (bid + ask) / 2 if bid > 0 and ask > 0 else px
        if mid <= 0 or ratio <= 0 or r.target not in S0:
            continue
        try:
            T = (dt.date.fromisoformat(exp) - today).days / 365.0
        except Exception:  # noqa: BLE001
            continue
        if T <= 0:
            continue
        u = S0[r.target]
        call = r.typ == "认购"
        otm = ((u - K) / u * 100) if call else ((K - u) / u * 100)
        # BS 的输入输出都是「每股」口径；权证单价要乘换股比率才对得上
        per_share = mid * ratio
        sig = iv_solve(per_share, u, K, T, call)
        delta = abs(dl(u, K, T, sig if sig else 0.5, call))
        ST = u * (1 + MOVE) if call else u * (1 - MOVE)
        intrinsic = (max(ST - K, 0) if call else max(K - ST, 0)) / ratio
        ret = (intrinsic / mid - 1) * 100
        rows.append(dict(target=r.target, und=UND[r.target], typ=r.typ,
                         code=r.code, name=r.name, K=K, exp=exp,
                         dte=round(T * 365), mid=round(mid, 3),
                         otm=round(otm, 1),
                         iv=round(sig * 100, 1) if sig else None,
                         delta=round(delta, 2),
                         eff_lev=round(u / (mid * ratio) * delta, 2),
                         ret10=round(ret, 0)))

    o = pd.DataFrame(rows)
    os.makedirs(OUT, exist_ok=True)
    o.to_csv(os.path.join(OUT, "warrants_rr.csv"), index=False, encoding="utf-8-sig")
    print(f"可分析 {len(o)} 只", flush=True)

    # 过滤：30–250 天、价内外 25% 内、IV 合理
    f = o[(o.dte >= 30) & (o.dte <= 250) & (o.otm.between(-25, 25))
          & o.iv.notna() & (o.iv < 200)].copy()
    print(f"过滤后 {len(f)} 只", flush=True)

    pd.set_option("display.width", 240)
    for typ in ("认沽", "认购"):
        s = f[f.typ == typ].nlargest(top_n, "ret10")
        print(f"\n=== {typ}：正股{'涨' if typ=='认购' else '跌'}10% 情景收益 Top{top_n} ===",
              flush=True)
        print(s[["target", "und", "code", "name", "K", "dte", "mid", "otm",
                 "iv", "delta", "eff_lev", "ret10"]].to_string(index=False), flush=True)
    f.to_csv(os.path.join(OUT, "warrants_rr_filtered.csv"), index=False, encoding="utf-8-sig")
    return f


if __name__ == "__main__":
    build()
