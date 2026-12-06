import numpy as np, pandas as pd, os
names=["1347","0981","0522","1385","6809","0763","1810","9988","2382","0992","0285","2018","1888","0700","3690","9618","1024","512480","588000","159995","3033","2800"]
print("名称     收盘     20日ADT(百万)   52周低      低点日期      离低点")
for n in names:
    p=f"research/data/hk/kline_{n}.csv"
    if not os.path.exists(p): continue
    d=pd.read_csv(p); d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date")
    for c in ("close","low","volume"): d[c]=d[c].astype(float)
    adt=(d.volume*d.close).tail(20).mean()/1e6
    i=d.low.tail(252).idxmin()
    print("%-7s %8.2f  %12.1f  %9.2f  %s  %+8.1f%%" % (n,d.close.iloc[-1],adt,d.low[i],d.date[i].date(),(d.close.iloc[-1]/d.low[i]-1)*100))
print("\n=== 0992 / 1888 跳变检查（未复权近似：用 qfq 序列看单日 >25% 的跳变）===")
for n in ("0992","1888"):
    d=pd.read_csv(f"research/data/hk/kline_{n}.csv"); d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date")
    c=d.close.astype(float).values; dt=d.date.values
    for i in range(1,len(c)):
        ch=c[i]/c[i-1]-1
        if abs(ch)>0.25: print("  %s %s: %.2f -> %.2f (%+.1f%%)" % (n,str(dt[i])[:10],c[i-1],c[i],ch*100))