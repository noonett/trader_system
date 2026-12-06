import numpy as np, pandas as pd
w = pd.read_csv("research/data/hk/kline_7709.csv")
h = pd.read_csv("research/data/hk/skhynix_000660.csv", header=0, names=["date","close"])
w["date"] = pd.to_datetime(w["date"]).dt.strftime("%Y-%m-%d")
h["date"] = pd.to_datetime(h["date"].astype(str), format="%Y%m%d").dt.strftime("%Y-%m-%d")
h["close"] = h["close"].astype(float); w["close"] = w["close"].astype(float)
df = w.merge(h, on="date", suffixes=("_w","_h")).sort_values("date").reset_index(drop=True)
rw = np.log(df.close_w).diff(); rh = np.log(df.close_h).diff()

def beta(x, y):
    m = (~x.isna()) & (~y.isna())
    return np.polyfit(x[m], y[m], 1), m.sum()

print("=== 不同频率的 beta (r_7709 on r_hynix) ===")
b, n = beta(rh, rw); print("  日频:   slope=%.3f intercept=%.4f%% n=%d" % (b[0], b[1]*100, n))
# 5日不重叠
rw5 = (df.close_w/df.close_w.shift(5)).apply(np.log).dropna()
rh5 = (df.close_h/df.close_h.shift(5)).apply(np.log).dropna()
b5, n5 = beta(rh5, rw5); print("  5日:    slope=%.3f intercept=%.2f%% n=%d" % (b5[0], b5[1]*100, n5))
rw10 = (df.close_w/df.close_w.shift(10)).apply(np.log).dropna()
rh10 = (df.close_h/df.close_h.shift(10)).apply(np.log).dropna()
b10, n10 = beta(rh10, rw10); print("  10日:   slope=%.3f intercept=%.2f%% n=%d" % (b10[0], b10[1]*100, n10))
rw20 = (df.close_w/df.close_w.shift(20)).apply(np.log).dropna()
rh20 = (df.close_h/df.close_h.shift(20)).apply(np.log).dropna()
b20, n20 = beta(rh20, rw20); print("  20日:   slope=%.3f intercept=%.2f%% n=%d" % (b20[0], b20[1]*100, n20))

print("\n=== 滞后检验 ===")
for lag in (-2,-1,0,1,2):
    x = rh.shift(lag); b_, n_ = beta(x, rw)
    print("  lag=%+d: slope=%.3f corr=%.3f" % (lag, b_[0], x.corr(rw)))

print("\n=== 波动率对比 ===")
def hv(s,n): return s.tail(n).std(ddof=1)*np.sqrt(252)*100
for n in (10,20,60):
    print("  HV%d: 7709=%.1f%%  Hynix=%.1f%%  ratio=%.2f" % (n, hv(rw,n), hv(rh,n), hv(rw,n)/hv(rh,n)))

print("\n=== 分区间累计 ===")
for a,b_ in [("2026-06-22","2026-10-16"),("2026-10-09","2026-10-16"),("2025-12-01","2026-06-22")]:
    s = df[(df.date>=a)&(df.date<=b_)]
    rw_c = s.close_w.iloc[-1]/s.close_w.iloc[0]-1; rh_c = s.close_h.iloc[-1]/s.close_h.iloc[0]-1
    print("  %s→%s: 标的 %+.1f%% | 2x朴素 %+.1f%% | 7709 %+.1f%% | 差 %+.1fpp" % (a,b_,rh_c*100,((1+rh_c)**2-1)*100,rw_c*100,(rw_c-((1+rh_c)**2-1))*100))

print("\n=== 若从上市起完美 2x（日复利，无成本）应到哪 ===")
start_w = df.close_w.iloc[0]; start_h = df.close_h.iloc[0]
perfect = start_w
for i in range(1,len(df)):
    perfect *= 1 + 2*(df.close_h.iloc[i]/df.close_h.iloc[i-1]-1)
print("  实际 %.2f vs 完美2x %.2f (差 %.1f%%)  起点 %s 标的 %.0f→%.0f" % (df.close_w.iloc[-1], perfect, (df.close_w.iloc[-1]/perfect-1)*100, df.date.iloc[0], start_h, df.close_h.iloc[-1]))