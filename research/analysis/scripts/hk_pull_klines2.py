import json, os, time, urllib.request, urllib.parse
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
OUT = "research/data/hk"
todo = {"1810":"116.01810","2382":"116.02382","A_688347":"1.688347","A_688981":"1.688981","A_000063":"0.000063","HSTECH":"100.HSTECH","2018":"116.02018"}
for name, secid in todo.items():
    for attempt in range(3):
        try:
            q = dict(secid=secid, fields1="f1,f2,f3,f4,f5,f6", fields2="f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61", klt="101", fqt="1", beg="20240101", end="20500101", lmt="10000")
            url = "https://push2his.eastmoney.com/api/qt/stock/kline/get?" + urllib.parse.urlencode(q)
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            j = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))
            d = j.get("data")
            if not d: print(name, "NO DATA"); break
            open(os.path.join(OUT, "kline_%s.csv" % name), "w", encoding="utf-8").write("date,open,close,high,low,volume,amount,amplitude,pct_chg,turnover,pe\n" + "\n".join(d["klines"]))
            print(name, "ok n=%d last=%s" % (len(d["klines"]), d["klines"][-1][:30])); break
        except Exception as e:
            print(name, "attempt%d ERR %s" % (attempt, e)); time.sleep(1.5)
    time.sleep(1.0)