import pandas as pd,numpy as np
d=pd.read_csv("research/data/hk/options/hkex_YOF_hkex_dqec_20261016.csv")
d["days"]=(pd.to_datetime(d.expiry)-pd.Timestamp("2026-10-16")).dt.days
print("长飞 期权链概览 (S=124)")
for e in sorted(d.expiry.unique()):
    s=d[d.expiry==e]; c=s[s.type=="call"]; p=s[s.type=="put"]
    print("  %s (%3dd): 行权价 %d | CallOI %5.0f  PutOI %5.0f | CallVol %5.0f PutVol %5.0f" % (e,int(s.days.iloc[0]),len(set(s.strike)),c.oi.fillna(0).sum(),p.oi.fillna(0).sum(),c.volume.fillna(0).sum(),p.volume.fillna(0).sum()))
print()
print("美团 期权链概览 (S=75.7)")
d2=pd.read_csv("research/data/hk/options/hkex_MET_hkex_dqec_20261016.csv")
d2["days"]=(pd.to_datetime(d2.expiry)-pd.Timestamp("2026-10-16")).dt.days
for e in sorted(d2.expiry.unique())[:4]:
    s=d2[d2.expiry==e]; c=s[s.type=="call"]; p=s[s.type=="put"]
    print("  %s (%3dd): CallOI %5.0f PutOI %5.0f | 最大OI档 %s" % (e,int(s.days.iloc[0]),c.oi.fillna(0).sum(),p.oi.fillna(0).sum(),
      " ".join("K%g(C%d/P%d)"%(k,int(r.get("call",0)),int(r.get("put",0))) for k,r in s.groupby(["strike","type"]).oi.sum().unstack(fill_value=0).assign(t=lambda x:x.sum(axis=1)).sort_values("t",ascending=False).head(3).iterrows())))
