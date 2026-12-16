# 分類辞書の誤検出：典型例と直し方

`inspect` でヒット文を読むと、ほぼ毎回いくつか見つかる。直さないと、もっともらしい数値のまま誤った結論になる。

## 部分一致

| 意図 | 書いた正規表現 | 誤って一致した語 | 直し方 |
| :--- | :--- | :--- | :--- |
| 効率 | `efficien` | coefficient | `(?<!co)efficien` |
| プレス | `press` | suppress, impressive, express | `\bpress(ing|ed)?\b` |
| 線形性 | `linearity` | nonlinearity | `(?<!non)linearity` |
| 有機 | `organic` | inorganic | `\borganic` |
| 積層 | `laminat` | delamination | `(?<!de)laminat` |
| 採鉱 | `mining` | determining, data mining | `(?<!data )\bmining\b` |
| 埋め込み型 | `implant` | ion implantation | `implantable` |

## 一般語・多義語

| 意図 | 問題の語 | 直し方 |
| :--- | :--- | :--- |
| 建築 | building（building a model） | `\bbuildings\b|building (information|energy|...)` のように複合語で限定 |
| 機械加工 | cutting（cutting-edge） | `cutting (tool|process|force)` |
| リチウム金属負極 | lithium metal（lithium metal oxide は正極材料） | `lithium metal(?! (composite )?oxide)` |
| ゲーム | game（game theory） | `video game|serious game|gaming` |
| 略語 | ar, led, sin, gan など | `\bar\b` のように語境界を付けるか、使わない |

## 点検の観点

- 特許と論文で出現率が極端に違う項目は、片方だけで誤検出していることがある。
- 出現率が30%を超える項目は、語が一般的すぎないか確認する。
- 出現率が1%未満の項目は、グラフに出ても読み取れないので統合か削除を検討する。
- 中国語公報の英訳は直訳語が多い。`terms` で見つけた訳語を辞書にも足す。
- `patent_regex`（BigQuery、RE2）では先読み・後読みが使えない。`dict`（Python）では使える。
