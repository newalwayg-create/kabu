# 親子上場の調査（2026-12-16）

上場会社が大株主（20%以上）になっている上場会社の一覧と、親による完全子会社化（TOB）の候補の目安。

```bash
python research/oyako/fetch.py     # 全銘柄の大株主上位3社（約30分、途中から再開できる）
python research/oyako/analyze.py   # 親の特定と PBR などの指標
python research/oyako/prices.py    # 1年の株価、TOB型の値動きの判定
python research/oyako/report.py    # output/oyako/report.md と pairs.csv
```

- 親の判定: 大株主名を上場会社名と照合。子会社経由の保有（JFEスチール→JFE HD、NTTドコモ→NTT など）と、同名の別会社は `alias.json` で手当て。
- 大株主は Yahoo!ファイナンスの上位3社（直近の有報・四半期時点）。4位以下の親や海外上場の親（ロシュ、オラクル等）は拾えない。
- 結果: 親が50%以上 113社、40〜50% 57社、20〜40% 254社（3,691社中）。
- TOB候補スコアは「親が買いやすいか」を数えただけの目安で、過去データでは検証していない（過去時点の大株主データがないため）。
