import re,json,urllib.request,concurrent.futures as cf
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
pat=re.compile(r"([\d\.]+)\|(認購|認沽)\|(\d{5})\|([^|]+)\|([\d\.]+)\|([+\-][\d\.]+%)\|(\d{2}/\d{2}/\d{4})\|(價內|價外|貼價)")
rows={}
for name,code in [("1347","1347"),("0981","981")]:
    u=f"https://www.etnet.com.hk/mobile/tc/stocks/quote_warrant.php?code={code}"
    c=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=30).read().decode("utf-8","replace")
    txt=re.sub(r"<[^>]+>","|",c); txt=re.sub(r"\|+","|",txt)
    ms=pat.findall(txt)
    seen={}
    for m in ms:
        seen[m[2]]=dict(strike=float(m[0]),typ=m[1],code=m[2],name=m[3],last=float(m[4]),chg=m[5],exp=m[6],itm=m[7],u=name)
    rows.update(seen)
    print(name,"parsed",len(seen))
def get(c):
    u=f"https://citiwarrants.com/tc/data/json/json_terms_detail/code/{c}/realtime/1"
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,"X-Requested-With":"XMLHttpRequest"}),timeout=8)
        return c,json.loads(r.read().decode("utf-8","replace"))
    except Exception: return c,None
out=[]
with cf.ThreadPoolExecutor(max_workers=24) as ex:
    for c,j in ex.map(get,list(rows.keys())):
        d=rows[c]
        if j and j.get("ucode"):
            d["egearing"]=re.sub(r"<[^>]+>","",j.get("egearing",""))
            d["iv"]=re.sub(r"<[^>]+>","",j.get("iv",""))
            d["osp"]=re.sub(r"<[^>]+>","",j.get("osp",""))
            d["premium"]=j.get("premium","")
            d["issuer"]=j.get("issuer","")
            d["delta"]=j.get("delta2","")
            d["cratio"]=j.get("cratio","")
        else:
            d["egearing"]="N/A"; d["iv"]=""; d["osp"]=""; d["premium"]=""; d["issuer"]=""; d["delta"]=""; d["cratio"]=""
        out.append(d)
json.dump(out,open("research/data/hk/warrants_hk_semis.json","w"),ensure_ascii=False,indent=1)
import pandas as pd
df=pd.DataFrame(out)
print("total",len(df))
for u in ("1347","0981"):
    s=df[df.u==u]
    print("\n=== ",u," 认购",len(s[s.typ=="認購"]),"认沽",len(s[s.typ=="認沽"]))
    print(s.groupby("typ").agg(n=("code","count")).to_string())
