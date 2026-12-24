# 生成AI向けの案内

このリポジトリは、特許（Patentfield API）と論文・引用（Scite MCP）から技術動向レポートを作るための、手順書・ツール・作成例をまとめたものです。

技術動向の調査やレポート作成を頼まれたら、**最初に [skill/patent-paper-landscape/SKILL.md](skill/patent-paper-landscape/SKILL.md) を読み、その手順どおりに進めてください。** テーマが変わっても手順とツールは同じで、書き換えるのは `themes/<slug>/config.json` と `themes/<slug>/scite/` だけです。

- ツールはリポジトリのルートで `python3 skill/patent-paper-landscape/scripts/pfs.py <コマンド> <slug>` として実行します。引数なしでコマンド一覧が出ます。
- 件数・比率・順位は必ずツールで数えます。自分で数えたり推測したりしません。
- 名寄せ（`names`）と精度確認（`sample`）を終える前に本文を書きません。`check` の不備が0件になるまで完成としません。
- APIのトークンは環境変数 `PF_TOKEN_FILE` でファイルのパスとして受け取ります。中身を表示せず、ファイルにもコミットにも書きません。
- 取得した生データ（`data/`）はコミットしません。Pushはユーザーの指示があったときだけ、`scan` が「混入 0件」になってから行います。
- 作成例は `themes/solid_state_battery/` です。`archive/` は旧方式の記録なので、手順の参考にしません。
