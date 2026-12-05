# -*- coding: utf-8 -*-
"""全市场认沽证扫描：找出「哪些标的可以用认沽证做空方向」。

解决什么问题：
    港股正股卖空受「港交所指定证券名单 + 借券」双重约束，
    但认沽证由投行发行，不需要借券，最大亏损=权利金。
    所以做空方向的可执行性，取决于「这个标的有没有流动的认沽证」。

腾讯行情的权证字段（实测 78 字段）：
    [3]  最新价     [44] 换股比率   [45] 行权价
    [46] 名称       [47] 到期日     [50] Delta
    [51] 有效杠杆   [63] 类型（QZ-PUT / QZ-CALL）

输出：
    out/puts_all.csv    全部认沽证
    out/put_cover.csv   按标的汇总的覆盖情况
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import time

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2 = os.path.join(OUT, "l2.csv")

S = requests.Session()
S.trust_env = False
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}
LO, HI = 10000, 40100
BATCH = 200


def batch(codes):
    try:
        r = S.get("https://qt.gtimg.cn/q=" + ",".join("hk" + c for c in codes),
                  headers=H, timeout=20, proxies={"http": None, "https": None})
        return r.text.split(";")
    except Exception:  # noqa: BLE001
        return []


def _f(v):
    try:
        return float(v)
    except Exception:  # noqa: BLE001
        return None


def scan(puts_only: bool = True) -> pd.DataFrame:
    rows = []
    today = dt.date.today()
    for start in range(LO, HI, BATCH):
        codes = [str(i) for i in range(start, start + BATCH)]
        for line in batch(codes):
            if '="' not in line:
                continue
            body = line.split('"')[1] if '"' in line else ""
            if not body:
                continue
            f = body.split("~")
            if len(f) < 64:
                continue
            typ = f[63]
            if puts_only and typ != "QZ-PUT":
                continue
            if not puts_only and typ not in ("QZ-PUT", "QZ-CALL"):
                continue
            name = f[46]
            code = f[2]
            px = _f(f[3])
            K = _f(f[45])
            ratio = _f(f[44])
            exp = f[47]
            if not px or px <= 0 or not K or not ratio or ratio <= 0:
                continue
            try:
                dte = (dt.date.fromisoformat(exp) - today).days
            except Exception:  # noqa: BLE001
                continue
            if dte <= 0:
                continue
            rows.append(dict(code=code, name=name, typ=typ, px=px, K=K,
                             ratio=ratio, exp=exp, dte=dte,
                             delta=_f(f[50]), eff_lev=_f(f[51])))
        time.sleep(0.08)
    return pd.DataFrame(rows)


def main():
    print("扫描全市场权证…", flush=True)
    d = scan()
    print(f"认沽证 {len(d)} 只", flush=True)
    os.makedirs(OUT, exist_ok=True)
    d.to_csv(os.path.join(OUT, "puts_all.csv"), index=False, encoding="utf-8-sig")

    # 按标的简称汇总（名称前缀，去掉发行商后缀）
    l2 = pd.read_csv(L2, dtype={"code": str})
    l2["code"] = l2.code.str.zfill(5)
    names = dict(zip(l2.code, l2.l1_name))
    flows = dict(zip(l2.code, l2.l1_turnover))

    # 权证用简称（腾讯/比迪/泡玛），L2 用全称（腾讯控股/比亚迪/泡泡玛特）
    # 先按发行商切出标的前缀，再用别名表映射到代码
    ISSUERS = ("摩通|摩利|法兴|汇丰|国君|中银|花旗|瑞银|法巴|信证|华泰|高盛|麦银|"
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

    def prefix(nm: str):
        m = re.match(r"^(.{2,3}?)(?:" + ISSUERS + r")", nm)
        return m.group(1) if m else None

    d["pfx"] = d.name.map(prefix)
    d["underlying"] = d.pfx.map(lambda x: ALIAS.get(x) if x else None)
    hit = d.underlying.notna().sum()
    print(f"能匹配到 L2 标的的：{hit}/{len(d)}", flush=True)

    cov = (d.dropna(subset=["underlying"])
             .groupby("underlying")
             .agg(n_puts=("code", "count"),
                  min_dte=("dte", "min"),
                  max_lev=("eff_lev", "max"))
             .reset_index())
    cov["name"] = cov.underlying.map(names)
    cov["turnover"] = cov.underlying.map(flows)
    cov = cov.sort_values("n_puts", ascending=False)
    cov.to_csv(os.path.join(OUT, "put_cover.csv"), index=False, encoding="utf-8-sig")

    print(f"\n有认沽证覆盖的标的：{len(cov)} 只", flush=True)
    print("\n覆盖最多（前 20）：", flush=True)
    print(cov.head(20)[["underlying", "name", "n_puts", "max_lev"]]
          .to_string(index=False), flush=True)

    # 与我账本里的看跌标的比对
    led_path = os.path.join(OUT, "ledger.json")
    if os.path.exists(led_path):
        with open(led_path, encoding="utf-8") as f:
            rows = json.load(f)
        downs = [r["target"] for r in rows if r["direction"] == "down"]
        covered = set(cov.underlying) & set(downs)
        print(f"\n账本看跌 {len(downs)} 只，其中有认沽证覆盖的：{len(covered)} 只")
        for c in downs:
            n = cov[c].n_puts if c in set(cov.underlying) else 0
            print(f"  {c} {names.get(c, '?')[:12]:14s} 认沽证 {n} 只")


if __name__ == "__main__":
    main()
