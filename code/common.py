"""Shared data loading, preprocessing and model definitions (same settings as ml_experiments.py)."""
import numpy as np, pandas as pd, warnings
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier
warnings.filterwarnings("ignore")
SEED=42; R="../results/"
CAT=["Marital status","Application mode","Course","Previous qualification","Nacionality","Mother's qualification","Father's qualification","Mother's occupation","Father's occupation"]
ENROL=["Marital status","Application mode","Application order","Course","Daytime/evening attendance","Previous qualification","Previous qualification (grade)","Nacionality","Mother's qualification","Father's qualification","Mother's occupation","Father's occupation","Admission grade","Displaced","Educational special needs","Debtor","Tuition fees up to date","Gender","Scholarship holder","Age at enrollment","International","Unemployment rate","Inflation rate","GDP"]
MACRO=["Unemployment rate","Inflation rate","GDP"]
def load():
    d=pd.read_csv("../data/data.csv",sep=";"); d.columns=[c.strip() for c in d.columns]
    d["y"]=(d.Target=="Dropout").astype(int)
    # enrolment year inferred from the macro-economic triple (Portuguese annual unemployment rate; 10 distinct triples)
    yr={7.6:2008,9.4:2009,10.8:2010,12.7:2011,15.5:2012,16.2:2013,13.9:2014,12.4:2015,11.1:2016,8.9:2017}
    d["year"]=d["Unemployment rate"].map(yr)
    d["age_g"]=np.where(d["Age at enrollment"]<=23,"<=23",">23")
    d["gender_g"]=d.Gender.map({1:"male",0:"female"}); d["schol_g"]=d["Scholarship holder"].map({1:"holder",0:"non-holder"})
    return d
D=load()
S1=[c for c in D.columns if c.startswith("Curricular units 1st sem")]
T1=ENROL+S1
POSW=(D.y==0).sum()/(D.y==1).sum()
def prep(cols):
    cat=[c for c in cols if c in CAT]; num=[c for c in cols if c not in CAT]
    return ColumnTransformer([("cat",OneHotEncoder(handle_unknown="infrequent_if_exist",min_frequency=10,sparse_output=False),cat),("num",StandardScaler(),num)])
def xgb(): return XGBClassifier(n_estimators=400,learning_rate=0.05,max_depth=4,subsample=0.8,colsample_bytree=0.8,scale_pos_weight=POSW,eval_metric="logloss",random_state=SEED,n_jobs=2)
def pipe(cols,m=None): return Pipeline([("p",prep(cols)),("m",m if m is not None else xgb())])
def ece(y,p,b=10):
    y=np.asarray(y);p=np.asarray(p);i=np.minimum((p*b).astype(int),b-1)
    return float(sum(abs(y[i==k].mean()-p[i==k].mean())*(i==k).mean() for k in range(b) if (i==k).any()))
