import json,pandas as pd
df=pd.DataFrame(json.load(open("research/data/hk/warrants_hk_semis.json")))
df=df[df.last==df.last]
s=df[(df.uc=="00981")&(df.typ=="認購")].sort_values("strike")
s=s[s.eg>0]
print(s[["code","strike","last","eg","iv","prem","ldate","delta"]].head(14).to_string(index=False,float_format=lambda x:f"{x:,.2f}"))
print("...")
s2=df[(df.uc=="01347")&(df.typ=="認購")].sort_values("strike")
s2=s2[s2.eg>0]
print("\n华虹 认购 最低行使价5只:")
print(s2[["code","strike","last","eg","iv","prem","ldate","delta"]].head(5).to_string(index=False,float_format=lambda x:f"{x:,.2f}"))
