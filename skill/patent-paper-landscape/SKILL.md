---
name: patent-paper-landscape
description: 技術テーマについて、特許（Patentfield API）と論文・引用（Scite MCP）を取得し、名寄せ・ノイズ除去・分類辞書の精度確認を経て、図表入りの技術動向レポート（HTML・PDF）を作成する。「〇〇の技術動向を調査して」「〇〇のIPランドスケープを作って」「特許と論文の動向をレポートにして」「競合の出願動向を知りたい」「出願人の名寄せをして」といった依頼で使う。特定技術の全体像・出願先・主要出願人・課題と要素技術・研究動向を把握したい場面では、レポートと明言されていなくても使う。
---

# 特許・論文による技術動向レポートの作成

1テーマにつき設定ファイル `themes/<slug>/config.json` を1つ作り、`scripts/pfs.py` で取得・整備・集計・生成する。
LLMの仕事は、検索式・分類辞書・名寄せ規則を設計すること、標本を読んで判定すること、集計結果を読んで本文を書くこと。**件数はすべてスクリプトが数える。**

## 必ず守ること

1. **数えない。** 本文の件数・比率・順位は `analyze` の表示から写す。概算や記憶で書かない。
2. **整備を省かない。** 名寄せ（手順5）と精度確認（手順6）を終えるまで本文を書かない。未確認の数値は、もっともらしく見えても誤った結論になる。
3. **APIの回数を守る。** Patentfield は4回/分・100回/時・800回/日（契約により異なる）。Scite MCP は月間の上限がある。取得前に `probe` で見込みを出し、50リクエストを超えるならユーザーに伝えてから進める。取得済みの結果は保存されるので、取り直さない。
4. **認証情報を出さない。** トークンはファイルに置き、`PF_TOKEN_FILE` でパスだけを渡す。中身を表示しない。設定・本文・コミットに書かない。
5. **確かめていないことを書かない。** 個別公報を読んでいない内容、データにない属性、因果関係の推測は書かない。「先行している」と書けるのは、時期の前後を数値で示せるときだけ。
6. **公開はユーザーの指示があってから。** その前に必ず `scan` を通す。

## 準備

- 作業フォルダ（`themes/`・`data/`・`docs/` を置く場所）で実行する。以下の `PFS` は `python3 <このSkillのフォルダ>/scripts/pfs.py`。Python 3.9以上、追加ライブラリは不要。
- Patentfield：`export PF_TOKEN_FILE=<トークンだけを書いたファイル>`。未設定ならユーザーに置き場所を聞く。**トークンの値をチャットに書かせない。**
- Scite：コネクタの `bibliometrics` と `manage_subscription` が使えること。認証エラーならユーザーに再接続を頼む。
- 依頼に必要なのはテーマ名だけ。期間は、特許が直近10年（公開までの約18か月を見込んで2年前まで）、論文が前年までを既定とする。

## 手順

### 1. 設定を作る
```bash
PFS init <slug> "テーマ名"
```
テーマの定義と、含める範囲・含めない範囲を先に決める（例：全固体電池に半固体電池を含めるか）。迷う場合は一般的な定義を採り、その内容を `text.definition` に書く。

### 2. 検索式を決めて特許を取得する
`queries` に日本語・中国語・韓国語・英語の検索式を1本ずつ書く。書き方は [references/patentfield_api.md](references/patentfield_api.md)。
```bash
PFS probe <slug>     # 件数、出願先、年別件数、名称の例。1言語1リクエスト
PFS fetch <slug>     # 取得。検索式を変えると、その言語だけ取り直す
PFS labels <slug>    # Fターム・IPCの名称。1リクエスト
```
`probe` で見る点：無関係な名称が混じらないか。想定外の国（別の言語の単語に当たった印）がないか。その言語で主流の呼び方が抜けていないか。直してから `fetch` する。

### 3. 論文を Scite MCP で集計する
`scite`（母集団の条件）を先に書く。`scite_items`（技術項目ごとの抄録条件）は手順4で辞書の項目名が決まってから書く。
```bash
PFS scite <slug>     # 必要な呼び出しの一覧と、転記の検査
```
表示された引数で `bibliometrics` を呼び、`themes/<slug>/scite/*.json` に転記する。形式と注意点は [references/scite_mcp.md](references/scite_mcp.md)。

### 4. 分類辞書と調査範囲を作る
`dict` に「課題」「用途」「要素技術」を各4〜16項目、正規表現で書く。ノイズは `require`、対象外の隣接技術は `exclude`、範囲を狭めた比較は `subset` で扱う。
```bash
PFS terms <slug>       # 言語別の頻出語
PFS inspect <slug> 2   # 出願先別のヒット率とヒット例
```
書き方と誤検出の典型例は [references/cleansing.md](references/cleansing.md)。

### 5. 名寄せする
```bash
PFS names <slug>
```
「統合しすぎ」と「統合漏れ」の両方を見て、`norm`・`ja`・`norm_basis` に書く。上位50者は全表記を目で確認する。基準は [references/cleansing.md](references/cleansing.md)。他テーマでも使える規則は `references/applicants.json` に足す。

### 6. 精度を測る
```bash
PFS sample <slug> population 60   # 母集団が対象技術か
PFS sample <slug> excluded 15     # 除外しすぎていないか
PFS sample <slug> <項目名> 30     # 項目ごと。all で全項目
```
【】で囲まれた語が、その項目の意味で使われているかを1件ずつ読んで判定する。適合率が85%未満なら辞書を直し、**同じ項目を測り直す**。結果を `precision.items` に `[適切な件数, 確認した件数]` で書く。

### 7. 集計して本文を書く
```bash
PFS analyze <slug>
```
`text` を埋める。各キーの内容と書き方は [references/report_writing.md](references/report_writing.md)、設定項目の一覧は [references/config_schema.md](references/config_schema.md)。

### 8. 生成して検証する
```bash
PFS check <slug>     # 不備が0件になるまで直す。注意は1件ずつ確認する
PFS build <slug>
PFS pdf <slug>
PFS index
```
`check` は数値の照合を助けるが、順位・「何者」・倍率・「最も」などの表現は判定できない。**本文を1文ずつ `analyze` の表示と突き合わせる。** 最後にHTMLとPDFを開き、図の欠け、文字の重なり、空欄がないことを目で見る。

### 9. 公開と報告
公開の指示があれば、`PFS scan` が「混入 0件」になることを確認してからPushする。
報告に含めるもの：レポートの場所、母集団の件数と除外件数、主な発見を3点、精度の結果、**人の確認が要る名寄せ**（推定で統合したもの）、使ったAPIの回数。

## 辞書や名寄せを後から直したとき
`analyze` → 本文の数値を全部見直す → `check` → `build` → `pdf` → `index` の順にやり直す。辞書を変えた項目は `sample` も取り直す。スライドなどの派生物に古い数値が残らないかも確認する。

## 完成例
リポジトリの `themes/solid_state_battery/`（全固体電池）。検索式、辞書、名寄せ、精度、本文、Sciteの転記がすべて入っている。
