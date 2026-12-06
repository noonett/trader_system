import re,json,urllib.request,concurrent.futures as cf
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
u="https://www.etnet.com.hk/mobile/tc/stocks/quote_cbbc.php?code=6869"
c=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=30).read().decode("utf-8","replace")
t=re.sub(r"<[^>]+>","|",c); t=re.sub(r"\|+","|",t)
pat=re.compile(r"([\d\.]+)\|(牛|熊)\|(\d{5})\|([^|]+)\|")
rows={}
for m in pat.finditer(t):
    rows[m.group(3)]=dict(lvl=float(m.group(1)),typ=m.group(2),code=m.group(3),name=m.group(4).strip())
print("parsed",len(rows))
print("\\n".join("%s %s %s %s"%v for v in list(rows.values())[:5]))
def get(c):
    u=f"https://citiwarrants.com/tc/data/json/json_terms_detail/code/{c}/realtime/1"
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,"X-Requested-With":"XMLHttpRequest"}),timeout=8)
        return c,json.loads(r.read().decode("utf-8","replace"))
    except Exception: return c,None
out=[]
with cf.ThreadPoolExecutor(max_workers=16) as ex:
    for cd,j in ex.map(get,list(rows.keys())):
        d=dict(rows[cd])
        if j and j.get("ucode")=="06869":
            d["calllv"]=re.sub(r"<[^>]+>","",j.get("calllv","")); d["strike"]=re.sub(r"<[^>]+>","",j.get("strike",""))
            d["g"]=re.sub(r"<[^>]+>","",j.get("gearing","")); d["last"]=j.get("last"); d["osp"]=re.sub(r"<[^>]+>","",j.get("osp",""))
            d["exp"]=re.sub(r"<[^>]+>","",j.get("ldate",""))[:10]; d["iss"]=j.get("issuer","")
        out.append(d)
json.dump(out,open("research/data/hk/cbbc_yofc.json","w"),ensure_ascii=False,indent=1)
for d in sorted(out,key=lambda x:(x["typ"],x["lvl"])):
    if "calllv" in d: print(d["code"],d["typ"],d["calllv"],d["g"],d["osp"],d["last"],d["exp"],d["iss"])
