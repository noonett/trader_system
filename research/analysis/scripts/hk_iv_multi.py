import glob,math,numpy as np,pandas as pd
INFO={"MET":(75.70,0.312),"SNO":(57.70,0.395),"TRP":(315.0,0.241),"YOF":(124.0,0.979),"POP":(142.2,0.187),"WXB":(48.20,0.429)}
for cls,(S,hv) in INFO.items():
    fs=glob.glob("research/data/hk/options/hkex_"+cls+"_*.csv")
    d=pd.read_csv(fs[0]); d["days"]=(pd.to_datetime(d.expiry)-pd.Timestamp("2026-10-16")).dt.days
    d=d[d.days>=3]; e=sorted(d.expiry.unique())[0]; s=d[d.expiry==e]; T=s.days.iloc[0]/365
    c=s[s.type=="call"].set_index("strike"); p=s[s.type=="put"].set_index("strike")
    ivs={}
    for k in set(c.index)|set(p.index):
        v=[]
        if k in c.index and not pd.isna(c.loc[k,"iv"]): v.append(c.loc[k,"iv"])
        if k in p.index and not pd.isna(p.loc[k,"iv"]): v.append(p.loc[k,"iv"])
        if v: ivs[k]=sum(v)/len(v)
    ks=sorted(ivs); lo=[k for k in ks if k<=S]; hi=[k for k in ks if k>=S]
    atm=float("nan")
    if lo and hi:
        k1,k2=lo[-1],hi[0]; atm=ivs[k1] if k1==k2 else ivs[k1]+(ivs[k2]-ivs[k1])*(S-k1)/(k2-k1)
    coi=c["oi"].fillna(0).sum(); poi=p["oi"].fillna(0).sum()
    by=s.groupby(["strike","type"])["oi"].sum().unstack(fill_value=0); by["t"]=by.sum(axis=1)
    top=by.sort_values("t",ascending=False).head(3)
    print(cls,"S=%.2f"%S,"exp",e,int(s.days.iloc[0]),"ATM_IV=%.1f"%atm,"HV=%.1f"%(hv*100),"IV/HV=%.2f"%(atm/100/hv),"strad=%.1f%%"%(0.8*atm/100*math.sqrt(T)*100),"P/C=%.2f"%((poi/coi) if coi else 0))
    print("   topOI:"," ".join("K%g(C%d/P%d)"%(k,int(r.get("call",0)),int(r.get("put",0))) for k,r in top.iterrows()))
