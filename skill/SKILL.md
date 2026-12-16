---
name: ip-landscape-report
description: 技術テーマについて、特許（Google Patents Public Data / BigQuery）と論文（OpenAlex）の公開データを取得・集計し、図表と共起ネットワーク入りの技術動向レポート（HTML）を作成する。「〇〇の技術動向を調査して」「IPランドスケープを作って」「論文と特許の動向レポート」といった依頼で使う。
---

# 論文・特許による技術動向レポートの作成

1テーマにつき `themes/<slug>/config.json` を1つ作り、`scripts/ipl.py` で取得・集計・生成する。
LLMの仕事は config.json を埋めること（検索式、分類辞書、名寄せ、本文）であり、件数は必ずスクリプトの出力を使う。

## 原則

- 件数・比率をLLMが数えたり推測したりしない。本文の数値は `analyze` の出力から転記する。
- レポートは完成版として書く。実施できなかった分析や手法上の言い訳は本文に書かない。データにない属性の推定はしない。
- BigQueryは必ず `--dry_run` で見積もり、`--maximum_bytes_billed` を付ける（1回約170GB、無料枠は月1TiB）。複数テーマは1回のクエリにまとめる。
- OpenAlexはキーなしで1日約100回まで。取得結果は `data/<slug>/` に保存され、再実行時は再取得しない。
- 認証切れ（`gcloud auth login`）などユーザー操作が必要な場合は依頼する。

## 手順

### 1. config.json の骨格を作る

```json
{"slug":"...", "title":"〇〇に関する論文・特許調査分析",
 "patent_regex":"小文字の正規表現（RE2）", "paper_search":"\"phrase a\" OR \"phrase b\"",
 "pat_years":[2014,2023], "paper_years":[2014,2025],
 "dict":{}, "norm":[], "ja":{}, "text":{}}
```

- 期間の既定：特許は最先優先年で直近の確定10年（公開までの18か月を見込む）、論文は直近の確定年まで12年。
- `patent_regex` は英訳の表記ゆれ（ハイフン、複数形、中国語・日本語公報の直訳語）を含める。

### 2. 取得

```bash
python3 scripts/ipl.py sql <slug...> > data/population.sql
bq query --use_legacy_sql=false --dry_run < data/population.sql
bq query --use_legacy_sql=false --maximum_bytes_billed=200000000000 --format=json --max_rows=400000 < data/population.sql > data/population.json
python3 scripts/ipl.py split data/population.json <slug...>
python3 scripts/ipl.py papers <slug>
```

### 3. 検索式の見直し

`python3 scripts/ipl.py terms <slug>` で頻出語を見る。テーマの別表記（例：metalens が superlens、spiking が pulse）が見つかれば `patent_regex` に足して取り直す。無関係な語が多ければ絞る。

### 4. 分類辞書（dict）

- 区分は3つ（既定：課題／用途／要素技術）。各区分5〜15項目、`{"項目名": "正規表現"}`。
- 項目は頻出語とテーマ知識から決める。特許と論文の両方に同じ辞書が適用される。

### 5. 辞書の点検（必須）

`python3 scripts/ipl.py inspect <slug> 2` で各項目のヒット文を読む。典型的な誤検出：

- 部分一致（efficien→coefficient、press→suppress、linearity→nonlinearity、organic→inorganic、implant→ion implant）
- 一般語（building、mining、cutting、cell、display）
- 複合語の別の意味（lithium metal oxide）

語境界 `\b`、否定の先読み・後読み、複合語での限定で直す。

### 6. 名寄せ（norm, ja）

`analyze` の APPALL/APPOFF を見て、同一グループの表記ゆれを `norm`（`[正規表現, 表示名]`、大文字の出願人名に適用）にまとめる。`ja` は出願人・機関の表示名の置換表。

### 7. 集計と本文（text）

`python3 scripts/ipl.py analyze <slug>` の出力を読み、`text` を書く。

| キー | 内容 |
| :--- | :--- |
| lead | 冒頭の要約（3文程度、結論から） |
| definition | 技術の定義と対象範囲 |
| pat_cond, paper_cond | 検索条件の説明 |
| trend, country, players, inst, net | 箇条書き（各2〜4点） |
| app_table | `[出願人, 主な出願内容]`。APPDICT（出願人ごとに全体より出現率が高い項目）に基づいて書く |
| ipc, cmp, shift, recent | 各1段落 |
| kw | 論文キーワードの和訳表（任意） |
| map | 技術俯瞰 `[ステップ, 要素技術, 課題, 先行]`。先行は「特許」「論文」「同水準」。CMPの特許・論文比で決める |
| conclusions | `[太字の見出し, 説明]` を5点程度 |

文章は平易な日本語で、1文1論点、結論を先に書く。

### 8. 生成と検証

```bash
python3 scripts/ipl.py build <slug>     # docs/<slug>/index.html
```

- 本文の件数・比率・順位・「何年に逆転」などの記述を、`analyze` の出力と1つずつ突き合わせる。
- ブラウザで開き、コンソールエラーがないこと、全グラフが描画されていること、空の段落がないことを確認する。
- `docs/index.html` の一覧に追加する。

## 集計の定義

- 特許の単位：特許庁×ファミリー（公開・登録の重複を除く）。全体件数はファミリー単位。年は最先優先年。
- 論文の国：第一著者の所属国。欧州は欧州各国の合算。
- 直近3年比率：対象期間に占める直近3年の割合。全体平均を基準線として表示。
- 共起：リフト値1.4以上かつ最小件数以上の組を、各項目の上位3本に絞って描画。
