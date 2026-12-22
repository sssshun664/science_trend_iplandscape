# science_trend_iplandscape

先端技術テーマについて、**論文と特許の公開データをLLMが自律的に取得・集計・考察**し、技術動向レポート（IPランドスケープ）を作成する実験です。
検索式の設計から図表入りレポートの執筆までをLLM（Claude）が担当し、件数の集計はすべてスクリプトで行っています。

## レポート

GitHub Pages：<https://sssshun664.github.io/science_trend_iplandscape/>

| テーマ | 特許ファミリー | 論文 | レポート |
| :--- | ---: | ---: | :--- |
| ニューロモルフィック技術 | 2,670 | 17,657 | [docs/neuromorphic](docs/neuromorphic/index.html) |
| メタレンズ | 1,393 | 2,530 | [docs/metalens](docs/metalens/index.html) |
| 全固体電池 | 10,019 | 7,959 | [docs/solid_state_battery](docs/solid_state_battery/index.html) |
| デジタルツイン（初回試行） | 3,415 | 18,046 | [docs/digital_twin](docs/digital_twin/index.html) |

### Patentfield API ＋ Scite MCP 版

同じ進め方で、情報源を商用データベースに替えたレポートです。特許を Patentfield API、論文と引用を Scite MCP から取得しています。

| テーマ | 特許ファミリー | 論文 | レポート |
| :--- | ---: | ---: | :--- |
| 全固体電池 | 12,487 | 14,178 | [レポートを開く](https://sssshun664.github.io/science_trend_iplandscape/solid_state_battery_pf_scite/)　／　[PDF](https://sssshun664.github.io/science_trend_iplandscape/solid_state_battery_pf_scite/report.pdf)　／　[まとめスライド（A4横4枚）](https://sssshun664.github.io/science_trend_iplandscape/solid_state_battery_pf_scite/slides.html) |

公開データ版に加えて、次の内容を扱っています。

- 日本語・英語・中国語・韓国語の4言語での検索と分類（中国・韓国の出願を原語の公報で拾う）
- 名寄せ済みの出願人名による、出願人別の重点比較
- Fタームによる日本出願の目的別内訳
- 論文の被引用数と、引用のされ方（支持・反論）による技術項目の比較

スクリプトと手順は **[pf_scite/README.md](pf_scite/README.md)** にあります。テーマごとの設定ファイルを書き換えれば、他のテーマにも使えます。

テーマは「2031年のテクノロジー 期待度ランキング」に挙がる技術から、分野の異なる3件（AI、エレクトロニクス、エネルギー）を選びました。

## 調査手順（リサーチャー向けの説明）

> 元データの項目と、各図表への加工方法の詳細は **[METHOD.md](METHOD.md)** にまとめています。特に「4. 課題・用途・要素技術の分析」「共起ネットワーク」「急増テーマ」の作り方を、実データの例つきで説明しています。

人が行う調査との対応が分かるように、各工程で「LLMが判断したこと」と「スクリプトが機械的に行ったこと」を分けて示します。

### 全体の流れ

| # | 工程 | LLMが行うこと | スクリプトが行うこと |
| :-: | :--- | :--- | :--- |
| 1 | 検索式の設計 | テーマの中核語・類義語・表記ゆれを検討し、特許用の正規表現と論文用の検索式を作る | — |
| 2 | 母集団の取得 | 件数とヒット内容を見て検索式を見直す | 特許・論文データの取得と保存 |
| 3 | 分類辞書の設計 | 頻出語を見て、課題・用途・要素技術の分類項目と判定語を決める | 頻出語の抽出 |
| 4 | 辞書の点検 | 各項目のヒット例を読み、誤検出を直す | ヒット例の無作為抽出 |
| 5 | 集計 | 出願人の表記ゆれを見て名寄せ規則を作る | 年次・国別・出願人・IPC・出現率・共起の集計 |
| 6 | 考察・執筆 | 集計結果を読み、要点・出願人の特徴・技術俯瞰・結論を書く | — |
| 7 | 検証 | 本文の数値を集計結果と突き合わせて直す | 図表入りHTMLの生成 |

### データソース

| 対象 | ソース | 内容 |
| :--- | :--- | :--- |
| 特許 | Google Patents Public Data（BigQuery） | 全世界の公報。英語（機械翻訳を含む）の題名・要約、出願人、IPC、優先日、ファミリー |
| 論文 | OpenAlex | 題名・抄録、著者所属、キーワード。全件の集計値と、無作為抽出2,000件の本文 |

いずれも無料で利用できる公開データです。

### 各工程の詳細

**1. 検索式の設計**
特許は題名・要約への正規表現、論文は題名・抄録へのフレーズ検索で母集団を定義します。対象期間は、特許が最先優先年で10年間、論文が発行年で12年間です。

**2. 母集団の取得と検索式の見直し**
最初の検索結果の頻出語を確認し、取りこぼしがあれば検索式を補強します。今回は、中国語公報の英訳でメタレンズが "superlens"、スパイキングニューラルネットワークが "pulse neural network" と訳されていることが分かり、これらを追加して取り直しました（メタレンズの公報数は2,059件から2,735件に増加）。

**3. 分類辞書の設計**
書誌的な集計（年次、国別、出願人、IPC）はデータベースのメタデータを使いますが、内容の分析はメタデータを使いません。題名と要約（抄録）の文章に、ここで作る辞書を当てはめて判定します。
特許要約と論文抄録の頻出語を見て、課題・用途・要素技術の3区分で分類項目を作ります。各項目は正規表現で定義し、同じ辞書を特許と論文の両方に適用します。これにより、特許と論文を同じ物差しで比較できます。

**4. 辞書の点検**
項目ごとにヒットした文を無作為に取り出して読み、誤検出を直します。今回見つかった例：

- 「集光効率」（efficien）が coefficient に一致 → 除外条件を追加
- 「プレス」（press）が suppress、impressive に一致 → 語境界を指定
- 「線形性」（linearity）が nonlinearity に一致 → 除外条件を追加
- 「リチウム金属」が lithium metal oxide（正極材料）に一致 → 除外条件を追加

この工程を省くと、数値がもっともらしく見えても誤った結論になります。

**5. 集計**

- 特許の件数単位は「特許庁×ファミリー」です。同じ出願の公開公報と登録公報は1件と数えます。全体件数はファミリー単位、年は最先優先年です。
- 出願人はグループ会社や表記ゆれを名寄せします（例：Toyota Motor Corp と Toyota Motor Co Ltd）。
- 論文の国は第一著者の所属国です。
- 出現率は、分類項目に該当する文書の割合です。1文書が複数項目に該当することがあります。
- 直近3年比率は、対象期間の件数に占める直近3年の割合です。全体平均より高い項目が、近年伸びているテーマです。
- 共起ネットワークは、同じ文書に同時に現れやすい項目の組（リフト値1.4以上）を線で結んだものです。

**6. 考察・執筆**
出願人ごとの技術的特徴は、その出願人の特許で出現率が全体より高い分類項目から読み取っています。技術俯瞰の「先行」欄は、特許と論文の出現率の比較に基づきます。

**7. 検証**
本文に書いた件数・比率・順位を、集計結果と1つずつ突き合わせます。

### 読むときの留意点

- 特許は英語（機械翻訳を含む）の題名・要約で検索しています。訳語の表記ゆれにより、非英語圏の公報は一部取りこぼす可能性があります。
- 出現率は題名・要約に語が現れた割合であり、請求項や本文の内容までは見ていません。
- 論文の本文分析は無作為抽出2,000件に基づくため、比率には±2ポイント程度の誤差があります。
- 分類辞書はテーマごとにLLMが設計したもので、項目の切り方によって結果の見え方は変わります。辞書は `themes/<テーマ>/config.json` で確認・修正できます。
- デジタルツインのレポートは初回試行で、検索期間（特許2012〜2021年、論文2012〜2023年5月）と一部の章構成が他の3件と異なります。

## リポジトリ構成

```
docs/                              公開レポート（GitHub Pages）
themes/<テーマ>/config.json          テーマごとの設定（検索式、分類辞書、名寄せ規則、本文）
skill/ip-landscape-report/         Claude用のSkill一式
  SKILL.md                         LLMに渡す作業手順書
  scripts/ipl.py                   取得・集計・レポート生成（Python標準ライブラリのみ）
  scripts/report_template.html     レポートのテンプレート
  references/                      設定項目の説明、辞書の誤検出例、設定の完成例
dist/ip-landscape-report.skill     Skillの配布用パッケージ（zip）
pf_scite/                          Patentfield API＋Scite MCP 版の一式（pfs.py、テンプレート、テーマ設定、手順書）
```

取得した生データ（`data/`）はリポジトリに含めていません。 APIのトークンなどの認証情報も含めていません（環境変数で渡します）。

## Skillとして使う

`skill/ip-landscape-report/` を、Claude Codeのプロジェクトの `.claude/skills/`（または `~/.claude/skills/`）にコピーします。その後は「〇〇の技術動向を論文と特許から調査してレポートにして」と依頼すると、Skillの手順に沿って調査が進みます。

新しいテーマで書き換えが必要なのは `themes/<テーマ>/config.json` だけです。スクリプトとテンプレートは共通です。

## 手動で再実行する

BigQueryを使えるGoogle Cloudプロジェクト（`bq` コマンド）とPython 3.9以上が必要です。リポジトリのルートで実行します。

```bash
IPL=skill/ip-landscape-report/scripts/ipl.py
python3 $IPL init <slug> "〇〇に関する論文・特許調査分析"   # 設定の雛形を作る
python3 $IPL sql <slug> > data/population.sql
bq query --use_legacy_sql=false --dry_run < data/population.sql          # 容量の見積もり（約170GB）
bq query --use_legacy_sql=false --maximum_bytes_billed=200000000000 --format=json --max_rows=400000 < data/population.sql > data/population.json
python3 $IPL split data/population.json <slug>
python3 $IPL papers <slug>
python3 $IPL terms <slug>      # 頻出語（辞書設計用）
python3 $IPL inspect <slug>    # 辞書のヒット例（点検用）
python3 $IPL analyze <slug>    # 集計
python3 $IPL check <slug>      # 設定の不備を検出
python3 $IPL build <slug>      # レポート生成
python3 $IPL index             # 一覧ページ更新
```

複数テーマは `sql` と `split` にまとめて渡すと、BigQueryの走査は1回で済みます。

## ライセンス・出典

- 特許データ：Google Patents Public Data（IFI CLAIMS Patent Services / Google、CC BY 4.0）
- 論文データ：OpenAlex（CC0）
- グラフ描画：Apache ECharts（Apache License 2.0）
