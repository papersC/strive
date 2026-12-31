"""Revision experiments: additional group-fairness metrics, mitigation and stage-by-stage audit of the pipeline (20 random 80/20 splits)."""
import json
from scipy import stats
from common import *
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_predict
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import roc_auc_score, f1_score
ATT={"gender":"gender_g","age":"age_g","scholarship":"schol_g","age x scholarship":"age_schol"}
D["age_schol"]=D.age_g+"|"+D.schol_g; SENS=["Gender","Age at enrollment","Nacionality","Marital status","International"]
GRID=np.linspace(.05,.95,181); NS=20
skf=lambda s: StratifiedKFold(5,shuffle=True,random_state=s)
def scores(tr,te,cols,seed,w=None):
    """raw and isotonic scores on test and, out of fold, on train."""
    y=D.y[tr]; mk=lambda: pipe(cols)
    if w is None:
        o=cross_val_predict(mk(),D.loc[tr,cols],y,cv=skf(seed),method="predict_proba")[:,1]; p=mk().fit(D.loc[tr,cols],y).predict_proba(D.loc[te,cols])[:,1]
    else:
        o=np.zeros(len(tr)); 
        for a,b in skf(seed).split(tr,y): o[b]=mk().fit(D.loc[tr[a],cols],y.iloc[a],m__sample_weight=w[a]).predict_proba(D.loc[tr[b],cols])[:,1]
        p=mk().fit(D.loc[tr,cols],y,m__sample_weight=w).predict_proba(D.loc[te,cols])[:,1]
    from sklearn.isotonic import IsotonicRegression
    iso=IsotonicRegression(out_of_bounds="clip",y_min=0.001,y_max=0.999).fit(o,y)
    return o,p,iso.predict(o),iso.predict(p)
def metrics(z,flag,cal):
    r={}
    for a,c in ATT.items():
        G=[]
        for v,s in z.groupby(c):
            f=flag[z[c].values==v]; y=s.y.values; q=cal[z[c].values==v]
            G.append((f.mean(),f[y==1].mean(),f[y==0].mean(),y[f].mean() if f.any() else np.nan,ece(y,q)))
        G=np.array(G); gap=lambda i: float(np.nanmax(G[:,i])-np.nanmin(G[:,i]))
        r[a]={"DP":gap(0),"DI":float(G[:,0].min()/G[:,0].max()),"TPR":gap(1),"FPR":gap(2),"EO":max(gap(1),gap(2)),"PPV":gap(3),"ECE":gap(4)}
    r["perf"]={"precision":float(z.y.values[flag].mean()),"recall":float(flag[z.y.values==1].mean()),"f1":float(f1_score(z.y,flag)),"flag_rate":float(flag.mean())}
    return r
def group_thr(g,o,y,rate):
    """one threshold per group: equal out-of-fold TPR, common TPR level chosen so that the overall flag rate is unchanged."""
    best=None
    for t in np.linspace(.3,.98,137):
        th={v:np.quantile(o[(g==v)&(y==1)],1-t) for v in np.unique(g)}; fr=np.mean([o[i]>=th[g[i]] for i in range(len(o))])
        if best is None or abs(fr-rate)<best[0]: best=(abs(fr-rate),th)
    return best[1]
res=[];stage=[]
for s in range(NS):
    tr,te=train_test_split(D.index.values,test_size=.2,stratify=D.y,random_state=SEED+s); z=D.loc[te]; ytr=D.y[tr].values; yt=z.y.values
    o,p,co,cp=scores(tr,te,T1,SEED+s); tau=GRID[int(np.argmax([f1_score(ytr,co>=t) for t in GRID]))]
    base=cp>=tau; rate=(co>=tau).mean(); row={"auc":float(roc_auc_score(yt,p))}
    row["baseline"]=metrics(z,base,cp)
    cu=[c for c in T1 if c not in SENS]; ou,pu,cou,cpu=scores(tr,te,cu,SEED+s); tu=GRID[int(np.argmax([f1_score(ytr,cou>=t) for t in GRID]))]
    row["unawareness"]=metrics(z,cpu>=tu,cpu); row["auc_unaware"]=float(roc_auc_score(yt,pu))
    g=D.age_schol[tr].values; w=np.array([ (g==a).mean()*(ytr==b).mean()/((g==a)&(ytr==b)).mean() for a,b in zip(g,ytr)])
    ow,pw,cow,cpw=scores(tr,te,T1,SEED+s,w); tw=GRID[int(np.argmax([f1_score(ytr,cow>=t) for t in GRID]))]
    row["reweighing"]=metrics(z,cpw>=tw,cpw); row["auc_reweigh"]=float(roc_auc_score(yt,pw))
    th=group_thr(g,o,ytr,rate); gt=z.age_schol.values; mit=np.array([p[i]>=th[gt[i]] for i in range(len(p))]); row["group_thresholds"]=metrics(z,mit,cp)
    res.append(row)
    # stage audit: share of true dropouts reached per group at each pipeline stage
    k=int(round(.1*len(z))); adv=np.zeros(len(z),bool); adv[np.argsort(-p)[:k]]=True
    advm=np.zeros(len(z),bool); share={v:cp[gt==v].sum()/cp.sum() for v in np.unique(gt)}
    q={v:int(np.floor(share[v]*k)) for v in share}
    for v in sorted(share,key=lambda v:-(share[v]*k-q[v]))[:k-sum(q.values())]: q[v]+=1
    for v in q: i=np.where(gt==v)[0]; advm[i[np.argsort(-p[i])[:q[v]]]]=True
    need=((z.Debtor==1)|(z["Tuition fees up to date"]==0)).values; hold=(z["Scholarship holder"]==1).values
    P2=need&(cp>=.7)&(z.Debtor==1).values; P1=(need|hold)&(cp>=.6)&~P2
    rg=np.random.default_rng(SEED+s); r_=2*np.sin(np.pi*-.345/6); e=stats.beta.ppf(stats.norm.cdf(r_*stats.norm.ppf((stats.rankdata(p)-.5)/len(p))+np.sqrt(1-r_*r_)*rg.standard_normal(len(z))),.697,.788); acc=P2|(P1&(e>=.5))
    r={}
    for nm,f in [("flagged",base),("flagged_mit",mit),("advisor",adv),("advisor_mit",advm),("aid_requested",P1|P2),("aid_accepted",acc)]:
        r[nm]={"overall":float(f[yt==1].mean()),"precision":float(yt[f].mean()),**{a:{v:float(f[(yt==1)&(z[c].values==v)].mean()) for v in sorted(z[c].unique())} for a,c in ATT.items()}}
    stage.append(r); print(s,flush=True)
def agg(L):
    if isinstance(L[0],dict): return {k:agg([x[k] for x in L]) for k in L[0]}
    return [float(np.nanmean(L)),float(np.nanstd(L,ddof=1))]
o={"n_splits":NS,"mitigation":agg(res),"stages":agg(stage)}
# paired differences versus the baseline
o["paired"]={m:{a:{k:(lambda d:[float(np.mean(d)),float(np.std(d,ddof=1)),float(np.mean(np.array(d)<0))])([r[m][a][k]-r["baseline"][a][k] for r in res]) for k in ("TPR","FPR","EO","PPV","DP")} for a in ATT} for m in ("unawareness","reweighing","group_thresholds")}
json.dump(o,open(R+"rev_fairness.json","w"),indent=1)
for m in ("baseline","unawareness","reweighing","group_thresholds"):
    print(m,{k:round(v[0],3) for k,v in o["mitigation"][m]["perf"].items()})
    for a in ATT: print("   ",a,{k:f"{v[0]:.3f}±{v[1]:.3f}" for k,v in o["mitigation"][m][a].items()})
print({k:o["mitigation"][k] for k in("auc","auc_unaware","auc_reweigh")})
for n,r in o["stages"].items(): print(n,round(r["overall"][0],3),round(r["precision"][0],3),{a:{v:round(x[0],3) for v,x in r[a].items()} for a in ATT})
