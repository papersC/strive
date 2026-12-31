"""Revision experiment: resource-constrained coordination of the STRIVE agents.
Hold-out outcomes, needs and calibrated risks are real. Effect sizes and take-up are ASSUMED scenario parameters, so results
compare allocation policies under a stated model and are not evidence that support reduces dropout.
Agents share one case memory. Each resource agent proposes the allocation with the highest marginal expected benefit given the
commitments of the other agents, proposals repeat until no agent changes its proposal, the Compliance agent can veto a plan whose
coverage gap between groups exceeds DELTA, and the Monitor feeds acceptances and refusals back into the next cycle."""
import json
from common import *
from scipy import stats
z=pd.read_csv(R+"rev_test_scores.csv",index_col=0); N=len(z); y=z.y.values; p=z.p_isotonic.values; raw=z.p_raw.values
acad=(z["Curricular units 1st sem (approved)"]/z["Curricular units 1st sem (enrolled)"].clip(lower=1)<.75).values
fin=((z.Debtor==1)|(z["Tuition fees up to date"]==0)).values; debt=(z.Debtor==1).values; hold=(z["Scholarship holder"]==1).values
GR=[(z[c].values==v) for c in ("age_g","schol_g") for v in sorted(z[c].unique())]   # 2 attributes x 2 groups
RES=["advisor","tutoring","finance","microgrant","hardship"]; SHARE=np.array([1,1.5,.75,.5,.25])   # capacity relative to kappa*N
EFF=np.array([.10,.10,.05,.10,.15]); CYC=4; DELTA=.10
ELIG=np.array([p>=.345,(p>=.345)&acad,(p>=.345)&fin,(p>=.6)&(fin|hold),(p>=.7)&debt])
NEEDS_TAKEUP=np.array([1,1,1,1,0],bool)
def takeup(rng,mode):
    if mode=="oulad": a,b,rho=.697,.788,-.35        # fitted to OULAD activity, Spearman correlation with risk
    else: a,b,rho=mode
    r=2*np.sin(np.pi*rho/6); u=stats.norm.ppf((stats.rankdata(raw)-.5)/N); g=r*u+np.sqrt(1-r*r)*rng.standard_normal(N)
    return stats.beta.ppf(stats.norm.cdf(g),a,b)
def simulate(policy,kappa,seed,eff=EFF,mode="oulad",planner_eff=None):
    rng=np.random.default_rng(seed); u=takeup(rng,mode); coin=rng.random((CYC,5,N)); pe=EFF if planner_eff is None else planner_eff
    cap=np.maximum(np.round(kappa*N*SHARE/CYC).astype(int),1); got=np.zeros((5,N),bool); offered=np.zeros((5,N),int); refused=np.zeros((5,N),int)
    st={"rounds":0,"revisions":0,"vetoes":0,"msgs":0,"unused":0}
    order=rng.permutation(N)
    for c in range(CYC):
        uh=np.full(N,.435)
        if policy in("coordinated","coordinated+fair","feedback only"):
            acc=got[NEEDS_TAKEUP].sum(0); ref=refused[NEEDS_TAKEUP].sum(0); uh=(.70+acc)/(.70+.79+acc+ref)     # Beta-Bernoulli update
        W=np.ones(N); plan=np.zeros((5,N),bool)
        def propose(r,others):
            ok=ELIG[r]&~got[r]
            # policies without feedback keep only the list of offers already made
            if policy in("random","risk-ranked","independent benefit","coordination only"): ok=ok&(offered[r]==0)
            if policy=="random": s=-order.astype(float)
            elif policy=="risk-ranked": s=raw.copy()
            else:
                t=np.where(NEEDS_TAKEUP[r],uh,1.); s=p*pe[r]*t*W
                if policy in("coordinated","coordinated+fair","coordination only"):   # marginal value given what others committed
                    for q in range(5):
                        if q!=r: s=s*(1-pe[q]*np.where(got[q]&(policy!="coordination only"),1,np.where(others[q],np.where(NEEDS_TAKEUP[q],uh,1),0)))
            i=np.where(ok)[0]; i=i[np.lexsort((-raw[i],-s[i]))][:cap[r]]; m=np.zeros(N,bool); m[i]=True; return m
        def negotiate():
            nonlocal plan
            for rd in range(20):
                ch=0
                for r in range(5):
                    m=propose(r,plan); st["msgs"]+=1
                    if (m!=plan[r]).any(): ch+=1; st["revisions"]+=int(rd>0); plan[r]=m
                st["rounds"]+=1
                if ch==0 or policy not in("coordinated","coordinated+fair","coordination only"): break
        negotiate()
        if policy=="coordinated+fair":
            for v in range(15):
                cov=(got.any(0)|plan.any(0)); s=[(p*cov)[g].sum()/p[g].sum() for g in GR]; gap=[s[0]-s[1],s[2]-s[3]]
                if max(map(abs,gap))<=DELTA: break
                st["vetoes"]+=1; j=int(np.argmax(np.abs(gap))); W[GR[2*j+(1 if gap[j]>0 else 0)]]*=1.25; negotiate()
        st["unused"]+=int(cap.sum()-plan.sum())
        for r in range(5):
            yes=plan[r]&((coin[c,r]<u) if NEEDS_TAKEUP[r] else True); got[r]|=yes; refused[r]+=plan[r]&~yes; offered[r]+=plan[r]
    avert=1-np.prod(1-eff[:,None]*got,axis=0); any_=got.any(0)
    s=[any_[g&(y==1)].mean() for g in GR]
    return {"averted":float((y*avert).sum()),"reached":float(any_[y==1].mean()),"age_gap":float(abs(s[0]-s[1])),"schol_gap":float(abs(s[2]-s[3])),
            "accepted":int(got.sum()),"offers":int(offered.sum()),**st}
POL=["random","risk-ranked","independent benefit","coordination only","feedback only","coordinated","coordinated+fair"]
def run(k,n=200,**kw):
    T={q:pd.DataFrame([simulate(q,k,s,**kw) for s in range(n)]) for q in POL}; o={}
    for q in POL:
        d=T[q].averted-T["risk-ranked"].averted; e=T[q].averted-T["independent benefit"].averted
        o[q]={**{c:float(T[q][c].mean()) for c in T[q]},"averted_sd":float(T[q].averted.std()),"d_risk":[float(d.mean()),*np.percentile(d,[2.5,97.5]).tolist()],
              "d_risk_ci":float(1.96*d.std()/np.sqrt(n)),"d_ind":float(e.mean()),"d_ind_ci":float(1.96*e.std()/np.sqrt(n))}
    return o
out={"assumptions":{"effects":dict(zip(RES,EFF)),"share":dict(zip(RES,SHARE.tolist())),"cycles":CYC,"delta":DELTA,"reps":200},"capacity":{},"effects":{},"takeup":{},"misspec":{}}
out["assumptions"]["effects"]={k:float(v) for k,v in out["assumptions"]["effects"].items()}
def show(t,o): print(t); [print(f"  {q:20s} averted {v['averted']:.2f} vs risk {v['d_risk'][0]:+.2f}±{v['d_risk_ci']:.2f} vs ind {v['d_ind']:+.2f}±{v['d_ind_ci']:.2f} reached {v['reached']:.3f} age {v['age_gap']:.3f} sch {v['schol_gap']:.3f} rounds {v['rounds']/4:.1f} rev {v['revisions']/4:.1f} veto {v['vetoes']/4:.2f}") for q,v in o.items()]
for k in (.05,.10,.20,.30): out["capacity"][str(k)]=run(k); show(k,out["capacity"][str(k)])
for m in (.5,2.): out["effects"][str(m)]=run(.1,n=100,eff=EFF*m); show(("eff",m),out["effects"][str(m)])
rng=np.random.default_rng(0); out["misspec"]["shuffled"]=run(.1,n=100,eff=EFF[[4,0,3,1,2]]); show("misspecified effects",out["misspec"]["shuffled"])
for nm,m in {"Beta(4,3), independent":(4,3,0.),"Beta(2,5), independent":(2,5,0.)}.items(): out["takeup"][nm]=run(.1,n=100,mode=m); show(nm,out["takeup"][nm])
json.dump(out,open(R+"rev_coordination.json","w"),indent=1)
