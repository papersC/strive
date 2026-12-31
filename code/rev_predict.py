"""Revision experiments: calibration, T1 population check, temporal and cross-programme validation, second institution (OULAD)."""
import json, sys
from common import *
from sklearn.model_selection import train_test_split, StratifiedKFold, RepeatedStratifiedKFold, cross_val_predict, cross_val_score
from sklearn.calibration import CalibratedClassifierCV, calibration_curve
from sklearn.metrics import roc_auc_score, brier_score_loss, precision_score, recall_score, f1_score, average_precision_score
out={}; d=D
tr,te=train_test_split(d.index,test_size=0.2,stratify=d.y,random_state=SEED)
Xtr,ytr,Xte,yte=d.loc[tr,T1],d.y[tr],d.loc[te,T1],d.y[te]
raw=pipe(T1).fit(Xtr,ytr).predict_proba(Xte)[:,1]
out["reproduced_holdout_auc"]=float(roc_auc_score(yte,raw))
P={"raw":raw}; CV5=StratifiedKFold(5,shuffle=True,random_state=SEED); O={"raw":cross_val_predict(pipe(T1),Xtr,ytr,cv=CV5,method="predict_proba")[:,1]}
for k,m in [("platt","sigmoid"),("isotonic","isotonic")]:
    mk=lambda: CalibratedClassifierCV(pipe(T1),method=m,cv=StratifiedKFold(5,shuffle=True,random_state=SEED))
    P[k]=mk().fit(Xtr,ytr).predict_proba(Xte)[:,1]; O[k]=cross_val_predict(mk(),Xtr,ytr,cv=CV5,method="predict_proba")[:,1]
cal={}
for k,p in P.items():
    f,m=calibration_curve(yte,p,n_bins=10,strategy="quantile"); mid=(p>=.3)&(p<.7)
    cal[k]={"auc":float(roc_auc_score(yte,p)),"brier":float(brier_score_loss(yte,p)),"ece":ece(yte,p),"oof_brier":float(brier_score_loss(ytr,O[k])),"oof_ece":ece(ytr,O[k]),
      "mid_n":int(mid.sum()),"mid_pred":float(p[mid].mean()),"mid_obs":float(yte.values[mid].mean()),"curve":[m.tolist(),f.tolist()]}
    for t in (.6,.7):
        s=p>=t; cal[k][f"elig_{t}"]={"n":int(s.sum()),"precision":float(yte.values[s].mean()),"recall":float(yte.values[s].sum()/yte.sum()),"n_nondropout":int((1-yte.values[s]).sum())}
for k in ("platt","isotonic"):
    for t in (.6,.7): cal[k][f"changed_{t}"]={"lost":int(((raw>=t)&(P[k]<t)).sum()),"lost_dropouts":int(yte.values[(raw>=t)&(P[k]<t)].sum()),"gained":int(((raw<t)&(P[k]>=t)).sum())}
rng=np.random.default_rng(SEED); b=[]
for _ in range(2000):
    i=rng.integers(0,len(yte),len(yte)); b.append([brier_score_loss(yte.values[i],P["raw"][i])-brier_score_loss(yte.values[i],P[k][i]) for k in ("platt","isotonic")]+[ece(yte.values[i],P["raw"][i])-ece(yte.values[i],P[k][i]) for k in ("platt","isotonic")])
out["calib_boot_ci"]=dict(zip(["brier_platt","brier_isotonic","ece_platt","ece_isotonic"],np.percentile(b,[2.5,97.5],axis=0).T.tolist()))
out["calibration"]=cal
f1=[f1_score(ytr,O["platt"]>=t) for t in np.linspace(.05,.95,181)]; out["tau_m_platt"]=float(np.linspace(.05,.95,181)[int(np.argmax(f1))])
f1=[f1_score(ytr,O["isotonic"]>=t) for t in np.linspace(.05,.95,181)]; out["tau_m_isotonic"]=float(np.linspace(.05,.95,181)[int(np.argmax(f1))])
z=d.loc[te].copy(); 
for k in P: z["p_"+k]=P[k]
z.to_csv(R+"rev_test_scores.csv"); z=d.loc[tr].copy()
for k in O: z["p_"+k]=O[k]
z.to_csv(R+"rev_train_oof_scores.csv")

# T1 population: students without any first-semester activity may have left before the decision point
rcv=RepeatedStratifiedKFold(n_splits=5,n_repeats=3,random_state=SEED); pop={}
ev=d["Curricular units 1st sem (evaluations)"]; en=d["Curricular units 1st sem (enrolled)"]; ap=d["Curricular units 1st sem (approved)"]
masks={"all":ev>=0,"enrolled>0":en>0,"evaluated>0":ev>0,"approved>0":ap>0}
for k,m in masks.items():
    s=d[m]; a=cross_val_score(pipe(T1),s[T1],s.y,cv=rcv,scoring="roc_auc"); q=cross_val_predict(pipe(T1),s[T1],s.y,cv=CV5,method="predict_proba")[:,1]
    n=int(round(.1*len(s))); o=np.argsort(-q)[:n]
    pop[k]={"n":int(m.sum()),"dropouts":int(s.y.sum()),"rate":float(s.y.mean()),"auc":float(a.mean()),"sd":float(a.std()),"p10":float(s.y.values[o].mean()),"r10":float(s.y.values[o].sum()/s.y.sum())}
tm=ev[te]>0; pop["holdout_top10_inactive"]=int((ev[te].values[np.argsort(-raw)[:88]]==0).sum())
i=np.where(tm)[0]; o=i[np.argsort(-raw[i])[:int(round(.1*len(i)))]]; pop["holdout_active_only"]={"n":len(i),"auc":float(roc_auc_score(yte.values[i],raw[i])),"p10":float(yte.values[o].mean()),"r10":float(yte.values[o].sum()/yte.values[i].sum())}
out["t1_population"]=pop; print(json.dumps(pop,indent=1),flush=True)

# temporal (forward chaining on inferred enrolment year, macro indicators removed) and leave-one-programme-out
cols=[c for c in T1 if c not in MACRO]; tmp={}
a=cross_val_score(pipe(cols),d[cols],d.y,cv=rcv,scoring="roc_auc"); tmp["random_cv_no_macro"]=[float(a.mean()),float(a.std())]
rows=[]
for y in range(2011,2018):
    a,b=d[d.year<y],d[d.year==y]; p=pipe(cols).fit(a[cols],a.y).predict_proba(b[cols])[:,1]; k=int(round(.1*len(b))); o=np.argsort(-p)[:k]
    rows.append({"year":y,"n_train":len(a),"n_test":len(b),"rate":float(b.y.mean()),"auc":float(roc_auc_score(b.y,p)),"brier":float(brier_score_loss(b.y,p)),"p10":float(b.y.values[o].mean()),"r10":float(b.y.values[o].sum()/b.y.sum())})
tmp["forward"]=rows; tmp["forward_mean_auc"]=float(np.mean([r["auc"] for r in rows])); tmp["forward_min_auc"]=min(r["auc"] for r in rows); tmp["forward_sd"]=float(np.std([r["auc"] for r in rows])); tmp["forward_mean_p10"]=float(np.mean([r["p10"] for r in rows])); tmp["forward_mean_r10"]=float(np.mean([r["r10"] for r in rows]))
rows=[]
for c in sorted(d.Course.unique()):
    a,b=d[d.Course!=c],d[d.Course==c]
    if len(b)<50: continue
    p=pipe(T1).fit(a[T1],a.y).predict_proba(b[T1])[:,1]; rows.append({"course":int(c),"n":len(b),"rate":float(b.y.mean()),"auc":float(roc_auc_score(b.y,p))})
tmp["lopo"]=rows; A=[r["auc"] for r in rows]; tmp["lopo_mean"]=float(np.mean(A)); tmp["lopo_sd"]=float(np.std(A)); tmp["lopo_min"]=min(A); tmp["lopo_max"]=max(A); tmp["lopo_n"]=len(A)
out["generalisation"]=tmp; print(json.dumps(tmp,indent=1),flush=True)
json.dump(out,open(R+"rev_predict.json","w"),indent=1); print(json.dumps({k:out[k] for k in out if k not in("t1_population","generalisation")},indent=1))
