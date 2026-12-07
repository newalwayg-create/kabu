# 相場サイクル（相場の四季）と業種ローテーションの事実確認（2026-12-07）

アプリの「相場サイクル」の考え方が正しいかを、文献と日本のデータ（33業種の代表161銘柄、2015〜2026年）で確かめた。
数字は `results.md`（`python research/cycle/fetch.py && python research/cycle/analyze.py` で再現）。

## 文献で分かっていること

| 主張 | 文献 | 分かっていること |
|---|---|---|
| 相場は 金融→業績→逆金融→逆業績 の4局面を回る | 浦上邦雄『相場サイクルの見分け方』（1990、新装版あり） | 実務家の経験則。金融相場＝**不況下の株高**（金利低下）、業績相場＝好況下の株高、逆金融＝好況下の株安（引き締め）、逆業績＝不況下の株安。統計的な検証を示した本ではない |
| 景気の局面ごとに強い業種がある | Merrill Lynch "The Investment Clock"（2004） | 景気（需給ギャップ）と物価の向きで4局面。資産クラスの説明には合うが、業種では合う業種（一般消費財、石油ガス）と合わない業種（通信、公益）がある。時計が逆回りしたり局面を飛ばしたりすることもある |
| 景気に合わせた業種ローテーションで市場に勝てる | Stangl, Jacobsen & Visaltanachoti (2009) "Sector Rotation over Business Cycles"、Molchanov & Stangl (2023) "The Myth of Business Cycle Sector Rotation" | 米国1948〜2007。**景気の転換点を完全に当てても**年+2.3%程度。転換点の判定の遅れと売買コストを入れると、統計的に有意な超過はなくなる。業種の成績は局面ごとにばらばら |
| 金融政策の向きで景気敏感⇄守りを入れ替える | Conover, Jensen, Johnson & Mercer (2008) "Sector Rotation and Monetary Conditions", Journal of Investing | 米国1973〜2005。利下げ局面に景気敏感、利上げ局面に守りの業種で市場を上回った（引き締め期 +4.9%）。局面の変わり目は14回だけ |
| 強かった業種はしばらく強い（業種モメンタム） | Moskowitz & Grinblatt (1999) "Do Industries Explain Momentum?", Journal of Finance | 米国では業種モメンタムが強い。ただし Swinkels (2002) は**日本では業種モメンタムがほとんど見られない**と報告 |
| 出来高が急に増えた株はその後強い | Gervais, Kaniel & Mingelgrin (2001) "The High-Volume Return Premium", Journal of Finance | 個別株の話。業種の単位で成り立つかは示していない |
| グロース株・不動産は金利に弱い | Dechow, Sloan & Soliman (2004) "Implied Equity Duration", Review of Accounting Studies | 将来の利益に価値が偏る株（デュレーションが長い）ほど金利上昇に弱い |

## 日本のデータで確かめたこと

1. **業種の割り当て（最初の版）は一部が通説どおりではなかった。**
   金利への反応（国内債券ETF 2510 が下がる＝金利が上がる週の超過リターン）を測ると、
   - 通説どおり: 銀行（金利β +1.98、t 8.2）・保険（+0.93）は金利上昇に強い。不動産（−1.65、t −6.0）・サービスは金利上昇に弱い
   - 通説と違う: 「金融相場」に入れていた**証券は金利上昇に強い**（+0.48、t 2.4）。「業績相場」に入れていた**非鉄金属は金利上昇に強く**（+1.13）、**化学は金利上昇に弱い**（−0.67、t −4.3）
2. **業種の金利への反応は時期で入れ替わる。** 2018〜22年と2023〜26年で、金利βの業種の並びの一致は0.43しかない。
   輸送用機器・機械・鉄鋼は、前半は金利上昇の週に強く、後半は弱い。後半は「国内金利の上昇＝円高」で輸出株が売られる形になったと考えられる。
   一方、銀行・保険・非鉄・鉱業（金利上昇に強い）、不動産・サービス（弱い）は両方の期間で同じ向き。
   → **業種を局面に固定で割り振るのは誤り**。直近3年の値動きから毎回測り直すように変えた。
3. **「教科書どおり時計回りに回る」は弱い傾向にとどまる。**
   最初の版の時計は、20日ごとに見て時計回り54%（p=0.38、偶然と区別できない）。
   新しい時計（業種の位置を測り直したもの、2021〜）は5日ごとで57%（p=0.01）、20日ごとで58%（p=0.17）。
   ただし1つの型にとどまる日数は**中央値6日**で、浦上の「季節」（数年単位）とはまったく別の、数週間の揺れ。
   → 1日の動きを見て「教科書どおり」と言える根拠はない。
4. **「今日・今週・今月どこに資金が向かったか」は、その先を当てない。**
   1日・1週・1ヶ月・3ヶ月の業種の相対騰落、売買代金の急増、その組み合わせ（流入スコア）は、翌週・翌月の相対騰落とほぼ無相関（|t|<2.1）。
   売買代金が急増した週の翌週は、むしろわずかに弱い（t −2.1）。
5. **12-1ヶ月の業種モメンタム（過去12ヶ月から直近1ヶ月を除いた相対騰落）は、弱いが一貫してプラス。**
   上位5業種を毎月持つと対TOPIX 年+10.0%（t 2.9）。上位−下位の差は 年+7.5%（t 1.5）で、統計的には弱い。前半・後半とも同じ向き。
   ただし代表銘柄は今の大型株なので、生き残った銘柄だけを見ている偏りがあり、水準（+10%）は割り引いて見る。

## アプリの修正

- 時計の軸を「水準」から「変化の向き」にした。金融相場は不況下の株高なので、「景気 強い × 金利 低い」に置くのは誤り。
  縦軸＝景気敏感株が強い⇄ディフェンシブが強い、横軸＝金利上昇に強い株が強い⇄金利低下に強い株が強い。
- 業種を4局面に手で割り振るのをやめ、33業種すべてを直近3年の感応度で置き、その位置で4つの型に分けた。
- 見出しを「いま資金が向かっているのは○○相場」から「業種の動きは○○相場型」に変えた（局面そのものを当てているのではない）。
- 33業種の資金流出入（日・週・月）は「いま何が起きているか」の表示とし、予測力がないことを画面に書いた。
- 「投資推奨セクター」は、検証で唯一プラスだった 12-1ヶ月モメンタムの上位5業種を「注目業種」として出す。根拠の強さ（t 1.5）も画面に書く。
- Yahoo のデータの誤り（1306 が2日だけ1/10になるなど）を取り除くようにした（`kabu_cycle/clean.py`）。最初の版ではこれで円の大きさがずれていた。

## 出典

- [Stangl, Jacobsen & Visaltanachoti, Sector Rotation over Business Cycles（Massey Univ.）](https://mro.massey.ac.nz/items/ccadcb8d-2658-456b-9aab-4ba840fba845)、[The Myth of Sector Rotation](https://acfr.aut.ac.nz/__data/assets/pdf_file/0005/294287/The-Myth-of-Sector-Rotation-non-blind.pdf)、[CXO Advisory の要約](https://www.cxoadvisory.com/economic-indicators/perfect-sector-rotation)
- [Conover et al., Sector Rotation and Monetary Conditions（CXO Advisory の要約）](https://www.cxoadvisory.com/economic-indicators/sector-rotation-based-on-monetary-policy/)
- [Merrill Lynch, The Investment Clock](https://ks3-cn-beijing.ksyun.com/attachment/114caaf9991619a15e81a0a4b590837f)、[Monevator の解説](https://monevator.com/investment-clocks/)
- [浦上邦雄『相場サイクルの見分け方』の紹介（ウォーカープラス）](https://www.walkerplus.com/article/1152155)、[マネーポストの解説](https://www.moneypost.jp/311458)
- [Moskowitz & Grinblatt, Do Industries Explain Momentum?](https://typeset.io/pdf/do-industries-explain-momentum-191hzflc9e.pdf)、[Swinkels (2002) Journal of Asset Management](https://ideas.repec.org/a/pal/assmgt/v3y2002i2d10.1057_palgrave.jam.2240071.html)
- [Gervais, Kaniel & Mingelgrin, The High-Volume Return Premium](https://econpapers.repec.org/RePEc:bla:jfinan:v:56:y:2001:i:3:p:877-919)
- [Dechow, Sloan & Soliman, Implied Equity Duration](https://deepblue.lib.umich.edu/items/82a14f0a-ea44-44d1-8a86-3d19483f23ad)

文献は要約・抄録で確かめたものが多く、原論文の全文までは読めていない（数値は要約からの引用）。
