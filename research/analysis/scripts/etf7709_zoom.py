import numpy as np, pandas as pd
w = pd.read_csv("research/data/hk/kline_7709.csv")
h = pd.read_csv("research/data/hk/skhynix_000660.csv", header=0, names=["date","close"])
w["date"] = pd.to_datetime(w["date"]).dt.strftime("%Y-%m-%d")
h["date"] = pd.to_datetime(h["date"].astype(str), format="%Y%m%d").dt.strftime("%Y-%m-%d")
h["close"]=h["close"].astype(float); w["close"]=w["close"].astype(float); w["high"]=w["high"].astype(float); w["low"]=w["low"].astype(float)
df=w.merge(h,on="date",suffixes=("_w","_h")).sort_values("date").reset_index(drop=True)
df["rw"]=df.close_w.pct_change()*100; df["rh"]=df.close_h.pct_change()*100
df["mult"]=df.rw/df.rh
print("=== Hynix 52周高点 ===")
print(df.loc[df.close_h.idxmax(),["date","close_h"]].to_dict())
print("\n=== 2026-07-24 ~ 08-05 ===")
print(df[(df.date>="2026-07-24")&(df.date<="2026-08-05")][["date","close_h","rh","close_w","rw","mult"]].to_string(index=False,float_format=lambda x:f"{x:,.1f}"))
print("\n=== 2026-08-17 ~ 08-24 ===")
print(df[(df.date>="2026-08-17")&(df.date<="2026-08-24")][["date","close_h","rh","close_w","rw","mult"]].to_string(index=False,float_format=lambda x:f"{x:,.1f}"))
print("\n=== 2026-10-08 ~ 10-16 (最近) ===")
print(df[df.date>="2026-10-08"][["date","close_h","rh","close_w","rw","mult"]].to_string(index=False,float_format=lambda x:f"{x:,.1f}"))
print("\n=== 倍数分布 (|rh|>5% 的日子) ===")
sub=df[df.rh.abs()>5]
print("  n=%d  中位数=%.2f  均值=%.2f  p10=%.2f  p90=%.2f" % (len(sub), sub.mult.median(), sub.mult.mean(), sub.mult.quantile(.1), sub.mult.quantile(.9)))