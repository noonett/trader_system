import numpy as np, pandas as pd
def load_etf():
    d=pd.read_csv("research/data/hk/kline_7709.csv")
    d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date").reset_index(drop=True)
    for c in ("open","close","high","low"): d[c]=d[c].astype(float)
    d["amount"]=d["amount"].astype(float)
    return d
w=load_etf()
print("7709 n=%d  %s -> %s" % (len(w),w.date.iloc[0].date(),w.date.iloc[-1].date()))
print("平均日振幅 (H-L)/C = %.2f%% | 中位数 %.2f%%" % (((w.high-w.low)/w.close*100).mean(), ((w.high-w.low)/w.close*100).median()))

w["pc"]=w.close.shift(1)
w["low_dd"]=w.low/w.pc-1
w["oc"]=w.close/w.open-1
w["intraday_rebound"]=w.close/w.low-1
print("\n=== 日内“接货”：在相对昨收 -x% 处买入，收盘平仓 ===")
print("  阈值   触发天数   胜率    均值     中位数    最差     最好")
for x in (0.03,0.05,0.08,0.10,0.15):
    m=w.low_dd<=-x
    if m.sum()==0: continue
    entry=w.pc[m]*(1-x); ret=(w.close[m]/entry-1)
    print("  -%2.0f%%   %5d    %5.1f%%  %+6.2f%%  %+6.2f%%  %+7.2f%%  %+6.2f%%" % (x*100,m.sum(),(ret>0).mean()*100,ret.mean()*100,ret.median()*100,ret.min()*100,ret.max()*100))

print("\n=== 对照：无条件下从开盘持到收盘 ===")
print("  胜率 %.1f%% | 均值 %+.2f%% | 中位数 %+.2f%%" % ((w.oc>0).mean()*100,w.oc.mean()*100,w.oc.median()*100))
print("\n=== 对照：无条件下从收盘持到收盘（隔夜+日内）===")
r=w.close.pct_change().dropna()
print("  胜率 %.1f%% | 均值 %+.2f%% | 中位数 %+.2f%%" % ((r>0).mean()*100,r.mean()*100,r.median()*100))

print("\n=== “低点之后到收盘”的反弹幅度（上限参考，非可执行）===")
print("  均值 %+.2f%% | 中位数 %+.2f%% | p25 %+.2f%% | p75 %+.2f%%" % (w.intraday_rebound.mean()*100,w.intraday_rebound.median()*100,w.intraday_rebound.quantile(.25)*100,w.intraday_rebound.quantile(.75)*100))

print("\n=== 分区间 ===")
for a,b in [("2025-10-16","2026-06-22"),("2026-06-23","2026-09-30"),("2026-10-01","2026-10-16")]:
    s=w[(w.date>=a)&(w.date<=b)]
    m=s.low_dd<=-0.05
    if m.sum():
        entry=s.pc[m]*0.95; ret=s.close[m]/entry-1
        print("  %s~%s: 触发 %d 次, -5%%接货胜率 %.0f%%, 均值 %+.2f%%" % (a,b,m.sum(),(ret>0).mean()*100,ret.mean()*100))