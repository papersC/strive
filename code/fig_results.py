import json, os, numpy as np, pandas as pd, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
R="../results/"; F="../figures/"
plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
cv=pd.read_csv(R+"cv_binary_stages.csv")
# Fig3: AUC and F1 by stage
fig,axs=plt.subplots(1,2,figsize=(11,4))
st=["T0_enrolment","T1_after_sem1","T2_after_sem2"]; lab=["T0 (enrolment)","T1 (after sem. 1)","T2 (after sem. 2)"]
models=["LR","RF","XGB","MLP"]; w=0.2
for ax,met,nm in [(axs[0],"roc_auc","ROC-AUC"),(axs[1],"f1","F1 (dropout class)")]:
    for i,m in enumerate(models):
        s=cv[cv.model==m].set_index("stage").loc[st]
        ax.bar(np.arange(3)+(i-1.5)*w,s[met+"_mean"],w,yerr=s[met+"_std"],capsize=3,label=m)
    ax.set_xticks(range(3)); ax.set_xticklabels(lab); ax.set_ylabel(nm); ax.set_ylim(0.5 if met=="f1" else 0.75,0.95 if met=="roc_auc" else 0.85)
axs[0].legend(ncol=4,fontsize=8,loc="upper left")
plt.tight_layout(); plt.savefig(F+"fig3_stage_performance.png",dpi=300); plt.close()
# Fig4: ROC + calibration
c=json.load(open(R+"curves.json")); h=json.load(open(R+"holdout_T1.json"))
fig,axs=plt.subplots(1,2,figsize=(10,4.2))
for k,(fp,tp) in c["roc"].items(): axs[0].plot(fp,tp,label=f"{k} (AUC = {h['holdout_auc'][k]:.3f})")
axs[0].plot([0,1],[0,1],"k--",lw=0.8); axs[0].set_xlabel("False positive rate"); axs[0].set_ylabel("True positive rate"); axs[0].legend(); axs[0].set_title("(a) ROC, hold-out set, stage T1")
mp,fr=c["calib"]; axs[1].plot(mp,fr,"o-",label=f"XGB (Brier = {h['brier_XGB_T1']:.3f})"); axs[1].plot([0,1],[0,1],"k--",lw=0.8)
axs[1].set_xlabel("Mean predicted risk"); axs[1].set_ylabel("Observed dropout fraction"); axs[1].legend(); axs[1].set_title("(b) Reliability diagram (deciles)")
plt.tight_layout(); plt.savefig(F+"fig4_roc_calibration.png",dpi=300); plt.close()
# Fig5: permutation importance + precision@k
imp=pd.read_csv(R+"perm_importance_XGB_T1.csv").head(10)[::-1]
fig,axs=plt.subplots(1,2,figsize=(11.5,4.2),gridspec_kw={"width_ratios":[1.4,1]})
axs[0].barh(imp.feature,imp["mean"],xerr=imp["std"],color="#4c72b0"); axs[0].set_xlabel("Decrease in ROC-AUC when permuted"); axs[0].set_title("(a) Top-10 permutation importance (XGB, T1)")
pk=h["precision_at_k"]; ks=list(pk); x=np.arange(len(ks))
axs[1].bar(x-0.2,[pk[k]["precision"] for k in ks],0.4,label="Precision"); axs[1].bar(x+0.2,[pk[k]["recall"] for k in ks],0.4,label="Recall")
axs[1].set_xticks(x); axs[1].set_xticklabels([k.replace("top","Top ") for k in ks]); axs[1].set_ylim(0,1.08); axs[1].legend(); axs[1].set_title("(b) Advisor-capacity view: precision/recall@k")
plt.tight_layout(); plt.savefig(F+"fig5_importance_capacity.png",dpi=300); plt.close()
# Fig6: fairness
fa=h["fairness_XGB_T1_maxF1"]
fig,axs=plt.subplots(1,3,figsize=(12,3.8),sharey=True)
for ax,(g,t) in zip(axs,[("Gender_l","Gender"),("Age group","Age at enrolment"),("Scholarship_l","Scholarship status")]):
    grp=[k for k in fa[g] if k not in ("DP_diff","EO_diff")]; x=np.arange(3)
    for i,v in enumerate(grp):
        ax.bar(x+(i-0.5)*0.38,[fa[g][v]["selection_rate"],fa[g][v]["TPR"],fa[g][v]["FPR"]],0.38,label=f"{v} (n={fa[g][v]['n']}, base={fa[g][v]['base_rate']:.2f})")
    ax.set_ylim(0,1.25); ax.set_xticks(x); ax.set_xticklabels(["Selection\nrate","TPR","FPR"]); ax.set_title(f"{t}\nDP gap={fa[g]['DP_diff']:.3f}, EO gap={fa[g]['EO_diff']:.3f}",fontsize=9.5); ax.legend(fontsize=7.5,loc="upper left")
plt.tight_layout(); plt.savefig(F+"fig6_fairness.png",dpi=300); plt.close()
print("done")
