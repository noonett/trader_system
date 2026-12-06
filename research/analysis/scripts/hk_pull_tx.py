import json, time, urllib.request
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
def tx(code, n=700):
    u=f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,{n},qfq"
    j=json.loads(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=25).read().decode())
    d=j["data"][code]
    k=d.get("qfqday") or d.get("day")
    return k
todo=[("0700","hk00700"),("3690","hk03690"),("9618","hk09618"),("1024","hk01024"),
      ("0992","hk00992"),("2382","hk02382"),("0285","hk00285"),("1888","hk01888"),
      ("512480","sh512480"),("588000","sh588000"),("159995","sz159995")]
for name,code in todo:
    try:
        k=tx(code)
        rows=["date,open,close,high,low,volume"]
        for r in k: rows.append(",".join(str(x) for x in r[:6]))
        open(f"research/data/hk/kline_{name}.csv","w",encoding="utf-8").write("\n".join(rows))
        print(name,"ok",len(k),"last",k[-1][:5])
    except Exception as e:
        print(name,"ERR",str(e)[:50])
    time.sleep(1.0)