import pandas as pd, numpy as np
N={"1617.T":"食品","1618.T":"エネルギー資源","1619.T":"建設・資材","1620.T":"素材・化学","1621.T":"医薬品","1622.T":"自動車・輸送機","1623.T":"鉄鋼・非鉄","1624.T":"機械","1625.T":"電機・精密","1626.T":"情報通信・サービス","1627.T":"電力・ガス","1628.T":"運輸・物流","1629.T":"商社・卸売","1630.T":"小売","1631.T":"銀行","1632.T":"金融(除く銀行)","1633.T":"不動産","1306.T":"TOPIX"}
d=pd.read_csv("long_raw.csv",index_col=0,parse_dates=True).astype(float).rename(columns=N)
# 1) 一時的な飛び値: 前後5日の中央値から12%以上離れて戻る点を消す
med=d.rolling(11,center=True,min_periods=5).median()
d=d.mask((d/med-1).abs()>0.12).ffill()
# 2) 分割の段差を補正
for c in d:
    r=d[c]/d[c].shift(1)
    for t,v in r[(r<0.5)|(r>2)].items(): d.loc[d.index<t,c]*=v
assert (d.pct_change().abs()>0.25).sum().sum()==0
d=d[d.index>="2009-01-05"]
H=[20,60]
recs=[]
tpx=d["TOPIX"]
for c in d:
    if c=="TOPIX": continue
    s=d[c]
    hi=s.rolling(250,min_periods=200).max(); dd=s/hi-1
    ma25=s.rolling(25).mean(); sl=ma25/ma25.shift(5)-1; slp=sl.shift(10)
    low15=s.rolling(15).min(); low_prev=s.shift(15).rolling(45).min(); low60=s.rolling(60).min()
    sig=pd.DataFrame({"切上げ":low15>low_prev*1.005,"25MA上":s>ma25,"傾き改善":(sl>-0.003)&(sl>slp),
        "10日プラス":s>s.shift(10),"安値+5%":s>low60*1.05})
    n=sig.sum(axis=1)
    f={h:s.shift(-h)/s-1 for h in H}; ft={h:tpx.shift(-h)/tpx-1 for h in H}
    newlow=(s[::-1].rolling(60,min_periods=1).min()[::-1].shift(-1)<low60)  # 60日以内に直近安値割れ
    df=pd.DataFrame({"sector":c,"dd":dd,"n":n,"r20":f[20],"r60":f[60],"x20":f[20]-ft[20],"x60":f[60]-ft[60],"newlow":newlow,"mdd60":s[::-1].rolling(60,min_periods=1).min()[::-1].shift(-1)/s-1})
    df=pd.concat([df,sig],axis=1).dropna(subset=["dd","r60"])
    recs.append(df)
A=pd.concat(recs); A.index.name="date"; A=A.reset_index()
A.to_pickle("panel.pkl")
def events(m,cool=20):
    out=[]
    for c,g in A[m].groupby("sector"):
        last=None
        for i,row in g.iterrows():
            if last is None or (row.date-last).days>cool*1.45: out.append(i); last=row.date
            else: last=row.date
    return A.loc[out]
def summ(E,label):
    ep=E.date.dt.to_period("M").nunique()
    return dict(条件=label,件数=len(E),相場局面数=ep,
      平均20日=E.r20.mean()*100,平均60日=E.r60.mean()*100,対TOPIX60日=E.x60.mean()*100,
      プラス率60日=(E.r60>0).mean()*100,TOPIXに勝つ率60日=(E.x60>0).mean()*100,
      安値割れ率=E.newlow.mean()*100,その後の最大下落=E.mdd60.median()*100)
rows=[]
for th in [-0.15,-0.20,-0.25]:
    t=f"高値から{int(th*100)}%以下"
    rows.append(summ(events(A.dd<=th),t+"・全部"))
    rows.append(summ(events((A.dd<=th)&(A.n<=1)),t+"・合図0-1（まだ下落中）"))
    rows.append(summ(events((A.dd<=th)&(A.n>=3)),t+"・合図3以上"))
    rows.append(summ(events((A.dd<=th)&(A.n>=4)),t+"・合図4以上"))
rows.append(summ(A[A.date.dt.dayofweek==0].iloc[::4],"参考: 全期間・いつでも"))
R=pd.DataFrame(rows).set_index("条件").round(1)
pd.set_option("display.width",300); print(R.to_string())
