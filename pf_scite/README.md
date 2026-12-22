# Patentfield API ＋ Scite MCP 版

特許を **Patentfield API**、論文と引用を **Scite MCP** から取得して、技術動向レポートを作るための一式です。
公開データ版（`skill/ip-landscape-report/`）と同じく、検索式・分類辞書・考察文はLLMが作り、件数の集計はすべてスクリプトが行います。

作成例：[全固体電池（Patentfield API＋Scite MCP版）](../docs/solid_state_battery_pf_scite/index.html)

## 構成

```
pf_scite/
  pfs.py                         取得・集計・レポート生成（Python標準ライブラリのみ）
  report_template.html           レポートのテンプレート
  themes/<テーマ>/config.json     テーマごとの設定（検索式、分類辞書、名寄せ規則、本文）
  themes/<テーマ>/scite/*.json    Scite MCP の集計結果（LLMが転記したもの）
```

取得した公報データは `data/pf_scite/<テーマ>/` に保存され、リポジトリには含めません。

## 認証情報の扱い

- Patentfield のトークンは **環境変数で渡します**。スクリプトや設定ファイルには書きません。

  ```bash
  export PF_TOKEN_FILE=/path/to/token.txt   # トークンだけを書いたファイル（リポジトリの外に置く）
  ```

  `PF_TOKEN` に直接入れることもできます。
- Scite MCP は Claude のコネクタとして接続します。スクリプトからは呼びません。

## 2つの情報源で使っている機能

| 情報源 | 機能 | レポートでの用途 |
| :--- | :--- | :--- |
| Patentfield API | 全文検索（名称・要約）と最先出願日の条件 | 母集団の取得。日本語・英語・中国語・韓国語の検索式を別々に投げる |
| Patentfield API | 名寄せ済み出願人名（`docdb_applicants`、`apm_applicants`）、`family_id`、`earliest_app_date` | 出願人ランキング、ファミリー単位の集計、年次推移 |
| Patentfield API | `ipcs`、`fterms` と分類名称つきの集計（`group_conditions`） | 技術分類の構成、日本出願の目的別内訳 |
| Patentfield API | `title`／`abstract`（原文）、`en_title`／`en_abstract`、`citing_count` | 課題・要素技術の分類、共起ネットワーク、被引用の多い出願 |
| Scite MCP | `bibliometrics`（タイトル・抄録の条件、年・機関・掲載誌での集計） | 論文数の推移、主要機関、掲載誌、技術項目別の件数と被引用 |
| Scite MCP | Smart Citations（引用文の支持・反論・言及の分類） | 技術項目ごとの支持・反論の件数 |

## 手順

以下の `<slug>` はテーマのフォルダ名です。`themes/solid_state_battery/` を複製して書き換えるのが早道です。

### 1. 検索式を作る（`config.json` の `queries`）

言語ごとに1本ずつ検索式を書きます。Patentfield は公報を原語で収録しているため、中国・韓国の出願は中国語・韓国語で検索します。

- `OR` と `"引用符つきの句"` が使えます。
- 日本語・中国語・韓国語は部分一致で当たります。**英語は単語単位**で、語を途中で切ると当たりません（`batter` では `battery` に当たらない）。単数形・複数形・ハイフンの有無を並べます。
- 検索式が長すぎるとエラーになります。言語別に分けるのはこのためでもあります。
- 短い英単語は他言語の語に当たることがあります。件数と出願先の内訳で確認します。

### 2. 特許を取得する

```bash
python3 pf_scite/pfs.py fetch <slug>
```

検索式 × 最先出願年ごとに最大1,000件ずつ取得し、`data/pf_scite/<slug>/pf/` に保存します。取得済みのファイルは飛ばすので、途中で止めても再開できます。

リクエスト数には上限があります（分・時・日単位）。スクリプトは16秒間隔で送ります。目安は「言語数 × 年数 ＋ 1,000件を超えた年のページ数」で、全固体電池（4言語 × 10年）は65リクエストでした。

```bash
python3 pf_scite/pfs.py labels <slug>
```

日本出願の Fターム・IPC の上位を分類名称つきで表示します（1リクエスト）。`config.json` の `fterm_rows`（レポートに載せるFターム）と `text.ipc_label`（IPCの名称）を書く材料にします。

### 3. 論文を Scite MCP で集計する（`themes/<slug>/scite/`）

LLM が Scite MCP の `bibliometrics` を呼び、結果を次の5ファイルに転記します。1コールが月間上限の1回分になるので、コール数は「4 ＋ 技術項目の数」程度に収めます。

| ファイル | Scite への問い合わせ | 形式 |
| :--- | :--- | :--- |
| `population.json` | タイトル条件＋発行年の範囲。年別に集計 | `total_papers`、`citations`、`supporting`、`contrasting`、`mentioning`、`per_paper`、`overview`、`h_index`、`uncited_rate`、`cited_100_plus`、`year`（`{"2015": [論文数, 被引用数, 支持, 反論], …}`）、`top_papers`・`recent_top`（`[DOI, 題名, 年, 掲載誌, 被引用数, 支持, 反論]`） |
| `affiliation.json` | 同じ条件を機関で集計（上位60程度） | `[機関名, 所在国, 論文数, 被引用数, 1論文あたり被引用数, 支持, 反論]` の配列。所在国はLLMが付ける |
| `journal.json` | 同じ条件を掲載誌で集計 | `[掲載誌, 論文数, 1論文あたり被引用数]` の配列 |
| `denominator.json` | 母集団のうち抄録があるもの（抄録に分野の一般語を含む条件） | `total`、`mean`、`year`（年別の件数の配列） |
| `items.json` | 技術項目ごとに、抄録への条件を1コールずつ | `{項目名: {"abstract": 条件, "total", "citations", "supporting", "contrasting", "mean", "year": [年別件数]}}` |

注意点：

- 条件は `title`／`abstract` に掛けます。`term` は本文全体が対象になり、関係の薄い論文が多く混ざります。
- `affiliation` は機関名の一致であり、国での絞り込みには使えません。国別の件数は、上位機関に所在国を付けて合計します。上部組織と重なる機関（例：中国科学院とその研究所）は `config.json` の `affiliation_skip` に入れて二重計上を避けます。
- `items.json` の項目名は、`config.json` の `dict` の項目名と**同じ文字列**にします。一致した項目だけが特許と論文の比較に使われます。

### 4. 分類辞書を作る（`config.json` の `dict`）

「課題」「用途」「要素技術」の各項目に、正規表現を1本ずつ書きます。本文は小文字化・全角半角統一のうえ、同じファミリーの全出願の名称・要約（原文と英訳）を連結したものです。日本語・英語・中国語・韓国語の語を `|` でつなぎます。

```bash
python3 pf_scite/pfs.py inspect <slug> 2
```

項目ごとに、出願先別（日本・中国・韓国・米国）のヒット率とヒット例を表示します。確認する点は2つです。

- ヒット例に誤検出がないか（例：`li metal` が `alkali metal` に当たる、`stationary` が機械部品の「固定部」に当たる）。
- 出願先によってヒット率が極端に低くないか。低い場合はその言語の語が足りていません。

出願人名の表記ゆれは `norm`（正規表現 → 統一名）と `ja`（英字名 → 日本語名）で整えます。

### 5. 集計する

```bash
python3 pf_scite/pfs.py analyze <slug>
```

`data/pf_scite/<slug>/result.json` を書き、レポートに使う数値をすべて表示します。

### 6. 本文を書いてレポートを生成する

`config.json` の `text` に各章の考察文を書きます。**本文に書く件数・比率・順位は、手順5の表示から拾います。**

```bash
python3 pf_scite/pfs.py build <slug>
```

`docs/<out_slug>/index.html` を生成します。

PDFにする場合は、URLの末尾に `#pdf` を付けて開き、ブラウザで印刷します（A4縦。図がベクター形式になり、改ページ位置も印刷用に調整されます）。コマンドで出力する例：

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-pdf-header-footer --window-size=744,1100 --virtual-time-budget=15000 --print-to-pdf="$PWD/docs/<out_slug>/report.pdf" "file://$PWD/docs/<out_slug>/index.html#pdf"
```

`--window-size` の幅744は、図の幅を印刷時の本文幅に合わせるための値です。
一覧ページに載せる場合は `themes/_extra.json` に1行加えて、`python3 skill/ip-landscape-report/scripts/ipl.py index` を実行します。

## 集計の定義

- **ファミリー**：`family_id` が同じ出願を1件と数えます。年は最先出願年です。
- **出願先**：公報の発行国。出願番号の末尾が `W` のものは PCT 国際出願として数えます。
- **出現率**：その項目の正規表現が、名称・要約のどこかに当たったファミリーの割合。
- **前半・後半**：`split` の年で分けます。**直近3年比率**は、その項目に当たった件数のうち最後の3年に入る割合です。
- **共起ネットワーク**：2項目が同じファミリーに現れる件数が、偶然の期待値の1.25倍以上のものを線で結びます（各項目につき強い順に3本まで）。
- **論文の出現率**：抄録が収録されている論文（`denominator.json`）に対する割合です。
- **反論の割合**：反論 ÷（支持＋反論）。

## 読むときの留意点

- 出現率は名称・要約に語が現れた割合で、請求項や明細書本文は見ていません。
- 日本の公報は要約が短いため、同じ項目でも他の出願先より出現率が低く出る傾向があります。出願先どうしの比較は、列の中での順位で見ます。
- 論文の国別件数は上位機関の合計であり、全論文の国別シェアではありません。
- Scite MCP の結果はLLMが転記しています。転記した値は `themes/<slug>/scite/` で確認できます。
