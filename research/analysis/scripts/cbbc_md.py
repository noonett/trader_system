import pandas as pd
df=pd.read_csv("research/data/hk/cbbc_semis_verified.csv")
extra={"code":68265,"u":"01347","type":"熊證","lvl":90.0,"dist":20.08,"g":4.9,"os":0.93,"last":0.153,"exp":"2028-12-07","iss":"BI","k20":0.185,"k40":0.331}
df=pd.concat([df,pd.DataFrame([extra])],ignore_index=True).sort_values(["u","type","lvl"])
lines=["| 代码 | 标的 | 类型 | 收回价 | 距现价 | 杠杆 | 街货% | 现价 | 到期日 | 发行商 | 20日收回 | 40日收回 |","|---|---|---|---|---|---|---|---|---|---|---|---|"]
for _,r in df.iterrows():
    t="华虹" if str(r.u) in ("1347","01347") else "中芯"
    g="—" if (r.g!=r.g) else ("%g×"%r.g)
    last="—" if r.last!=r.last else ("%.3f"%r.last)
    lines.append("| %d | %s | %s | %g | %+.1f%% | %s | %.2f | %s | %s | %s | %.1f%% | %.1f%% |" % (r.code,t,r.type,r.lvl,r.dist,g,r.os,last,r.exp,r.iss,r.k20*100,r.k40*100))
open("research/data/hk/cbbc_table.md","w",encoding="utf-8").write("\n".join(lines))
print("rows",len(df))
