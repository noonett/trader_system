import re,json,urllib.request,concurrent.futures as cf
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
u="https://www.etnet.com.hk/mobile/tc/stocks/quote_warrant.php?code=6869"
c=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=30).read().decode("utf-8","replace")
t=re.sub(r"<[^>]+>","|",c); t=re.sub(r"\|+","|",t)
pat=re.compile(r"([\d\.]+)\|(認購|認沽)\|(\d{5})\|([^|]+)\|")
rows={}
for m in pat.finditer(t):
    rows[m.group(3)]=dict(strike=float(m.group(1)),typ=m.group(2),code=m.group(3),name=m.group(4).strip())
print("parsed",len(rows),"calls",sum(1 for v in rows.values() if v["typ"]=="認購"),"puts",sum(1 for v in rows.values() if v["typ"]=="認沽"))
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
with cf.ThreadPoolExecutor(max_workers=20) as ex:
    for cd,j in ex.map(get,list(rows.keys())):
        d=dict(rows[cd])
        if j and j.get("ucode")=="06869":
            d.update(last=num(j.get("last")),eg=num(re.sub(r"<[^>]+>","",j.get("egearing",""))),iv=num(re.sub(r"<[^>]+>","",j.get("iv",""))),
                     prem=num(j.get("premium","")),cratio=num(j.get("cratio","")),ldate=re.sub(r"<[^>]+>","",j.get("ldate",""))[:10],iss=j.get("issuer",""),delta=num(j.get("delta2","")))
        out.append(d)
json.dump(out,open("research/data/hk/warrants_yofc.json","w"),ensure_ascii=False,indent=1)
import pandas as pd
df=pd.DataFrame([d for d in out if d.get("last")==d.get("last")])
pd.set_option("display.width",220)
for typ in ("認購","認沽"):
    s=df[df.typ==typ].sort_values("strike")
    print("\n=== 长飞 %s (%d 只有报价) 现价124 ===" % (typ,len(s)))
    print(s[["code","name","strike","last","eg","iv","prem","ldate","delta"]].head(10).to_string(index=False,float_format=lambda x:f"{x:,.2f}"))
