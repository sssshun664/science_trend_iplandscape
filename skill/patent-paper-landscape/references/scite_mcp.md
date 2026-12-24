# Scite MCP の使い方と転記の形式

使うツールは `bibliometrics` です。論文1件ずつではなく、条件に合う論文全体の集計が返ります。1テーマの目安は「5 ＋ 技術項目の数」コールです。残り回数は `manage_subscription`（引数なし。回数に数えない）で確認します。従量課金の設定は変更しません。

`PFS scite <slug>` が、`config.json` の条件から呼び出しの引数を作って一覧表示します。

## 条件の書き方

- 母集団は `title` で絞ります。`term` は本文も対象になり、関係の薄い論文が多く混ざります。
- 技術項目は、母集団の `title` 条件に `abstract` の条件を足します。
- `denominator_abstract` は、抄録が収録されている論文を数えるための条件です。その分野ならほぼ必ず抄録に出る一般語を `OR` で並べます。出現率の分母になります。
- **検索語は語幹で照合されます。** 語尾の違う別の語まで当たるので、派生語（-ization、-ion、-er など）は単独で使わず、引用符つきの句にします。確認した例：

| 使った語 | 誤って当たった語 | 直し方 |
| :--- | :--- | :--- |
| `auralization` | aural（聴覚・難聴の医学論文） | 使わない |
| `localization` | local | `"sound localization"`、`"localization error"` |
| `individualized` | individual | `"individual HRTF"`、`"HRTF individualization"` |
| `immersion` | immersive（母集団の語そのもの） | `"sense of immersion"` |
| `diffusion` | diffuseness | `"diffusion model"` |

- 多義語も避けます。例：`stage`（multi-stage）、`driver`（スピーカーユニット）、`presence`（in the presence of）。
- 条件を決めたら、応答の `top_papers` の題名を見ます。無関係な題名があれば、語幹一致か多義語を疑います。

## ファイルの形式（`themes/<slug>/scite/`）

**population.json** — 年別（`group_by=year`）の結果

| キー | 応答のどこから取るか |
| :--- | :--- |
| `query` | 使った条件 |
| `total_papers` | `total_papers` |
| `citations`、`supporting`、`contrasting`、`mentioning`、`per_paper` | `citations` の中 |
| `overview` | `overview`（`annual_growth_rate_pct` が必要） |
| `h_index` | `indices.h_index` |
| `uncited_rate`、`cited_100_plus` | `distribution` の中 |
| `year` | `buckets` を `{"2015": [papers, citations, supporting, contrasting], …}` に直す |
| `top_papers` | `[DOI, 題名, 年, 掲載誌, 被引用数, 支持, 反論]` の配列 |
| `recent_top` | 期間を直近に絞って呼んだときの `top_papers`。同じ形式 |

**affiliation.json** — `[機関名, 所在国, 論文数, 被引用数, 1論文あたり被引用数, 支持, 反論]` の配列。応答のキーは `nanjing-university-1ke` のような記号なので、日本語の機関名に直し、所在国を付けます。

**journal.json** — `[掲載誌, 論文数, 1論文あたり被引用数]` の配列

**denominator.json** — `{"abstract": 条件, "total", "mean", "year": [年別件数]}`

**items.json** — `{"項目名": {"abstract": 条件, "total", "citations", "supporting", "contrasting", "mean", "year": [年別件数]}}`。項目名は `dict` と**同じ文字列**にします。`mean` は `citations.per_paper.mean` です。

## 転記で間違えやすい点

- **0件の年は応答に出てきません。** `year` の配列には 0 を入れて、期間の年数に揃えます（`check` と `scite` が合計と年数を検査します）。
- 掲載誌名は小文字で返り、誤っていることもあります。例：DOIが `10.1038/s41565-` の論文は Nature Nanotechnology だが、`nature physics` と返ることがある。上位論文はDOIと見比べて直します。
- 上部組織と下部組織が両方出ることがあります（中国科学院とその研究所、大学と附属研究所）。国別の合計で二重に数えないよう、下部組織を `config.json` の `affiliation_skip` に入れます。
- 国別の件数は上位機関の合計です。全論文の国別シェアとして書きません。
- 最近の論文は被引用数が少なくなります。発行年の違う項目を被引用数だけで比べません。
