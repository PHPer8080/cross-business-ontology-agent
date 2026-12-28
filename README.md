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

### 4. Knowledge Catalog の用語集

認証済みの `bq` と `gcloud` を使います。[用語集の定義](knowledge_catalog/definitions/) は配置先ごとに 1 ファイルです。JSON の `displayName` と `description` に表示名と説明を指定します。ファイル名は対応する DDL と同じ名前で拡張子を `.json` にし、用語集 ID はデータセット名の `_` を `-` に置換します。

| TARGET | 配置先の環境変数 | 用語集 ID |
|---|---|---|
| moving | `MOVING_PROJECT_ID` | `kurashi-works-moving` |
| ec | `EC_PROJECT_ID` | `kurashi-works-ec` |
| hub | `GOOGLE_CLOUD_PROJECT` | `member-platform` |

事業別の定義にはカテゴリの配列 `categories` と用語の配列 `terms` を指定できます。カテゴリの表示名は `引越し-契約`、`家電EC-注文` のようにプロダクト名と分類名を半角ハイフンで区切ります。カテゴリ ID も `moving-contract`、`ec-order` のように事業名と分類名を半角ハイフンで区切ります。

用語の `id` は英小文字をハイフンで区切り、`category` で所属カテゴリの ID を指定します。正式用語の `description` に意味と集計規則を記載し、`links` にテーブル名または `テーブル名.列名` を列挙します。同義語は `synonymOf` に正式用語の ID を指定し、`links` は空配列にします。

まず対象の環境変数を設定し、参照専用の検査を実行します。下記は引越しの例です。

```bash
make check-knowledge-catalog TARGET=moving
```

設定済みのプロジェクト ID の重複を検査し、対象のプロジェクト、データセット、リージョン（`us-central1`）、全テーブル名と種別を確認します。既存の同一 ID の用語集について表示名・説明が異なる場合や、一覧の取得に失敗した場合は停止します。

用語の定義がある場合は、BigQuery の列と Knowledge Catalog のテーブル登録、既存のカテゴリ・用語・リンクも照合します。Dataplex REST API には `gcloud` のアクセストークンをメモリ内で使用します。プロジェクト番号の取得と対象リソースの参照権限が必要です。

指定先と追加予定件数を確認し、不足分を作成するときだけ次を実行します。

```bash
make deploy-knowledge-catalog TARGET=moving
```

配備時にも同じ検査を行い、用語集、カテゴリ、用語、Entry Link の順に不足分を作成します。表・列から正式用語へは `definition`、同義語と正式用語の間には `synonym` を使います。既存定義との不一致や取得失敗時には停止し、上書き・削除はしません。リンク種別がプロジェクト番号で返る場合は、システム種別の API でリソース名または UID の一致を確認します。途中まで作成された場合は、反映を待って検査を再実行してください。Context Set は対象外です。

### 5. 事業別の BigQuery Graph

[引越し](bigquery/definitions/moving/graph/) と [家電 EC](bigquery/definitions/ec/graph/) の Graph は、各データセットの `graph/` で管理します。OWL（`.ttl`）に概念と関係、`.binding.yaml` に物理表との対応、`.measures.sql` にノード別の集計式を記述します。

Python 3.12、PyYAML、`bigquery-agent-analytics[owl]==0.7.0` の `gm` を使います。リポジトリのルートで次を実行すると、OWL の変換、ontology と binding の検証、DDL のコンパイルを行い、保存済みの `.ontology.yaml` と `.ddl.sql` に差分があれば停止します。

```bash
uv run --no-project --python 3.12 --with 'bigquery-agent-analytics[owl]==0.7.0' --with pyyaml python -m bigquery.compile_graph --target moving --check
uv run --no-project --python 3.12 --with 'bigquery-agent-analytics[owl]==0.7.0' --with pyyaml python -m bigquery.compile_graph --target ec --check
```

生成物を更新するときは `--check` を外します。インストール済みの CLI を指定する場合は環境変数 `GM` に実行ファイルのパスを設定できます。変換処理は辺の属性と複合キーを補い、世帯所属とアカウント統合を業務 ID に接続してから集計式を組み込みます。業務 ID の一意性は今回の属性履歴が 1 版であることに依存します。

引越しでは `GRAPH_EXPAND` の対象となる辺の数を抑えるため、見積日・作業日だけを日付表への辺にしています。成約日・当初の作業予定日・キャンセル日は契約ノードの属性です。曜日などが必要な場合は対象の日付で `dim_date.calendar_date` に結合し、キャンセル日が NULL の契約も残す場合は LEFT JOIN を使います。

生成した SQL の `${PROJECT_ID}` は実行時に対象のプロジェクト ID に置換します。実行前に参照先と業務 ID の一意性を確認してください。上記のコマンドと `make deploy-bigquery` は Graph を作成しません。

### 6. 事業別 Context Set

Knowledge Catalog 向けの業務規則を OKF v0.3 で管理します。各事業の `bundle/` に入口、索引、集計規則とそれらの関係を置きます。

| TARGET | Context Set ID | 本文 |
|---|---|---|
| moving | `kurashi-works-moving-spoke` | [引越しの集計規則](knowledge_catalog/definitions/moving/context_set/bundle/documents/business-rules.md) |
| ec | `kurashi-works-ec-spoke` | [家電ECの集計規則](knowledge_catalog/definitions/ec/context_set/bundle/documents/business-rules.md) |

カテゴリは事業別用語集で管理します。Context Set は事業ごとに全文を取得するため、各ページの `tags` は省略します。`status` は公開版の状態です。`generated.at` は本文を実質的に変更した日時です。`verified` には出典と記載内容を照合した機械検証を記録します。本文の変更後は再検証してください。この PoC では再レビュー日を設けず、`stale_after` を省略します。

`sources` は DDL と用語集のリポジトリ内での所在を示します。`author` の `git-author:<コミットハッシュ>` はその版の Git 著者への参照です。`last_modified` はその出典を最後に変更したコミットの日時です。再取得時は本文と内部リンクに加え、これらの項目を YAML の値として照合します。

`python -m pytest knowledge_catalog/test_context_set.py` でページ構成、親子関係、内部リンク、出典と列参照を検査します。クラウドへの接続は不要です。

同期には公式の `@google-cloud/kcmd` を使います。対象事業のプロジェクトと `us-central1` を照合し、事業ごとにリポジトリ外の空の作業場所を用意します。既存の Context Set がある場合は先に取得して差分を確認します。対象の `bundle/` を使って公開内容をプレビューし、公開後は別の作業場所に再取得して各ページの本文とリンクを照合します。実際のプロジェクト ID を含む設定ファイル、同期状態、実行ログはリポジトリに置きません。

### 7. 事業横断アプリのローカル起動

[cross_business_ontology_agent](src/cross_business_ontology_agent/) を引越し・家電 EC の分析に使います。モデルを利用できる環境で `make web` を実行し、`http://127.0.0.1:8000/dev-ui/` を開きます。開発用 UI は外部公開しないでください。

各 Phase で同一の実行主体に固定した ADC を使います。Root は分析依頼を DataAnalyst に引き継ぎます。DataAnalyst は配備定義と Registry の接続先が一致する場合に限り、Data Agent の `ask_data_agent` を使います。分析 Skill の本文と参照資料の配置先はハブの Agent Registry です。アプリには同梱しません。現在は Agent Registry からの Skill 取得と MCP による業務規則の取得が未接続のため、データ取得を停止しています。旧 EC の定義やローカル Skill に切り替わることはありません。`make eval` のケースは従来の EC 用です。

次のテストではモデル応答と ADC を模擬します。

```bash
env -u AGENT_ANALYTICS_DATASET -u MODEL_ARMOR_TEMPLATE .venv/bin/python -m pytest -q tests/test_cross_business_ontology_agent.py tests/test_skill_boundary.py
```

### 8. ハブへの分析 Skill の初回登録と照合

[登録・照合コマンド](agent_registry/deploy.py) はリポジトリ外にある検査済みの `kurashi-works-analysis.zip` を対象にします。Google Cloud CLI と ADC を用意し、ハブの `GOOGLE_CLOUD_PROJECT` と `SKILL_LOCATION` を指定します。未指定の場合は対話で入力します。[単独 Skill の配置先](https://docs.cloud.google.com/agent-registry/regional-endpoints) は `global`、`us`、`eu` です。

```bash
make deploy-analysis-skill PYTHON=.venv/bin/python SKILL_ZIP=/path/to/kurashi-works-analysis.zip
make check-analysis-skill PYTHON=.venv/bin/python
```

ハブのデータセットとテーブルを確認し、指定した場所に登録がない場合に限り新規作成します。既存の登録は上書きしません。既定版の有効化とスキャンの成功を確認してから、本文と参照資料をダウンロードし、ファイル別 SHA-256 と ADK の `GCPSkillRegistry` 取得結果を照合します。登録済みの照合だけなら ZIP は不要です。アプリでの分析ターンへの組み込みは別途行います。
