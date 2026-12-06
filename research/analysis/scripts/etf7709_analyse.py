import numpy as np, pandas as pd
pd.set_option("display.width", 200)

w = pd.read_csv("research/data/hk/kline_7709.csv")
h = pd.read_csv("research/data/hk/skhynix_000660.csv", header=0, names=["date","close"])
w["date"] = pd.to_datetime(w["date"]).dt.strftime("%Y-%m-%d")
h["date"] = pd.to_datetime(h["date"].astype(str), format="%Y%m%d").dt.strftime("%Y-%m-%d")
h["close"] = h["close"].astype(float)
w["close"] = w["close"].astype(float); w["high"]=w["high"].astype(float); w["vol"]=w["vol"] if "vol" in w else w["volume"]
df = w.merge(h, on="date", suffixes=("_w","_h")).sort_values("date").reset_index(drop=True)
print("aligned n=%d  %s -> %s" % (len(df), df.date.iloc[0], df.date.iloc[-1]))
print("7709 first close=%.3f  last=%.3f" % (df.close_w.iloc[0], df.close_w.iloc[-1]))
print("Hynix first=%.0f  last=%.0f" % (df.close_h.iloc[0], df.close_h.iloc[-1]))

rw = np.log(df.close_w).diff()
rh = np.log(df.close_h).diff()
d = pd.DataFrame({"date":df.date, "rw":rw, "rh":rh}).dropna()
d["naive2x"] = np.exp(2*d.rh)-1
d["actual"] = np.exp(d.rw)-1
d["gap"] = d.actual - d.naive2x

print("\n--- 单日: 2x 拟合检查（挑最大偏离日）---")
big = d.reindex(d["gap"].abs().sort_values(ascending=False).index).head(8)
print(big.assign(rw=lambda x:(np.exp(x.rw)-1)*100, rh=lambda x:(np.exp(x.rh)-1)*100,
                 naive2x=lambda x:x.naive2x*100, actual=lambda x:x.actual*100, diff=lambda x:x["gap"]*100)
      [["date","rh","naive2x","actual","diff"]].to_string(index=False, float_format=lambda v:f"{v:,.2f}"))

b, a = np.polyfit(d.rh, d.rw, 1)
corr = d.rh.corr(d.rw)
print("\n--- 日频回归: r_7709 = %.3f + %.3f * r_hynix ; corr=%.3f ; R2=%.3f ; n=%d" % (a, b, corr, corr**2, len(d)))
print("   日均跟踪差 (实际-2x) = %.1f bp/日  → 年化 %.1f%%（复利口径）" % (d["gap"].mean()*1e4, ((1+d["gap"].mean())**252-1)*100))
print("   跟踪差标准差 = %.2f%%/日" % (d["gap"].std()*100))
print("   累计: 7709 %.1f%% | 2x朴素 %.1f%% | 差 %.1f pp" % ((np.exp(d.rw.sum())-1)*100, (np.exp(2*d.rh.sum())-1)*100, ((np.exp(d.rw.sum())-1)-(np.exp(2*d.rh.sum())-1))*100))

print("\n--- 回撤与恢复 ---")
w2 = w.sort_values("date").reset_index(drop=True)
peak_i = w2.close.idxmax()
print("   最高收盘 %.2f (%s) → 现价 %.2f，回撤 %.1f%%" % (w2.close[peak_i], w2.date[peak_i], w2.close.iloc[-1], (w2.close.iloc[-1]/w2.close[peak_i]-1)*100))
print("   最高盘中 %.2f" % w2.high.max())
for tgt_mult in (1.5, 2, 5, 8):
    need_w = w2.close.iloc[-1]*tgt_mult/w2.close.iloc[-1]-1
    # 2x 无衰减近似: (1+r)^2 = 1+need
    import math
    r_need = math.sqrt(1+need_w)-1
    print("   7709 要涨 %.0f%%（到 %.2f）→ 标的需涨约 %.1f%%（无衰减近似，实际更高）" % (need_w*100, w2.close.iloc[-1]*(1+need_w), r_need*100))

print("\n--- 成交 ---")
print("   近5日均额 %.2f 亿HKD | 近20日均额 %.2f 亿HKD | 10/15 单日额 %.2f 亿" % (
    (w2.amount.astype(float).tail(5).mean()/1e8), (w2.amount.astype(float).tail(20).mean()/1e8),
    (w2[w2.date=="2026-10-15"].amount.astype(float).iloc[0]/1e8)))