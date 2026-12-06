import pandas as pd,numpy as np
d=pd.read_csv("research/data/hk/kline_6869.csv")
print("6869 kline cols:",list(d.columns)[:8],"n=",len(d))
d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date").reset_index(drop=True)
c=d.close.astype(float)
dd=c/c.rolling(60).max()-1
fr20=c.shift(-20)/c-1; fr10=c.shift(-10)/c-1
for thr in (-0.20,-0.30,-0.40,-0.50):
    m=dd<=thr
    idx=[i for i in range(len(d)) if m.iloc[i]]
    keep=[];last=-99
    for i in idx:
        if i-last>=20: keep.append(i); last=i
    x=fr20.iloc[keep].dropna()
    if len(x): print("DD<=%.0f%%: n=%d 20日均值 %+.1f%% 中位 %+.1f%% 胜率 %.0f%%" % (thr*100,len(x),x.mean()*100,x.median()*100,(x>0).mean()*100))
    else: print("DD<=%.0f%%: n=0" % (thr*100))
print("\n当前DD=%.1f%% | 近5日 %.1f%% | 近20日 %.1f%%" % (dd.iloc[-1]*100,(c.iloc[-1]/c.iloc[-6]-1)*100,(c.iloc[-1]/c.iloc[-21]-1)*100))
print("52周高 %.1f 低 %.1f 现价 %.1f" % (d.high.tail(252).max(),d.low.tail(252).min(),c.iloc[-1]))
