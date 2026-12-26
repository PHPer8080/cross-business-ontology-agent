# Cross-Business Ontology Agent

[![License: MIT + NO CLAUDE](https://img.shields.io/badge/License-MIT%20%2B%20NO%20CLAUDE-blue.svg)](LICENSE)

事業をまたぐデータ分析で、オントロジーはエージェントの回答精度をどこまで高めるか。事業別の知識だけで分析する段階から、全社用語集と共通会員基盤、全社オントロジーを順に加え、同じ 38 件の課題で精度を比較します。

検証には、Python と Faker で生成する引越しと家電 EC の合成データを使います。

## セットアップ

ここでは事業横断 PoC の開発環境と Google Cloud の接続先を設定します。合成データの生成から横断分析の起動までを実行するコマンドはまだありません。

### 1. 開発環境

Python 3.12、uv、Google Cloud CLI（`bq` を含む）を用意し、リポジトリのルートで実行します。

```bash
uv sync --locked --python 3.12
```

認証前にローカルで、引越しの 10 表（見積・契約・作業割当など）、家電 EC の 9 表（注文・出荷・返品など）、共通会員の紐付け・訂正・退会履歴を生成できます。[生成コマンド](bigquery/generate.py)は生成条件と件数だけを表示します。各処理の実装は [bigquery/generation/](bigquery/generation/) にあります。ファイル保存や BigQuery への書き込みは行いません。

```bash
uv run --locked python -m bigquery.generate
```

生成した全件の整合性を検査し、表ごとの件数とハッシュ値を確認できます。

```bash
uv run --locked python -m bigquery.generation.quality
```

集計ロジックの検証には別の固定データを使い、世帯の転出入、アカウント統合、成約時刻、返品・分納などを検算します。こちらもローカルだけで実行できます。

```bash
uv run --locked python -m bigquery.generate --regression
```

同じ固定例を BigQuery で検算する SQL は `uv run --locked python -m bigquery.generation.fixture_sql` で表示できます。このコマンドは SQL を実行しません。

### 2. 認証とプロジェクトの指定

ハブ、引越し、家電 EC にそれぞれ異なるプロジェクトを指定します。以下の値を実際の ID に置き換えてください。

```bash
gcloud auth login --update-adc
export GOOGLE_CLOUD_PROJECT="ハブのプロジェクトID"
export MOVING_PROJECT_ID="引越しのプロジェクトID"
export EC_PROJECT_ID="家電ECのプロジェクトID"
```

各プロジェクトの BigQuery データセットを一覧表示して接続先を確認します。

```bash
bq --project_id="$MOVING_PROJECT_ID" ls
bq --project_id="$EC_PROJECT_ID" ls
bq --project_id="$GOOGLE_CLOUD_PROJECT" ls
```

### 3. BigQuery マートの作成

[引越し](bigquery/definitions/moving/kurashi_works_moving.sql) は `kurashi_works_moving` に 10 表、[家電 EC](bigquery/definitions/ec/kurashi_works_ec.sql) は `kurashi_works_ec` に 9 表を作成します。[ハブ](bigquery/definitions/hub/member_platform.sql) は `member_platform` に共通会員と紐付け履歴の 2 表を作成します。いずれも `us-central1` に空のテーブルを作成し、配置先の指定が重複すると停止します。

設計ではテーブルとパーティションを無期限で保持します。[BigQuery サンドボックス](https://cloud.google.com/bigquery/docs/sandbox) では 60 日で失効するため、過去の月を含むデータの投入前に必ず両事業の有効期限を確認してください。

Make と認証済みの `bq` を使います。接続先が正しく、対象データセットが存在しないことを確認してから、事業ごとに実行してください。

```bash
make deploy-bigquery TARGET=moving
make deploy-bigquery TARGET=ec
make deploy-bigquery TARGET=hub
```

作成後は `bq show --format=prettyjson` で各データセットとテーブルの設定を確認してください。DDL は新規作成専用です。途中で失敗した場合は、再実行前に作成済みのリソースを確認してください。
