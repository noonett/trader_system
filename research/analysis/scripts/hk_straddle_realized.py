import numpy as np, pandas as pd, math
def load(n):
    d=pd.read_csv(f"research/data/hk/kline_{n}.csv")
    d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date").reset_index(drop=True)
    d["close"]=d["close"].astype(float)
    return d
def absmove(d,n):
    s=d.close
    return (s/s.shift(n)-1).abs().dropna()
def straddle(sig,T): return 0.8*sig*math.sqrt(T)

for name,S,sig13,sig75,label in [("1347",74.95,0.60,0.625,"华虹"),("0981",52.40,0.389,0.400,"中芯"),("0763",19.47,0.319,0.410,"中兴")]:
    d=load(name)
    print("\n=== %s %s  S=%.2f ===" % (name,label,S))
    for n,sig,exp in [(13,sig13,"10/29"),(75,sig75,"12月")]:
        m=absmove(d,n)
        last250=m.tail(250); pre=m[(m.index>=0)].iloc[:-120]  # 粗略：剔除最近120个窗口
        cost=straddle(sig,n/365)*100
        print("  %2d日窗口(=%s): ATM跨式成本 %.1f%% | 近一年 |涨跌| 中位数 %.1f%% / 均值 %.1f%% | 过去(剔除最近120窗)中位数 %.1f%%"
              % (n,exp,cost,last250.median()*100,last250.mean()*100,pre.median()*100))
        print("      近一年中 |涨跌| > 跨式成本 的比例 = %.0f%%  (跨式买方胜率粗略估计)" % ((last250>cost/100).mean()*100))