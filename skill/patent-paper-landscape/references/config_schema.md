# config.json の項目

`init` が雛形を作ります。完成例は `themes/solid_state_battery/config.json`。

| キー | 内容 |
| :--- | :--- |
| `slug`、`out_slug` | テーマのフォルダ名、公開フォルダ名（`docs/<out_slug>/`） |
| `title`、`made` | レポートの題名、作成年月 |
| `index_title`、`index_summary` | 一覧ページの見出しと説明 |
| `base_url` | 公開サイトのURL。PDFから名寄せ対応表へのリンクに使う。公開するなら必ず入れる |
| `pat_years`、`paper_years` | `[開始年, 終了年]`。特許は最先出願年、論文は発行年。開始年は揃える |
| `split` | 前半と後半を分ける年（後半の最初の年） |
| `paper_recent_from` | 「最近の上位論文」の開始年 |
| `queries` | `{"ja", "zh", "ko", "en"}` の検索式。使わない言語はキーごと消す |
| `scite.population` | 論文の母集団の条件（`title`、`date_from`、`date_to`） |
| `scite.denominator_abstract` | 抄録ありの論文を数える条件 |
| `scite_items` | `{項目名: 抄録の条件}`。項目名は `dict` と同じ文字列 |
| `dict` | `{"課題": {項目名: 正規表現}, "用途": {…}, "要素技術": {…}}` |
| `require` | 残すファミリーの必須語。正規表現1本、または `{"term", "broad", "with", "not"}`（[cleansing.md](cleansing.md)）。不要なら `null` |
| `exclude` | `{"label", "strip", "keep"}`。隣接技術だけの出願を外す。不要なら `null` |
| `subset` | `{"label", "pattern"}`。範囲を狭めた集計を併記する。不要なら `null` |
| `norm`、`ja`、`norm_basis` | テーマ固有の名寄せ規則。共通の規則（`references/applicants.json`）より先に適用 |
| `affiliation_skip` | 国別の合計から外す機関（上部組織と重なるもの） |
| `fterm_rows` | レポートに載せるFターム `[[コード, 区分, 名称], …]`。空なら節ごと消える |
| `precision.population` | 母集団の標本の結果（任意の形） |
| `precision.items` | `{項目名: [適切な件数, 確認した件数]}` |
| `text` | 本文。[report_writing.md](report_writing.md) を参照 |

## `analyze` の表示

| ラベル | 内容 |
| :--- | :--- |
| KPI、TREND | 総数、年別のファミリー数と論文数 |
| OFFICE、OFFY | 出願先の件数と比率、年別 |
| APPALL、APPLATE、APPRISING、APPOFF | 出願人の上位25、後半の比率、直近3年に集中する出願人、出願先別の上位 |
| SCOPE、EXCLUDED | `subset` の集計、除外したファミリー数と出願数 |
| NAMESTAT、PRECISION | 名寄せ前後の数、精度の合計と90%未満の項目 |
| IPC、FTERM | 技術分類 |
| BASE | 直近3年比率の全体平均（特許、論文） |
| ITEM | 項目ごとの件数、出現率、前半・後半、直近3年比率、論文側の値 |
| HEATOFF、HEATAPP | 出願先別・出願人別の出現率の上位7項目 |
| NET | 共起の強い組（リフト値） |
| TOPCITED、INSTCOUNTRY | 被引用の多い出願、上位機関の国別合計 |

## 集計の定義

- **ファミリー**：`family_id` が同じ出願を1件と数える。年は最先出願年。
- **出願先**：公報の発行国。番号の末尾が `W` のものはPCT国際出願。
- **出現率**：項目の正規表現が、ファミリーの名称・要約のどこかに当たった割合。出願先別は出願単位。
- **直近3年比率**：その項目に当たった件数のうち、最後の3年に入る割合。
- **共起**：同時に現れる件数が偶然の期待値の1.25倍以上の組。各項目につき強い順に3本まで。
- **論文の出現率**：抄録がある論文（`denominator.json`）に対する割合。
- **反論の割合**：反論 ÷（支持＋反論）。合計が100件に満たない項目は、数件の差で大きく動くため「—」と表示します。
