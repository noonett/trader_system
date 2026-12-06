import re,json,urllib.request,concurrent.futures as cf
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
pat=re.compile(r"([\d\.]+)\|(認購|認沽)\|(\d{5})\|([^|]+)\|")
rows={}
for name,code in [("1347","1347"),("0981","981")]:
    u=f"https://www.etnet.com.hk/mobile/tc/stocks/quote_warrant.php?code={code}"
    c=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=30).read().decode("utf-8","replace")
    t=re.sub(r"<[^>]+>","|",c); t=re.sub(r"\|+","|",t)
    n=0
    for m in pat.finditer(t):
        rows[m.group(3)]=dict(strike=float(m.group(1)),typ=m.group(2),code=m.group(3),name=m.group(4).strip(),u=name)
        n+=1
    print(name,"parsed",n)
def get(c):
    u=f"https://citiwarrants.com/tc/data/json/json_terms_detail/code/{c}/realtime/1"
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,"X-Requested-With":"XMLHttpRequest"}),timeout=8)
        return c,json.loads(r.read().decode("utf-8","replace"))
    except Exception: return c,None
def num(x):
    try: return float(re.sub(r"[^\d\.]","",str(x)) or "nan")
    except: return float("nan")
out=[]
with cf.ThreadPoolExecutor(max_workers=24) as ex:
    for c,j in ex.map(get,list(rows.keys())):
        d=dict(rows[c])
        if j and j.get("ucode"):
            d.update(uc=re.sub(r"<[^>]+>","",j.get("ucode","")),last=num(j.get("last")),eg=num(re.sub(r"<[^>]+>","",j.get("egearing",""))),
                     iv=num(re.sub(r"<[^>]+>","",j.get("iv",""))),prem=num(j.get("premium","")),osp=num(re.sub(r"<[^>]+>","",j.get("osp",""))),
                     cratio=num(j.get("cratio","")),ldate=re.sub(r"<[^>]+>","",j.get("ldate",""))[:10],iss=j.get("issuer",""),delta=num(j.get("delta2","")))
        out.append(d)
json.dump(out,open("research/data/hk/warrants_hk_semis.json","w"),ensure_ascii=False,indent=1)
ok=[d for d in out if d.get("last")==d.get("last")]
print("total rows",len(out),"有报价",len(ok))
import pandas as pd
df=pd.DataFrame(ok)
for u in ("01347","00981"):
    for typ in ("認購","認沽"):
        s=df[(df.uc==u)&(df.typ==typ)]
        if len(s): print(u,typ,"n=%d 杠杆中位 %.1f 最高 %.1f | 溢价中位 %.1f%% 最低 %.1f%%"%(
            len(s),s.eg.median(),s.eg.max(),s.prem.median(),s.prem.min()))
