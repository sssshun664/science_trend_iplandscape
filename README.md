# science_trend_iplandscape

技術テーマについて、**特許（Patentfield API）と論文・引用（Scite MCP）をLLMが取得・整備・集計・考察**し、技術動向レポート（IPランドスケープ）を作るための一式です。
検索式と分類の設計、標本の確認、考察と執筆をLLM（Claude）が担当し、件数の集計はすべてスクリプトが行います。

## レポート

一覧：<https://sssshun664.github.io/science_trend_iplandscape/>

| テーマ | 特許ファミリー | 論文 | |
| :--- | ---: | ---: | :--- |
| 空間オーディオ（立体音響） | 3,633 | 3,145 | [レポート](https://sssshun664.github.io/science_trend_iplandscape/spatial_audio/)　／　[PDF](https://sssshun664.github.io/science_trend_iplandscape/spatial_audio/report.pdf)　／　[名寄せ対応表](https://sssshun664.github.io/science_trend_iplandscape/spatial_audio/applicant_names.csv) |
| 全固体電池 | 12,173 | 14,178 | [レポート](https://sssshun664.github.io/science_trend_iplandscape/solid_state_battery_pf_scite/)　／　[PDF](https://sssshun664.github.io/science_trend_iplandscape/solid_state_battery_pf_scite/report.pdf)　／　[スライド（A4横4枚）](https://sssshun664.github.io/science_trend_iplandscape/solid_state_battery_pf_scite/slides.html)　／　[名寄せ対応表](https://sssshun664.github.io/science_trend_iplandscape/solid_state_battery_pf_scite/applicant_names.csv) |

開始当初に公開データで作ったレポート4件も、一覧ページの「初期の試行」に残しています。設定と説明は [archive/](archive/README.md) にあります。

## 新しいテーマで使う

### 生成AIに頼む

- **Claude Code**：このリポジトリを開いて「〇〇の技術動向を調査してレポートにして」と依頼します。[AGENTS.md](AGENTS.md) から手順書が読み込まれます。
- **ほかのプロジェクトで使う**：`skill/patent-paper-landscape/` を `.claude/skills/`（または `~/.claude/skills/`）にコピーします。配布用のファイルは [dist/patent-paper-landscape.skill](dist/patent-paper-landscape.skill) です。
- **ほかの生成AI**：`AGENTS.md` と `SKILL.md` を読ませ、シェルと Scite MCP を使える状態にします。

### 必要なもの

| もの | 用途 |
| :--- | :--- |
| Patentfield API のトークン | トークンだけを書いたファイルをリポジトリの外に置き、`export PF_TOKEN_FILE=/path/to/token.txt` で渡す |
| Scite MCP | 生成AIのコネクタとして接続する |
| Python 3.9以上 | 追加ライブラリは不要 |
| Google Chrome | PDFの出力に使う（任意） |

## 進め方

| # | 工程 | LLMが行うこと | ツール（`pfs.py`）が行うこと |
| :-: | :--- | :--- | :--- |
| 1 | 設定 | テーマの定義と範囲を決める | `init` 雛形を作る |
| 2 | 特許の取得 | 日・英・中・韓の検索式を書き、ヒット例を見て直す | `probe` 件数と例、`fetch` 取得、`labels` 分類名称 |
| 3 | 論文の集計 | Scite MCP を呼び、結果を転記する | `scite` 呼び出しの一覧と転記の検査 |
| 4 | 範囲と分類辞書 | ノイズの除外条件と、課題・用途・要素技術の辞書を作る | `terms` 頻出語、`inspect` ヒット例 |
| 5 | 名寄せ | 統合する・しないを判断し、根拠を残す | `names` 元の表記と、統合漏れの疑いがある組 |
| 6 | 精度確認 | 標本を読んで適切かを判定し、低い項目の辞書を直す | `sample` 無作為抽出 |
| 7 | 集計・執筆 | 集計結果を読んで本文を書く | `analyze` 集計 |
| 8 | 検証・生成 | 本文を集計と突き合わせる | `check` 照合、`build` HTML、`pdf` PDF、`index` 一覧 |
| 9 | 公開 | — | `scan` 認証情報・個人のパス・生データの混入検査 |

```bash
PFS="python3 skill/patent-paper-landscape/scripts/pfs.py"   # bash の場合
$PFS                                                        # コマンド一覧
```

## 数値の読み方

- 特許はファミリー単位、年は最先出願年です。論文は発行年です。
- 出現率は、名称・要約に語が現れたファミリーの割合です。請求項や明細書の本文は見ていません。
- 分類の適合率は、無作為に抜き出した出願をLLMが読んで判定した値です。見落としの割合は測っていません。
- 論文の国別件数は上位機関の合計で、全論文の国別シェアではありません。
- 集計の定義は [config_schema.md](skill/patent-paper-landscape/references/config_schema.md) にあります。

## 構成

```
AGENTS.md / CLAUDE.md              生成AI向けの入口
skill/patent-paper-landscape/
  SKILL.md                         手順書
  scripts/pfs.py                   ツール本体（Python標準ライブラリのみ）
  scripts/*.html                   レポートと一覧ページのテンプレート
  references/patentfield_api.md    検索式の書き方、上限、項目
  references/scite_mcp.md          Scite の呼び出しと転記の形式
  references/cleansing.md          ノイズ除去・分類辞書・名寄せ・精度確認の基準
  references/report_writing.md     本文の書き方
  references/config_schema.md      設定項目、集計の表示と定義
  references/applicants.json       全テーマ共通の名寄せ規則
themes/<テーマ>/                    テーマごとの設定（config.json）と Scite の転記（scite/）
docs/                              公開レポート（GitHub Pages）
dist/                              Skillの配布用ファイル
archive/                           旧方式の記録
```

取得した公報データ（`data/`）と認証情報は、リポジトリに含めていません。

## 出典

特許：Patentfield API　／　論文・引用：Scite　／　グラフ描画：Apache ECharts（Apache License 2.0）
