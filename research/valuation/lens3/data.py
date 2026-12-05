# -*- coding: utf-8 -*-
"""lens3.data —— L1 采集 + L2 计算 的唯一管道。

替代并吸收以下旧脚本：
    alpha/hk_panorama.py     行情 + 财务快照
    alpha/fix_roe.py         ROE 口径修正
    alpha/hk_pct.py          历史分位

输出：lens3/out/l2.csv（每行一个标的的 L2 指标）
     列名以 l1_ 开头的是原始事实，以 l2_ 开头的是确定性计算。
"""
from __future__ import annotations

import os
import time

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
FX_CNY = 6.6642          # USDCNY，2026-11-17 三源核对
USDHKD_PEG = 7.78        # 联汇中值
HKDCNY = FX_CNY / USDHKD_PEG
LAG = pd.Timedelta(days=90)   # 财报披露滞后

UNIVERSE = {
    # 新能源车
    "01211": ("比亚迪股份", "新能源车"), "02015": ("理想汽车-W", "新能源车"),
    "09868": ("小鹏汽车-W", "新能源车"), "09866": ("蔚来-SW", "新能源车"),
    "09863": ("零跑汽车", "新能源车"), "00175": ("吉利汽车", "新能源车"),
    "02333": ("长城汽车", "新能源车"), "02238": ("广汽集团", "新能源车"),
    "01958": ("北京汽车", "新能源车"), "01810": ("小米集团-W", "新能源车/科技"),
    "03750": ("宁德时代", "新能源车"), "01772": ("赣锋锂业", "新能源车"),
    "09696": ("天齐锂业", "新能源车"), "00425": ("敏实集团", "新能源车"),
    "01316": ("耐世特", "新能源车"), "03606": ("福耀玻璃", "新能源车"),
    # AI 算力
    "00981": ("中芯国际", "AI算力"), "01347": ("华虹半导体", "AI算力"),
    "09660": ("地平线机器人", "AI算力"), "02533": ("黑芝麻智能", "AI算力"),
    "00285": ("比亚迪电子", "AI算力"), "02382": ("舜宇光学", "AI算力"),
    # 云与 IDC
    "00992": ("联想集团", "云与IDC"), "00763": ("中兴通讯", "云与IDC"),
    "09988": ("阿里巴巴", "云与IDC"), "00700": ("腾讯控股", "云与IDC"),
    "03896": ("金山云", "云与IDC"), "09698": ("万国数据", "云与IDC"),
    "01686": ("新意网集团", "云与IDC"),
    # AI 应用
    "00020": ("商汤-W", "AI应用"), "06682": ("第四范式", "AI应用"),
    "02121": ("创新奇智", "AI应用"), "06608": ("百融云-W", "AI应用"),
    "00909": ("明源云", "AI应用"), "00268": ("金蝶国际", "AI应用"),
    "02013": ("微盟集团", "AI应用"), "01357": ("美图公司", "AI应用"),
    "01024": ("快手-W", "AI应用"), "09888": ("百度集团", "AI应用"),
    "03888": ("金山软件", "AI应用"), "02400": ("心动公司", "AI应用"),
    "00772": ("阅文集团", "AI应用"), "02158": ("医渡科技", "AI应用"),
    "02390": ("知乎-W", "AI应用"), "09880": ("优必选", "AI应用"),
}

S = requests.Session()
S.trust_env = False
H_Q = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}


def _get(url, headers, tries=4, timeout=18):
    for i in range(tries):
        try:
            r = S.get(url, headers=headers, timeout=timeout,
                      proxies={"http": None, "https": None})
            if r.status_code == 200:
                return r
        except Exception:  # noqa: BLE001
            time.sleep(1.0 * (i + 1))
    return None


# ------------------------------------------------------------------ L1


def l1_quotes(codes):
    out = {}
    for i in range(0, len(codes), 20):
        r = _get("https://qt.gtimg.cn/q=" + ",".join("hk" + c for c in codes[i:i + 20]), H_Q)
        if r is None:
            continue
        for line in r.text.split(";"):
            if '="' not in line:
                continue
            c = line.split("=")[0].replace("v_hk", "").strip()
            b = line.split('"')[1]
            if b:
                out[c] = b.split("~")
        time.sleep(0.1)
    return out


def l1_fin(code):
    """返回 (report_date, 年化因子, 原始字段 dict)。"""
    import akshare as ak
    for _ in range(3):
        try:
            d = ak.stock_financial_hk_analysis_indicator_em(symbol=code, indicator="报告期")
            d = d.copy()
            d["rd"] = pd.to_datetime(d["REPORT_DATE"])
            d = d.sort_values("rd")
            last = d.iloc[-1]
            m = int(last["rd"].month)
            ann = {3: 4.0, 6: 2.0, 9: 4 / 3, 12: 1.0}.get(m, 1.0)

            def g(k):
                return float(last[k]) if k in d.columns and pd.notna(last[k]) else None

            return last["rd"], ann, {
                "oi": g("OPERATE_INCOME"), "per_oi": g("PER_OI"),
                "bps": g("BPS"), "eps": g("EPS_TTM"),
                "gm": g("GROSS_PROFIT_RATIO"), "yoy": g("OPERATE_INCOME_YOY"),
                "roe_avg": g("ROE_AVG"),
            }
        except Exception:  # noqa: BLE001
            time.sleep(1.2)
    return None, None, {}


def l1_annual(code):
    """年度序列，用于历史分位。"""
    import akshare as ak
    try:
        d = ak.stock_financial_hk_analysis_indicator_em(symbol=code, indicator="年度")
        d = d.copy()
        d["rd"] = pd.to_datetime(d["REPORT_DATE"])
        d["bps"] = pd.to_numeric(d["BPS"], errors="coerce")
        d["eps"] = pd.to_numeric(d["EPS_TTM"], errors="coerce")
        return d[["rd", "bps", "eps"]].dropna(subset=["bps"]).sort_values("rd")
    except Exception:  # noqa: BLE001
        return None


def l1_kline(code, n=2000):
    r = _get(f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
             f"?param=hk{code},day,,,{n},qfq", H_Q, timeout=25)
    if r is None:
        return None
    try:
        j = r.json()
        d = j["data"]["hk" + code]
        arr = d.get("qfqday") or d.get("day")
        return pd.DataFrame([(x[0], float(x[2])) for x in arr], columns=["date", "px"])
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ L2


def l2_percentile(code, cache: pd.DataFrame | None = None):
    """历史 PB/PE 分位（自建序列）。

    优先用 out/pct_cache.csv 缓存：行情源（腾讯 WAF / 东财 push2）会限流，
    每次重抓既慢又容易失败。缓存缺该 code 时才回源计算。
    """
    if cache is not None and code in set(cache.code):
        row = cache[cache.code == code].iloc[0]
        if pd.notna(row.get("pb_pct_8y")):
            return {"l2_pb_pct_8y": row["pb_pct_8y"],
                    "l2_pe_pct_8y": row.get("pe_pct_8y")}
    px = l1_kline(code)
    fn = l1_annual(code)
    if px is None or fn is None or len(px) < 200 or len(fn) < 3:
        return {}
    px["date"] = pd.to_datetime(px.date)
    px = px.sort_values("date")
    fn = fn.assign(eff=fn.rd + LAG)
    m = pd.merge_asof(px, fn[["eff", "bps", "eps"]], left_on="date",
                      right_on="eff", direction="backward").dropna(subset=["bps"])
    m["pb"] = m.px * HKDCNY / m.bps
    m["pe"] = (m.px * HKDCNY / m.eps).where(m.eps > 0)

    def pct(s, cur):
        s = s.dropna()
        if len(s) < 100 or cur is None or cur <= 0:
            return None
        return round(float((s < cur).mean() * 100), 0)

    cur_pb = float(m.pb.iloc[-1])
    cur_pe = float(m.pe.iloc[-1]) if pd.notna(m.pe.iloc[-1]) else None
    return {"l2_pb_pct_8y": pct(m.pb, cur_pb),
            "l2_pe_pct_8y": pct(m.pe, cur_pe)}


def build(verbose: bool = True) -> pd.DataFrame:
    codes = list(UNIVERSE)
    pct_path = os.path.join(OUT, "pct_cache.csv")
    pct_cache = None
    if os.path.exists(pct_path):
        pct_cache = pd.read_csv(pct_path, dtype={"code": str})
        pct_cache["code"] = pct_cache["code"].str.zfill(5)
        if verbose:
            print(f"  使用分位缓存 {pct_path}（{len(pct_cache)} 条）", flush=True)
    q = l1_quotes(codes)
    rows = []
    for i, code in enumerate(codes, 1):
        cn, grp = UNIVERSE[code]
        f = q.get(code)
        px = float(f[3]) if f and f[3] else None
        rd, ann, d = l1_fin(code)

        r = {"code": code, "l1_name": cn, "l1_group": grp,
             "l1_price": px,
             "l1_asof": rd.strftime("%Y-%m-%d") if rd is not None else None}

        bps, eps = d.get("bps"), d.get("eps")
        per_oi = d.get("per_oi")
        # L2：确定性计算
        if px and bps:
            r["l2_pb"] = px * HKDCNY / bps
        if px and eps and eps != 0:
            r["l2_pe"] = px * HKDCNY / eps
        if px and per_oi and ann:
            r["l2_ps"] = px * HKDCNY / (per_oi * ann)
        if eps is not None and bps:
            r["l2_roe"] = eps / bps * 100      # 统一口径
        if d.get("gm") is not None:
            r["l2_gm"] = d["gm"]
        if d.get("yoy") is not None:
            r["l2_yoy"] = d["yoy"]
        r.update(l2_percentile(code, pct_cache))
        rows.append(r)
        if verbose and i % 10 == 0:
            print(f"  {i}/{len(codes)}", flush=True)
        time.sleep(0.15)

    df = pd.DataFrame(rows)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "l2.csv")
    df.to_csv(path, index=False, encoding="utf-8-sig")
    if verbose:
        print(f"wrote {path}  ({len(df)} rows)", flush=True)
    return df


if __name__ == "__main__":
    df = build()
    print(df.head(8).to_string(index=False))
