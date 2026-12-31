"""Sensitivity of Programme 1 acceptance to the engagement distribution, with calibrated eligibility."""
import json
from common import *
from scipy import stats
z=pd.read_csv(R+"rev_test_scores.csv",index_col=0); need=((z.Debtor==1)|(z["Tuition fees up to date"]==0)).values; hold=(z["Scholarship holder"]==1).values
out={}
for sc in ("raw","isotonic"):
    p=z["p_"+sc].values; P2=need&(p>=.7)&(z.Debtor==1).values; P1=(need|hold)&(p>=.6)&~P2; n=int(P1.sum()); y=z.y.values
    o={"P1":n,"P2":int(P2.sum()),"P1_prec":float(y[P1].mean()),"P2_prec":float(y[P2].mean()),"dist":{}}
    for nm,a,b,rho in [("Beta(4,3)",4,3,0),("Beta(2,2)",2,2,0),("Beta(3,4)",3,4,0),("Beta(2,5)",2,5,0),("Beta(8,6)",8,6,0),("Beta(1,1)",1,1,0),("OULAD fit",.697,.788,0),("OULAD fit, risk-correlated",.697,.788,-.35),("OULAD high-risk fit",1.139,2.281,0)]:
        rng=np.random.default_rng(7); r=2*np.sin(np.pi*rho/6); u=stats.norm.ppf((stats.rankdata(z.p_raw)-.5)/len(z)); c=[]
        for _ in range(2000):
            e=stats.beta.ppf(stats.norm.cdf(r*u+np.sqrt(1-r*r)*rng.standard_normal(len(z))),a,b)[P1]; c.append([(e>=t).mean() for t in (.4,.5,.6)])
        c=np.array(c); o["dist"][nm]={"mean":a/(a+b),**{f"accept_{t}":[float(c[:,i].mean()),float(np.percentile(c[:,i],2.5)),float(np.percentile(c[:,i],97.5))] for i,t in enumerate((.4,.5,.6))}}
    out[sc]=o
json.dump(out,open(R+"rev_engagement.json","w"),indent=1); print(json.dumps(out,indent=None))
