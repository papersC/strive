"""Second institution: the same pipeline retrained on OULAD (Kuzilek et al., 2017, CC BY 4.0), chronological test on 2014J.
Set OULAD_DIR to a clone of github.com/jakubkuzilek/oulad. Population: students still registered on day 56."""
import os, json, pyreadr
from common import *
from scipy import stats
from sklearn.model_selection import RepeatedStratifiedKFold, cross_val_score
from sklearn.metrics import roc_auc_score, brier_score_loss, average_precision_score
B=os.environ.get("OULAD_DIR","../../oulad-src")+"/data/"; r=lambda f: next(iter(pyreadr.read_r(B+f+".rda").values()))
K=["code_module","code_presentation","id_student"]; DAY=56
s=r("student"); g=r("student_registration"); a=r("assessment"); sa=r("student_assessment"); v=r("student_vle")
for x in (s,g,a,sa,v):
    for c in x.columns:
        if c in ("code_module","code_presentation"): x[c]=x[c].astype(str)
for c in ("date_registration","date_unregistration"): g[c]=pd.to_numeric(g[c].astype(str),errors="coerce")
sa["score"]=pd.to_numeric(sa.score.astype(str),errors="coerce"); a["date"]=pd.to_numeric(a.date.astype(str),errors="coerce")
s=s.merge(g,on=K); n0=len(s); early=s.date_unregistration<=DAY
info={"n_all":n0,"unregistered_by_day56":int(early.sum())}
s=s[~early&~((s.final_result.astype(str)=="Withdrawn")&s.date_unregistration.isna())].copy()
s["y"]=(s.final_result.astype(str)=="Withdrawn").astype(int)
v=v[(v.date>=0)&(v.date<=DAY)]; v["week"]=np.minimum(v.date//7,7)
f=v.groupby(K).agg(clicks=("sum_click","sum"),days=("date","nunique"),last=("date","max"),sites=("id_site","nunique"),weeks=("week","nunique"))
w=v.pivot_table(index=K,columns="week",values="sum_click",aggfunc="sum",fill_value=0); w.columns=[f"wk{int(c)}" for c in w.columns]
due=a[a.date<=DAY]; nd=due.groupby(["code_module","code_presentation"]).size().rename("n_due")
x=sa.merge(due,on="id_assessment"); x=x[x.date_submitted<=DAY]; x["late"]=(x.date_submitted>x.date).astype(int)
q=x.groupby(K).agg(n_sub=("score","size"),mean_score=("score","mean"),late=("late","sum"))
s=s.merge(f,left_on=K,right_index=True,how="left").merge(w,left_on=K,right_index=True,how="left").merge(q,left_on=K,right_index=True,how="left").merge(nd,left_on=K[:2],right_index=True,how="left")
num=["clicks","days","last","sites","weeks"]+list(w.columns)+["n_sub","mean_score","late","n_due","num_of_prev_attempts","studied_credits","date_registration"]
s["last"]=s["last"].fillna(-1); s[num]=s[num].fillna(0); cat=["code_module","gender","region","highest_education","imd_band","age_band","disability"]
for c in cat: s[c]=s[c].astype(str)
cols=cat+num
pw=(s.y==0).sum()/(s.y==1).sum()
def mk():
    m=xgb(); m.set_params(scale_pos_weight=pw)
    return Pipeline([("p",ColumnTransformer([("c",OneHotEncoder(handle_unknown="ignore",sparse_output=False),cat),("n",StandardScaler(),num)])),("m",m)])
c=cross_val_score(mk(),s[cols],s.y,cv=RepeatedStratifiedKFold(n_splits=5,n_repeats=3,random_state=SEED),scoring="roc_auc")
res={"info":info,"n":len(s),"rate":float(s.y.mean()),"n_features":len(cols),"random_cv":[float(c.mean()),float(c.std())],"forward":[]}
O=["2013B","2013J","2014B","2014J"]
for i in (1,2,3):
    A,T=s[s.code_presentation.isin(O[:i])],s[s.code_presentation==O[i]]; p=mk().fit(A[cols],A.y).predict_proba(T[cols])[:,1]
    # demographics-only model at registration as the T0 analogue
    k=int(round(.1*len(T))); o=np.argsort(-p)[:k]
    res["forward"].append({"test":O[i],"n_train":len(A),"n_test":len(T),"rate":float(T.y.mean()),"auc":float(roc_auc_score(T.y,p)),"prauc":float(average_precision_score(T.y,p)),"p10":float(T.y.values[o].mean()),"r10":float(T.y.values[o].sum()/T.y.sum())})
# observed engagement: share of the 56 days (first eight weeks) scaled by the 95th percentile, and weekly activity
e=(s.days/ s.days.quantile(.95)).clip(0,1); eps=1e-3; e=e.clip(eps,1-eps)
def fit(z): 
    al,be,_,_=stats.beta.fit(z,floc=0,fscale=1); return {"a":float(al),"b":float(be),"mean":float(z.mean()),"sd":float(z.std()),"share_ge_0.5":float((z>=.5).mean()),"n":len(z)}
res["engagement_all"]=fit(e); T=s.code_presentation=="2014J"
risk=mk().fit(s[~T][cols],s[~T].y).predict_proba(s[T][cols])[:,1]; hi=risk>=np.quantile(risk,.75)
res["engagement_top_quartile_risk_2014J"]=fit(e[T][hi]); res["spearman_risk_engagement_2014J"]=float(stats.spearmanr(risk,e[T])[0])
json.dump(res,open(R+"rev_oulad.json","w"),indent=1); print(json.dumps(res,indent=1))
