import numpy as np,pandas as pd
def load(n):
    d=pd.read_csv("research/data/hk/kline_"+n+".csv"); d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date").reset_index(drop=True)
    return d[["date","close"]].rename(columns={"close":n})
for a,b,lab in [("0981","1347","中芯/华虹"),("1347","3033","华虹/恒科ETF"),("0981","3033","中芯/恒科ETF")]:
    x=load(a).merge(load(b),on="date"); x["r"]=x[a]/x[b]
    r=x.r
    pct=(r.iloc[-1]>r).mean()*100
    z=(r.iloc[-1]-r.tail(250).mean())/r.tail(250).std()
    ra=x[a].pct_change(); rb=x[b].pct_change()
    corr60=ra.tail(60).corr(rb.tail(60)); corr250=ra.tail(250).corr(rb.tail(250))
    beta=np.polyfit(rb.tail(250),ra.tail(250),1)[0]
    print("%s  n=%d  当前比值 %.4f | 250日分位 %.0f%% | z=%.2f | 相关(60d)=%.2f (250d)=%.2f | beta=%.2f"
          %(lab,len(x),r.iloc[-1],pct,z,corr60,corr250,beta))
    for k in (5,20,60,120):
        print("    比值 %3d日变动 %+6.1f%% | %s %+6.1f%% | %s %+6.1f%%"%(k,(r.iloc[-1]/r.iloc[-1-k]-1)*100,a,(x[a].iloc[-1]/x[a].iloc[-1-k]-1)*100,b,(x[b].iloc[-1]/x[b].iloc[-1-k]-1)*100))
