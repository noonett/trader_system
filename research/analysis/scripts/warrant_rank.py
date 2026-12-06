import json,pandas as pd,re
df=pd.DataFrame(json.load(open("research/data/hk/warrants_hk_semis.json")))
def num(x):
    try: return float(re.sub(r"[^\d\.]","",str(x)) or "nan")
    except: return float("nan")
df["eg"]=df.egearing.apply(num); df["ivn"]=df.iv.apply(num); df["osn"]=df.osp.apply(num); df["d"]=df.delta.apply(num)
df["prem"]=df.premium.apply(num)
pd.set_option("display.width",240)
for u,typ,spot in [("1347","認沽",74.95),("1347","認購",74.95),("0981","認沽",52.40),("0981","認購",52.40)]:
    s=df[(df.u==u)&(df.typ==typ)].copy()
    s["money"]=(s.strike/spot-1)*100
    s=s.sort_values("eg",ascending=False)
    print(f"\n=== {u} {typ} (spot {spot}) n={len(s)} | 实际杠杆: 中位 {s.eg.median():.1f} 最高 {s.eg.max():.1f} ===")
    print(s.head(8)[["code","name","strike","money","last","eg","ivn","osn","prem","exp","itm"]].to_string(index=False,float_format=lambda x:f"{x:,.1f}"))
