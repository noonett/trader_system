import json, time, urllib.request, urllib.parse, os
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
todo={"0700":"116.00700","3690":"116.03690","9618":"116.09618","1024":"116.01024","0992":"116.00992",
      "2382":"116.02382","0285":"116.00285","1888":"116.01888","9618b":"116.09618",
      "512480":"1.512480","588000":"1.588000","159995":"0.159995","931743":"2.931743"}
for name,secid in todo.items():
    for att in range(3):
        try:
            q=dict(secid=secid,fields1="f1,f2,f3,f4,f5,f6",fields2="f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                   klt="101",fqt="1",beg="20240101",end="20500101",lmt="10000")
            u="https://push2his.eastmoney.com/api/qt/stock/kline/get?"+urllib.parse.urlencode(q)
            j=json.loads(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=30).read().decode())
            d=j.get("data")
            if not d: print(name,"NO DATA"); break
            open(f"research/data/hk/kline_{name}.csv","w",encoding="utf-8").write("date,open,close,high,low,volume,amount,amplitude,pct_chg,turnover,pe\n"+"\n".join(d["klines"]))
            print(name,"ok",len(d["klines"]),d["klines"][-1][:28]); break
        except Exception as e:
            print(name,"err",att,str(e)[:40]); time.sleep(1.2)
    time.sleep(0.6)