import json,urllib.request,concurrent.futures as cf,time
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
def get(c):
    u="https://citiwarrants.com/tc/data/json/json_terms_detail/code/%d/realtime/1"%c
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,"X-Requested-With":"XMLHttpRequest"}),timeout=3)
        j=json.loads(r.read().decode("utf-8","replace"))
        return c,j
    except Exception: return c,None
targets={"01347","00981"}
hits=[]; t0=time.time()
with cf.ThreadPoolExecutor(max_workers=64) as ex:
    futs=[ex.submit(get,c) for c in range(50000,63000)]
    for i,f in enumerate(cf.as_completed(futs)):
        c,j=f.result()
        if j and j.get("ucode") in targets: hits.append(j)
        if i%3000==0: print("progress",i,"hits",len(hits),"%.0fs"%(time.time()-t0),flush=True)
json.dump(hits,open("research/data/hk/cbbc_hk_semis_old.json","w"),ensure_ascii=False)
print("DONE old-range hits=",len(hits),"%.0fs"%(time.time()-t0))
for j in hits: print(j["code"],j["ucode"],j["wtype"][:20],j.get("calllv"),j.get("last"),j.get("ldate"))
