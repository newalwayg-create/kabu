import pandas as pd, numpy as np
src=open(__file__.replace("backtest_monthly.py","backtest.py")).read(); exec(src.split("H=[20,60]")[0])   # 同じ読み込み・補正
M=d.resample("ME").last()
recs=[]
for c in M:
    if c=="TOPIX": continue
    s=M[c]; t=M["TOPIX"]
    hi=s.rolling(12).max(); dd=s/hi-1
    ma6=s.rolling(6).mean()
    sig=pd.DataFrame({"3か月安値切上げ":s.rolling(3).min()>s.shift(3).rolling(3).min(),
        "6か月線の上":s>ma6,"6か月線の下げ止まり":ma6>=ma6.shift(1),"前月比プラス":s>s.shift(1),
        "6か月安値から5%戻し":s>s.rolling(6).min()*1.05})
    n=sig.sum(axis=1)
    df=pd.DataFrame({"sector":c,"dd":dd,"n":n,
      "r3":s.shift(-3)/s-1,"r6":s.shift(-6)/s-1,"x3":s.shift(-3)/s-t.shift(-3)/t,"x6":s.shift(-6)/s-t.shift(-6)/t,
      "mdd6":s[::-1].rolling(6,min_periods=1).min()[::-1].shift(-1)/s-1})
    recs.append(pd.concat([df,sig],axis=1).dropna(subset=["dd","r6"]))
A=pd.concat(recs); A.index.name="date"; A=A.reset_index()
def ev(m,cool=3):
    out=[]
    for c,g in A[m].groupby("sector"):
        last=None
        for i,r in g.iterrows():
            if last is None or (r.date.to_period("M")-last.to_period("M")).n>cool: out.append(i)
            last=r.date
    return A.loc[out]
def s(E,l): return dict(条件=l,件数=len(E),平均3か月=E.r3.mean()*100,平均6か月=E.r6.mean()*100,対TOPIX6か月=E.x6.mean()*100,
    TOPIXに勝つ率6か月=(E.x6>0).mean()*100,プラス率6か月=(E.r6>0).mean()*100,その後最大下落=E.mdd6.median()*100)
R=[]
for th in [-0.15,-0.2,-0.25]:
    L=f"12か月高値から{int(th*100)}%"
    R+= [s(ev(A.dd<=th),L+"・全部"),s(ev((A.dd<=th)&(A.n<=1)),L+"・合図0-1"),s(ev((A.dd<=th)&(A.n>=3)),L+"・合図3以上")]
R.append(s(A,"参考: いつでも（全月）"))
pd.set_option("display.width",300); print(pd.DataFrame(R).set_index("条件").round(1).to_string())
B=A[A.dd<=-0.2]
for k in ["3か月安値切上げ","6か月線の上","6か月線の下げ止まり","前月比プラス","6か月安値から5%戻し"]:
    print(k,"あり",round(B[B[k]].x6.mean()*100,1),"なし",round(B[~B[k]].x6.mean()*100,1),"件",int(B[k].sum()))
for sec in ["機械","建設・資材","自動車・輸送機"]:
    E=ev((A.dd<=-0.2)&(A.sector==sec)); E3=ev((A.dd<=-0.2)&(A.n>=3)&(A.sector==sec))
    print(sec,"全部",len(E),round(E.x6.mean()*100,1),round((E.x6>0).mean()*100),"| 合図3以上",len(E3),round(E3.x6.mean()*100,1),(E3.x6>0).mean()*100)
# 今の月足
last=M.index[-1]; print(last.date())
cur=A  # A は先6か月がない月を落としているので作り直す
for c in ["機械","建設・資材","自動車・輸送機","銀行","鉄鋼・非鉄"]:
    s_=M[c]; ma6=s_.rolling(6).mean(); hi=s_.rolling(12).max()
    sig=[s_[-3:].min()>s_[-6:-3].min(), s_.iloc[-1]>ma6.iloc[-1], ma6.iloc[-1]>=ma6.iloc[-2], s_.iloc[-1]>s_.iloc[-2], s_.iloc[-1]>s_[-6:].min()*1.05]
    print(c,"12か月高値から",round((s_.iloc[-1]/hi.iloc[-1]-1)*100,1),"月足の合図",sum(sig),sig)
