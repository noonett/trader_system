import numpy as np,pandas as pd
def load(n):
    d=pd.read_csv("research/data/hk/kline_"+n+".csv"); d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date").reset_index(drop=True)
    return d[["date","close"]].rename(columns={"close":n})
x=load("0981").merge(load("1347"),on="date"); x["r"]=x["0981"]/x["1347"]
r=x.r
print("比值 中芯/华虹: 当前 %.4f" % r.iloc[-1])
print("  250日均值 %.4f  中位 %.4f  min %.4f  max %.4f" % (r.tail(250).mean(),r.tail(250).median(),r.tail(250).min(),r.tail(250).max()))
print("  近60日 min %.4f max %.4f  近20日 min %.4f max %.4f" % (r.tail(60).min(),r.tail(60).max(),r.tail(20).min(),r.tail(20).max()))
print("  当前相对250日中位: %+.1f%%" % ((r.iloc[-1]/r.tail(250).median()-1)*100))
print("  若回到250日中位，比值需变动 %+.1f%%" % ((r.tail(250).median()/r.iloc[-1]-1)*100))
print()
# 华虹 12月 65 put 定价
import math
def N(z): return 0.5*(1+math.erf(z/math.sqrt(2)))
def bs(S,K,T,v,typ):
    d1=(math.log(S/K)+0.5*v*v*T)/(v*math.sqrt(T)); d2=d1-v*math.sqrt(T)
    return K*N(-d2)-S*N(-d1) if typ=="put" else S*N(d1)-K*N(d2)
S=74.95; T=75/365; iv=0.625
for K in (70,65,60):
    p=bs(S,K,T,iv,"put"); print("华虹 12月 %g put: 成本 %.2f (%.2f%%S) 保本 %.2f (%+.1f%%)" % (K,p,p/S*100,K-p,(K-p)/S*100-100))
