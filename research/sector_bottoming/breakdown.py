import pandas as pd, numpy as np
A=pd.read_pickle("panel.pkl")
def events(m,cool=20):
    out=[]
    for c,g in A[m].groupby("sector"):
        last=None
        for i,row in g.iterrows():
            if last is None or (row.date-last).days>cool*1.45: out.append(i)
            last=row.date
    return A.loc[out]
pd.set_option("display.width",300)
# 期間で分ける
for lab,m in [("2009-2017",A.date<"2018"),("2018-2026",A.date>="2018")]:
    for nm,cond in [("合図0-1",A.n<=1),("合図3以上",A.n>=3)]:
        E=events(m&(A.dd<=-0.2)&cond)
        print(lab,nm,len(E),"60日",round(E.r60.mean()*100,1),"対TOPIX",round(E.x60.mean()*100,1),"勝率",round((E.x60>0).mean()*100))
# 業種別: 高値から-20%以下に入った時点(初回)以降の成績
E=events(A.dd<=-0.2,cool=40)
g=E.groupby("sector").agg(回数=("r60","size"),平均60日=("r60","mean"),対TOPIX60日=("x60","mean"),TOPIXに勝つ率=("x60",lambda x:(x>0).mean()),
  その後最大下落中央値=("mdd60","median"))
g[["平均60日","対TOPIX60日","TOPIXに勝つ率","その後最大下落中央値"]]*=100
E3=events((A.dd<=-0.2)&(A.n>=3),cool=40)
g3=E3.groupby("sector").agg(合図後回数=("x60","size"),合図後対TOPIX60日=("x60","mean"),合図後勝率=("x60",lambda x:(x>0).mean()))
g3[["合図後対TOPIX60日","合図後勝率"]]*=100
print(g.join(g3).round(1).sort_values("対TOPIX60日",ascending=False).to_string())
# 個別の合図の効き目(高値から-20%以下の日すべて、日次)
B=A[A.dd<=-0.2]
for k in ["切上げ","25MA上","傾き改善","10日プラス","安値+5%"]:
    a=B[B[k]==True]; b=B[B[k]==False]
    print(k,"あり",round(a.x60.mean()*100,1),"なし",round(b.x60.mean()*100,1))
