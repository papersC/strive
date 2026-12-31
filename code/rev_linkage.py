"""Ledger-only linkage: how identifying is the public profile of one pseudonym under the submitted and the revised data layout?"""
import json
from common import *
A=json.load(open(R+"agent_decisions.json")); kinds={}; prog={}; risk={}
for x in A["interventions"]: kinds.setdefault(x["sid"],set()).add(x["kind"]); risk[x["sid"]]=x["riskBps"]
for x in A["aid_requests"]: prog[x["sid"]]=(x["programme"],x["engagementBps"]>=5000 or x["programme"]==2)
z=pd.read_csv(R+"rev_test_scores.csv",index_col=0); raw={i:int(round(v*10000)) for i,v in z.p_raw.items()}
def rep(key,ids):
    c=pd.Series([str(key(i)) for i in ids]); n=c.map(c.value_counts()); return {"pseudonyms":len(c),"distinct_profiles":int(c.nunique()),"unique_share":float((n==1).mean()),"median_anonymity_set":float(n.median()),"min_anonymity_set":int(n.min())}
ids=sorted(kinds); o={}
o["submitted (exact score, type, shared pseudonym)"]=rep(lambda i:(sorted(kinds[i]),raw[i],prog.get(i)),ids)
o["type and shared pseudonym, no score"]=rep(lambda i:(sorted(kinds[i]),prog.get(i)),ids)
o["revised registry (number of plans only)"]=rep(lambda i:len(kinds[i]),ids)
o["revised vault (programme and outcome)"]=rep(lambda i:prog[i],sorted(prog))
P2=[i for i in prog if prog[i][0]==2]; o["attribute_disclosure_P2"]={"n":len(P2),"debtor_share":float(z.loc[P2].Debtor.mean()),"cohort_debtor_share":float(z.Debtor.mean())}
json.dump(o,open(R+"rev_linkage.json","w"),indent=1); print(json.dumps(o,indent=1))
