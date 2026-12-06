import json,re,math,numpy as np
hits=json.load(open("research/data/hk/cbbc_hk_semis.json"))
def clean(s): return re.sub(r"<[^>]+>","",s or "")
SPOT={"01347":74.95,"00981":52.40}; HV={"01347":0.566,"00981":0.379}
rng=np.random.default_rng(5)
def knock(S,buf,sig,days,n=60000):
    b=S*(1-buf) if buf>0 else S
    z=rng.standard_normal((n,days)); lr=(-0.5*sig*sig)/252+sig*math.sqrt(1/252)*z
    p=S*np.exp(np.cumsum(lr,axis=1))
    if buf>0: return float((p.min(axis=1)<=b).mean())   # 牛证：向下收回
    return float((p.max(axis=1)>=S*(1+abs(buf))).mean()) # 熊证：向上收回
rows=[]
for j in hits:
    u=j["ucode"]; 
    if u not in SPOT: continue
    w=clean(j.get("wtype","")); cl=clean(j.get("calllv","")); st=clean(j.get("strike",""))
    m=re.search(r"([\d\.]+)港元.*?\(([\-\d\.]+)%\)",cl)
    if not m: continue
    lvl=float(m.group(1)); dist=float(m.group(2))
    buf=dist/100 if ("牛" in w) else -abs(dist)/100
    try: g=float(re.search(r"([\d\.]+)",clean(j.get("gearing",""))).group(1))
    except: g=float("nan")
    try: last=float(j.get("last"))
    except: last=float("nan")
    osclean=clean(j.get("osp",""))
    mm=re.search(r"([\d\.]+)%",osclean); os=float(mm.group(1)) if mm else float("nan")
    rows.append(dict(code=j["code"],u=u,type=w,lvl=lvl,dist=dist,buf=buf,g=g,os=os,last=last,exp=clean(j.get("ldate","")),iss=j.get("issuer",""),k20=knock(SPOT[u],buf,HV[u],20),k40=knock(SPOT[u],buf,HV[u],40)))
df=__import__("pandas").DataFrame(rows).sort_values(["u","type","lvl"])
import pandas as pd
pd.set_option("display.width",220)
print(df.assign(dist=df.dist.round(1),k20=(df.k20*100).round(1),k40=(df.k40*100).round(1)).drop(columns=["buf"]).to_string(index=False,float_format=lambda x:f"{x:,.2f}"))
df.to_csv("research/data/hk/cbbc_semis_verified.csv",index=False)
print("\nrows=",len(df))
