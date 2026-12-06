import json,pandas as pd
df=pd.DataFrame(json.load(open("research/data/hk/warrants_hk_semis.json")))
df=df[df.last==df.last]
pd.set_option("display.width",240)
for u,typ in [("00981","認購"),("01347","認購"),("01347","認沽"),("00981","認沽")]:
    spot = 74.95 if u=="01347" else 52.40
    s=df[(df.uc==u)&(df.typ==typ)].sort_values("prem").head(6)
    print("\n=== %s %s 溢价最低6只 (spot %.2f) ===" % (u,typ,spot))
    print(s[["code","name","strike","last","eg","iv","prem","osp","ldate","iss","delta"]].to_string(index=False,float_format=lambda x:f"{x:,.2f}"))
