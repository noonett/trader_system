import json,re,math,numpy as np,pandas as pd
hits=json.load(open("research/data/hk/cbbc_hk_semis.json"))+json.load(open("research/data/hk/cbbc_hk_semis_old.json"))
def clean(s): return re.sub(r"<[^>]+>","",s or "")
SPOT={"01347":74.95,"00981":52.40}; HV={"01347":0.566,"00981":0.379}
rng=np.random.default_rng(5)
def path(S,sig,days,n=40000):
    z=rng.standard_normal((n,days)); lr=(-0.5*sig*sig)/252+sig*math.sqrt(1/252)*z
    return S*np.exp(np.cumsum(lr,axis=1))
def knock(S,buf,sig,days,n=40000):
    p=path(S,sig,days,n)
    if buf>0: return float((p.min(axis=1)<=S*(1-buf)).mean())
    return float((p.max(axis=1)>=S*(1+abs(buf))).mean())
rows=[]; seen=set()
for j in hits:
    u=j["ucode"]
    if u not in SPOT or j["code"] in seen: continue
    seen.add(j["code"])
    w=clean(j.get("wtype","")); cl=clean(j.get("calllv",""))
    m=re.search(r"([\d\.]+)港元.*?\(([\-\d\.]+)%\)",cl)
    if not m: continue
    lvl=float(m.group(1)); dist=float(m.group(2))
    buf=dist/100 if ("牛" in w) else -abs(dist)/100
    try: g=float(re.search(r"([\d\.]+)",clean(j.get("gearing",""))).group(1))
    except: g=float("nan")
    try: last=float(j.get("last"))
    except: last=float("nan")
    mm=re.search(r"([\d\.]+)%",clean(j.get("osp",""))); os_=float(mm.group(1)) if mm else float("nan")
    rows.append(dict(code=j["code"],u=u,type=w,lvl=lvl,dist=dist,buf=buf,g=g,os=os_,last=last,exp=clean(j.get("ldate","")),iss=j.get("issuer",""),
                     k20=knock(SPOT[u],buf,HV[u],20),k40=knock(SPOT[u],buf,HV[u],40)))
rows.append(dict(code=68265,u="01347",type="熊證",lvl=90.0,dist=20.08,buf=-0.2008,g=4.9,os=0.93,last=0.153,exp="2028-12-07",iss="BI",k20=0.185,k40=0.331))
df=pd.DataFrame(rows).drop_duplicates("code").sort_values(["u","type","lvl"])
df.to_csv("research/data/hk/cbbc_semis_verified.csv",index=False)
lines=["| 代码 | 标的 | 类型 | 收回价 | 距现价 | 杠杆 | 街货% | 现价 | 到期日 | 发行商 | 20日收回 | 40日收回 |","|---|---|---|---|---|---|---|---|---|---|---|---|"]
for _,r in df.iterrows():
    t="华虹" if str(r.u)=="01347" else "中芯"
    g="—" if r.g!=r.g else ("%g×"%r.g)
    last="—" if r.last!=r.last else ("%.3f"%r.last)
    lines.append("| %d | %s | %s | %g | %+.1f%% | %s | %.2f | %s | %s | %s | %.1f%% | %.1f%% |" % (int(float(r.code)),t,r.type,r.lvl,r.dist,g,r.os,last,r.exp,r.iss,r.k20*100,r.k40*100))
open("research/data/hk/cbbc_table.md","w",encoding="utf-8").write("\n".join(lines))
print("total products:",len(df)," 华虹:",len(df[df.u=="01347"])," 中芯:",len(df[df.u=="00981"]))
print("牛证:",len(df[df.type.str.contains("牛")])," 熊证:",len(df[df.type.str.contains("熊")]))
