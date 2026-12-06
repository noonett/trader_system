import glob, os, numpy as np, pandas as pd
def load(p):
    d=pd.read_csv(p)
    if "amount" not in d.columns:
        d["amount"]=np.nan
    d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date").reset_index(drop=True)
    for c in ("open","close","high","low"): d[c]=d[c].astype(float)
    return d
names=["1347","0981","0522","1385","6809","0763","1810","9988","2382","0992","0285","2018","1888","0700","3690","9618","1024","512480","588000","159995","3033","2800"]
rows=[]
for n in names:
    p=f"research/data/hk/kline_{n}.csv"
    if not os.path.exists(p): continue
    d=load(p); c=d.close.values
    if len(c)<120: continue
    r=np.diff(np.log(c)); hv=lambda k: np.std(r[-k:],ddof=1)*np.sqrt(252)*100
    hi=d.high.tail(252).max(); lo=d.low.tail(252).min()
    tr=pd.concat([d.high-d.low,(d.high-d.close.shift()).abs(),(d.low-d.close.shift()).abs()],axis=1).max(axis=1)
    atr=tr.tail(14).mean()/c[-1]*100
    delta=np.diff(c); up=np.where(delta>0,delta,0); dn=np.where(delta<0,-delta,0)
    au=pd.Series(up).ewm(alpha=1/14,adjust=False).mean().iloc[-1]; ad=pd.Series(dn).ewm(alpha=1/14,adjust=False).mean().iloc[-1]
    rsi=100-100/(1+au/max(ad,1e-12))
    adt=np.nanmean(d.amount.tail(20))/1e6 if d.amount.notna().any() else np.nan
    # 回撤后的基准率（去重叠，20日前瞻）
    ddser=pd.Series(c)/pd.Series(c).rolling(60).max()-1
    fr=pd.Series(c).shift(-20)/pd.Series(c)-1
    idx=[i for i in range(len(d)) if ddser.iloc[i]<=-0.20]
    keep=[]; last=-99
    for i in idx:
        if i-last>=20: keep.append(i); last=i
    sub=pd.DataFrame({"date":d.date.iloc[keep],"ret":fr.iloc[keep]}).dropna()
    s26=sub[(sub.date>="2026-01-01")]
    rows.append(dict(name=n,last=str(d.date.iloc[-1].date()),close=c[-1],
        d1=(c[-1]/c[-2]-1)*100,d5=(c[-1]/c[-6]-1)*100,d20=(c[-1]/c[-21]-1)*100,d60=(c[-1]/c[-61]-1)*100,
        dd=(c[-1]/hi-1)*100,offlow=(c[-1]/lo-1)*100,hv20=hv(20),hv60=hv(60),atr=atr,rsi=rsi,adt=adt,
        vsma20=(c[-1]/c[-20:].mean()-1)*100,
        base_n26=len(s26),base26=s26.ret.mean()*100 if len(s26) else np.nan,
        base_win26=(s26.ret>0).mean()*100 if len(s26) else np.nan))
df=pd.DataFrame(rows).sort_values("dd")
pd.set_option("display.width",260); pd.set_option("display.max_columns",40)
print(df.to_string(index=False,float_format=lambda x:f"{x:,.1f}"))
df.to_csv("research/data/hk/screen_2026-10-16.csv",index=False)