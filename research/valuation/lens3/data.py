# -*- coding: utf-8 -*-
"""lens3.data —— L1 采集 + L2 计算（全量港股）。

数据来源（全部本地缓存，可续跑）：
    out/universe.csv        全量标的清单（lens3.universe 生成）
    out/fin_cache/{code}.json    最新报告期财务（lens3.fin_cache 生成）
    out/kline_cache/{code}.csv   历史日线，Yahoo（lens3.klines 生成）
    out/fin_annual/{code}.json   年度财务序列（lens3.fin_cache --annual 生成）

输出 out/l2.csv：列名 l1_ 前缀为事实，l2_ 前缀为确定性计算。
"""
from __future__ import annotations

import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
FIN = os.path.join(OUT, "fin_cache")
FIN_A = os.path.join(OUT, "fin_annual")
KL = os.path.join(OUT, "kline_cache")
UNIV = os.path.join(OUT, "universe.csv")

FX_CNY = 6.6642
USDHKD_PEG = 7.78
HKDCNY = FX_CNY / USDHKD_PEG
LAG_DAYS = 90


def _load_json(p: str):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def _annual(code: str):
    return _load_json(os.path.join(FIN_A, f"{code}.json"))


def _kline(code: str):
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        if len(d) < 100:
            return None
        d["date"] = pd.to_datetime(d["date"])
        return d
    except Exception:  # noqa: BLE001
        return None


def pct_of_history(code: str, cur_pb: float | None) -> tuple[float | None, float | None]:
    """用「当前 PB」在自建历史 PB 序列中的位置算分位。缺年度数据则返回 (None, None)。"""
    ann = _annual(code)
    kl = _kline(code)
    if not ann or not kl or cur_pb is None or cur_pb <= 0:
        return None, None
    fn = pd.DataFrame(ann)
    if not len(fn):
        return None, None
    fn["eff"] = pd.to_datetime(fn["rd"]) + pd.Timedelta(days=LAG_DAYS)
    m = pd.merge_asof(kl.sort_values("date"), fn[["eff", "bps"]].sort_values("eff"),
                      left_on="date", right_on="eff", direction="backward")
    m = m.dropna(subset=["bps"])
    if len(m) < 100:
        return None, None
    hist = m.px * HKDCNY / m.bps
    return round(float((hist < cur_pb).mean() * 100), 0), len(hist)


def build(verbose: bool = True) -> pd.DataFrame:
    if not os.path.exists(UNIV):
        raise SystemExit("缺少 out/universe.csv，先运行：python -m lens3.universe")
    u = pd.read_csv(UNIV, dtype={"code": str})
    u = u[u.tradable == True].copy()  # noqa: E712
    u["code"] = u.code.str.zfill(5)

    rows = []
    for i, r in enumerate(u.itertuples(), 1):
        f = _load_json(os.path.join(FIN, f"{r.code}.json"))
        px = float(r.price) if pd.notna(r.price) else None
        rec = {"code": r.code, "l1_name": r.name, "l1_price": px,
               "l1_turnover": float(r.turnover) if pd.notna(r.turnover) else None}
        if not f or f.get("_empty") or f.get("_error"):
            rec["l2_note"] = "无财务数据"
            rows.append(rec)
            continue

        bps, eps = f.get("bps"), f.get("eps")
        per_oi = f.get("per_oi")
        ann_factor = {3: 4.0, 6: 2.0, 9: 4 / 3, 12: 1.0}.get(f.get("month", 12), 1.0)

        rec["l1_asof"] = f.get("report_date")
        if px and bps:
            rec["l2_pb"] = px * HKDCNY / bps
        if px and eps and eps != 0:
            rec["l2_pe"] = px * HKDCNY / eps
        if px and per_oi:
            rec["l2_ps"] = px * HKDCNY / (per_oi * ann_factor)
        if eps is not None and bps:
            rec["l2_roe"] = eps / bps * 100      # 统一口径，不用 ROE_AVG
        if f.get("gm") is not None:
            rec["l2_gm"] = f["gm"]
        if f.get("yoy") is not None:
            rec["l2_yoy"] = f["yoy"]

        p8, n = pct_of_history(r.code, rec.get("l2_pb"))
        rec["l2_pb_pct_8y"] = p8
        rec["l1_hist_days"] = n
        rows.append(rec)
        if verbose and i % 300 == 0:
            print(f"  {i}/{len(u)}", flush=True)

    df = pd.DataFrame(rows)
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "l2.csv")
    df.to_csv(p, index=False, encoding="utf-8-sig")

    if verbose:
        n = len(df)
        print(f"\n全量 {n} 只", flush=True)
        print(f"  有 PB      {df.l2_pb.notna().sum():5d}  ({df.l2_pb.notna().mean()*100:.0f}%)", flush=True)
        print(f"  有 ROE     {df.l2_roe.notna().sum():5d}  ({df.l2_roe.notna().mean()*100:.0f}%)", flush=True)
        print(f"  有 PB 分位 {df.l2_pb_pct_8y.notna().sum():5d}  "
              f"({df.l2_pb_pct_8y.notna().mean()*100:.0f}%)", flush=True)
        print(f"wrote {p}", flush=True)
    return df


if __name__ == "__main__":
    build()
