# Cross-Business Ontology Agent

[![License: MIT + NO CLAUDE](https://img.shields.io/badge/License-MIT%20%2B%20NO%20CLAUDE-blue.svg)](LICENSE)

事業別の知識だけで回答する場合と、共通会員基盤や全社のオントロジーを加えた場合で、事業横断の分析精度がどう変わるかを検証するプロジェクトです。引越しと家電 EC の合成データを使います。

**現在の対象は Phase 0 です。** テストデータの生成、事業別リソースとハブの配備、ADK のローカル起動に対応しています。アプリは Registry の固定版 Skill と Knowledge Catalog MCP の取得処理が未接続のため、Data Agent への問い合わせを停止しています。全 Phase 共通の 38 問は評価計画で、`make eval` は従来の EC 用です。

| 配置先 | Phase 0 の管理対象 |
|---|---|
| 引越し・家電 EC | 各事業の [テーブル](bigquery/table/)、[Graph](bigquery/graph/)、[用語集と Entry Link](knowledge_catalog/glossary/)、[Context Set](knowledge_catalog/knowledge/) |
| ハブ | [分析 Skill 4 件](agent_registry/definitions/)、[Data Agent 3 件](data_agents/definitions/)、任意の Model Armor と行動ログ |
| ローカル | [テストデータ](bigquery/test_data/)、[ADK アプリ](src/cross_business_ontology_agent/)、[評価](eval/) |

## セットアップ

### 1. 開発環境

Python 3.12、uv、GNU Make を用意し、リポジトリのルートで実行します。[Makefile](Makefile) の Python と ADK は既定で `uv run --locked` を使います。既存の仮想環境を直接使う場合は `PYTHON=.venv/bin/python`、`ADK=.venv/bin/adk` を指定できます。

```bash
uv sync --locked --python 3.12
make help
```

#### テストデータの生成と検査

[生成処理](bigquery/test_data/generate.py) は引越し 10 表、家電 EC 9 表、共通会員 2 表と検算用の人物対応をメモリ上で作ります。認証は不要です。生成データの保存や BigQuery への投入は行いません。

| コマンド | 実行内容 |
|---|---|
| `make generate-test-data` | 生成条件と件数を表示 |
| `make check-test-data` | [全件検査](bigquery/test_data/quality.py) を行い、表ごとの件数とハッシュを表示 |
| `make check-regression` | 本評価と分離した固定例 14 件を Python で検算 |
| `make fixture-sql` | 固定例の検算用 SQL を標準出力に表示。クエリは未実行 |

### 2. 認証とプロジェクトの指定

配備には Google Cloud CLI と `bq` を使います。用語集と Skill の操作は gcloud のログイン、Data Agent と Model Armor の配備はアプリケーションのデフォルト認証情報（ADC）を使います。次の [ログイン例](https://docs.cloud.google.com/sdk/gcloud/reference/auth/login) はローカルの ADC も更新します。配備用と分析用の実行主体は分けてください。

```bash
gcloud auth login --update-adc
export GOOGLE_CLOUD_PROJECT="ハブのプロジェクトID"
export MOVING_PROJECT_ID="引越しのプロジェクトID"
export EC_PROJECT_ID="家電ECのプロジェクトID"

bq --project_id="$GOOGLE_CLOUD_PROJECT" ls
bq --project_id="$MOVING_PROJECT_ID" ls
bq --project_id="$EC_PROJECT_ID" ls
```

3 つのプロジェクトは別々にします。事業別のコマンドは `TARGET=moving` または `TARGET=ec` を指定します。BigQuery と Knowledge Catalog は `us-central1`、Data Agent はハブの `global` です。ハブの共通会員基盤は採点側で管理し、Phase 0 の配備対象とエージェントの参照先から除外します。

### 3. BigQuery マートの作成

[引越し](bigquery/table/definitions/moving/kurashi_works_moving.sql) は `kurashi_works_moving` に 10 表、[家電 EC](bigquery/table/definitions/ec/kurashi_works_ec.sql) は `kurashi_works_ec` に 9 表を作成します。[配備処理](bigquery/table/deploy.py) は対象プロジェクトの ID が他の設定済みの配置先と重複すると停止します。

**新規作成時だけ**、対象データセットが存在しないことを確認して実行します。空のテーブルを作成します。Graph の作成とデータ投入は含みません。

```bash
make deploy-bigquery TARGET=moving
make deploy-bigquery TARGET=ec
```

既存データセットでは次のコマンドで DDL を検証します。[複数文の dry run](https://docs.cloud.google.com/bigquery/docs/multi-statement-queries) は最初の DDL で止まるため、作成対象の名前に検証時だけ `_dry_run` を付け、1 文ずつ送ります。既存の定義との差分は検出しません。

```bash
make check-bigquery TARGET=moving
make check-bigquery TARGET=ec
```

作成後や途中で失敗した場合は `bq show --format=prettyjson` で作成済みのデータセットと表を確認してください。設計では表とパーティションを無期限で保持します。[BigQuery サンドボックス](https://cloud.google.com/bigquery/docs/sandbox) では 60 日で失効するため、データ投入前に有効期限を確認してください。

### 4. Knowledge Catalog の用語集

Phase 0 の用語集は家電 EC と引越しの 2 事業が対象です。[配備処理](knowledge_catalog/glossary/deploy.py) は認証済みの `gcloud` を使います。[用語集の定義](knowledge_catalog/glossary/definitions/) は配置先ごとに 1 ファイルです。JSON の `displayName` と `description` に表示名と説明を指定します。ファイル名は `<データセット名>.json` とし、データセット名の末尾は `_ec` または `_moving` にします。用語集 ID はデータセット名の `_` を `-` に置換します。

| TARGET | 配置先の環境変数 | 用語集 ID | カテゴリ | 用語 | 表・列へのリンク | 同義語リンク |
|---|---|---|---:|---:|---:|---:|
| moving | `MOVING_PROJECT_ID` | `kurashi-works-moving` | 6 | 54 | 207 | 7 |
| ec | `EC_PROJECT_ID` | `kurashi-works-ec` | 9 | 60 | 198 | 10 |

用語集の `description` には対象業務と主要指標の集計基準を記載します。用語集ごとに `categories`、`terms`、`entryLinks` を定義します。

各カテゴリには `id`、`displayName`、`description` を指定します。説明には分類する用語の範囲と、集計時に区別する点を記載します。表示名は `引越し-契約`、`家電EC-注文` のようにプロダクト名と分類名を半角ハイフンで区切ります。カテゴリ ID も `moving-contract`、`ec-order` のように事業名と分類名を半角ハイフンで区切ります。

各用語には `id`、`displayName`、`description`、`category` を指定します。用語 ID は英小文字をハイフンで区切り、`category` には所属カテゴリの ID を指定します。リンク先は JSON 末尾の `entryLinks` にまとめます。各用語 ID は次のどちらか一方のキーとして一度だけ使います。

| 項目 | キー | 値 |
|---|---|---|
| `entryLinks.definition` | 正式用語 ID | テーブル名または `テーブル名.列名` の配列 |
| `entryLinks.synonym` | 同義語 ID | 同じカテゴリに属する正式用語の ID |

たとえば[家電ECの定義](knowledge_catalog/glossary/definitions/ec/kurashi_works_ec.json)では、`dim-date` に `dim_date` や `fact_order.order_date` を関連付け、同義語 `business-date` の参照先を `dim-date` としています。

まず対象の環境変数を設定し、参照専用の検査を実行します。

```bash
make check-knowledge-catalog TARGET=moving
make check-knowledge-catalog TARGET=ec
```

設定済みのプロジェクト ID の重複を検査し、対象プロジェクトの `us-central1` で、リンク先の BigQuery テーブルと列を Knowledge Catalog の登録情報に照らして確認します。DDL の解析や `bq` による全表・全列の比較は行いません。既存の用語集・カテゴリ・用語について表示名や説明が定義と異なる場合や、一覧の取得に失敗した場合は停止します。

用語集・カテゴリ・用語には [gcloud dataplex glossaries](https://docs.cloud.google.com/sdk/gcloud/reference/dataplex/glossaries) を使用します。[テーブルの登録情報とスキーマの取得](https://docs.cloud.google.com/knowledge-catalog/docs/reference/rest/v1/projects.locations.entryGroups.entries/get)と [Entry Link の照合・作成](https://docs.cloud.google.com/knowledge-catalog/docs/manage-entry-links)には `gcloud` と同じアカウントで Dataplex REST API を使用します。

指定先と追加予定件数を確認し、不足分を作成するときだけ次を実行します。

```bash
make deploy-knowledge-catalog TARGET=moving
make deploy-knowledge-catalog TARGET=ec
```

配備時にも同じ検査を行い、用語集、カテゴリ、用語、Entry Link の順に不足分を作成します。表・列から正式用語へは `definition`、同義語と正式用語の間には `synonym` を使います。既存定義との不一致や取得失敗時には停止し、上書き・削除はしません。リンク種別がプロジェクト番号で返る場合は、システム種別の API でリソース名または UID の一致を確認します。途中まで作成された場合は、反映を待って検査を再実行してください。Context Set は対象外です。

既存の説明を変更するときは、配置先、ID、表示名、変更前の説明を確認し、[用語集の更新](https://docs.cloud.google.com/sdk/gcloud/reference/dataplex/glossaries/update)または[カテゴリの更新](https://docs.cloud.google.com/sdk/gcloud/reference/dataplex/glossaries/categories/update)で `--description` だけを指定します。更新後は `make check-knowledge-catalog` に対象の `TARGET` を指定して照合します。

### 5. 事業別の BigQuery Graph

[引越し](bigquery/graph/definitions/moving/) と [家電 EC](bigquery/graph/definitions/ec/) の Graph は `bigquery/graph/definitions/<TARGET>/` で管理します。OWL（`.ttl`）に概念と関係、`.binding.yaml` に物理表との対応、`.measures.sql` にノード別の集計式を記述します。

[コンパイラ](bigquery/graph/compile_graph.py) は Python 3.12、PyYAML、`bigquery-agent-analytics[owl]==0.7.0` の `gm` を使います。Make が uv で専用環境を用意します。原稿を変更したときだけ次を実行し、生成された `.ontology.yaml` と `.ddl.sql` の差分を確認します。ローカルのファイルを更新し、BigQuery への書き込みは行いません。

```bash
make compile-bigquery-graph TARGET=moving
make compile-bigquery-graph TARGET=ec
```

インストール済みの CLI を指定する場合は環境変数 `GM` に実行ファイルのパスを設定できます。変換処理は辺の属性と複合キーを補い、世帯所属とアカウント統合を業務 ID に接続してから集計式を組み込みます。業務 ID の一意性は今回の属性履歴が 1 版であることに依存します。

引越しでは `GRAPH_EXPAND` の対象となる辺の数を抑えるため、見積日・作業日だけを日付表への辺にしています。成約日・当初の作業予定日・キャンセル日は契約ノードの属性です。曜日などが必要な場合は対象の日付で `dim_date.calendar_date` に結合し、キャンセル日が NULL の契約も残す場合は LEFT JOIN を使います。

テーブル作成後、`make check-bigquery-graph` で両生成物を再生成結果と照合します。一致した場合だけ [配備処理](bigquery/graph/deploy.py) が `.ddl.sql` を BigQuery で dry run します。`${PROJECT_ID}` は対象のプロジェクト ID に置換します。

```bash
make check-bigquery-graph TARGET=moving
make check-bigquery-graph TARGET=ec
```

参照先と業務 ID の一意性を確認し、Graph が未作成の場合のみ `make deploy-bigquery-graph TARGET=moving` または `make deploy-bigquery-graph TARGET=ec` を実行してください。同じ検証を通してから Graph を新規作成します。`make deploy-bigquery` は Graph を作成しません。

### 6. 事業別 Context Set

Knowledge Catalog 向けの業務規則を OKF v0.3 で管理します。各事業の `bundle/` に入口、索引、集計規則とそれらの関係を置きます。

| TARGET | Context Set ID | 本文 |
|---|---|---|
| moving | `kurashi-works-moving-spoke` | [引越しの集計規則](knowledge_catalog/knowledge/definitions/moving/bundle/documents/business-rules.md) |
| ec | `kurashi-works-ec-spoke` | [家電ECの集計規則](knowledge_catalog/knowledge/definitions/ec/bundle/documents/business-rules.md) |

カテゴリは事業別用語集で管理します。Context Set は事業ごとに全文を取得するため、各ページの `tags` は省略します。`status` は公開版の状態です。`generated.at` は本文を実質的に変更した日時です。`verified` には出典と記載内容を照合した機械検証を記録します。本文の変更後は再検証してください。この PoC では再レビュー日を設けず、`stale_after` を省略します。

`sources` は DDL と用語集のリポジトリ内での所在を示します。`author` の `git-author:<コミットハッシュ>` はその版の Git 著者への参照です。`last_modified` はその出典を最後に変更したコミットの日時です。再取得時は本文と内部リンクに加え、これらの項目を YAML の値として照合します。

[Context Set の配備処理](knowledge_catalog/knowledge/deploy.py) は `@google-cloud/kcmd`（確認版 0.2.6）と PyYAML を使います。Node.js と npm を用意し、`kcmd` を PATH に追加してください。用語集と同じ事業別の環境変数で対象プロジェクトを選び、`us-central1` の公開内容を一時ディレクトリに取得します。同期状態やプロジェクト ID を含む設定はリポジトリに保存しません。

`check-context-set` は `kcmd init --pull` で既存の Entry Group を取得し、原稿にない公開ページやリンクがあれば停止します。続いて `kcmd push --dry-run` で差分を確認します。DDL や用語集のパスを移動した場合も、各事業の 3 ページの `sources` を更新して差分を確認してください。

```bash
npm install --global @google-cloud/kcmd@0.2.6
make check-context-set TARGET=moving
make check-context-set TARGET=ec
```

公開する場合だけ `make deploy-context-set TARGET=moving` または `make deploy-context-set TARGET=ec` を実行します。検査後に公開し、再取得した本文、メタデータ、親子関係と内部リンクを照合します。

### 7. 事業横断アプリのローカル起動

Model Armor や行動ログを使う場合は先にこの節の設定を済ませてください。起動時は分析用の ADC とハブの `GOOGLE_CLOUD_PROJECT` を指定し、[ADK アプリ](src/cross_business_ontology_agent/agent.py) を起動します。Root と DataAnalyst は `gemini-3.5-flash` を使います。Make はモデルの `GOOGLE_CLOUD_LOCATION` を `global` に設定します。

```bash
export GOOGLE_GENAI_USE_ENTERPRISE=true
make web
```

[ADK Dev UI](http://127.0.0.1:8000/dev-ui/) で `cross_business_ontology_agent` を開きます。[adk web](https://adk.dev/api-reference/cli/) はローカル開発専用です。

- [Root](src/cross_business_ontology_agent/agents/root.py) は定義の業務概要を使って対象範囲を判定し、分析を DataAnalyst に引き継ぎます。
- [DataAnalyst](src/cross_business_ontology_agent/agents/data_analyst.py) は現在、接続情報なしで初期化されます。データ取得ツールは登録されず、分析依頼には接続未確認の旨を返します。クラウドの配備や環境変数の設定だけでは分析を開始できません。
- 接続情報を渡す場合は、取得した Skill の名前と版 ID の組が `SKILL_REVISIONS` と一致し、本文が空でなくスクリプトを含まないことを確認します。取得元と内容の照合は接続情報を渡す側の責務です。
- [許可リスト](src/cross_business_ontology_agent/guards/data_agent_allowlist.py) と配備先・Registry の Data Agent 名を照合し、単独事業は専用、両事業は横断用を選びます。データ取得には `ask_data_agent` だけを使い、許可外の指定とセッション内の別認証情報を拒否します。

#### Model Armor と行動ログ（任意）

[Model Armor の配備処理](model_armor/deploy.py) は ADC を使い、`MODEL_ARMOR_LOCATION`（既定 `us-central1`）の [テンプレート](https://docs.cloud.google.com/model-armor/manage-templates) を作成・更新します。`MODEL_ARMOR_DEFINITIONS` は空白区切りで、省略時は全定義が対象です。[ec_analytics.json](model_armor/definitions/ec_analytics.json) のテンプレート ID は `ec-analytics` です。既存テンプレートでは `filterConfig` と `templateMetadata` を更新するため、配備先を確認してください。

```bash
make deploy-model-armor MODEL_ARMOR_DEFINITIONS=ec_analytics
export MODEL_ARMOR_TEMPLATE=ec-analytics
```

[プラグイン](src/cross_business_ontology_agent/plugins/model_armor.py) は `MODEL_ARMOR_TEMPLATE` 設定時だけモデルへの入力と応答を検査します。検査の通信に失敗した場合は既定で処理を止めます。`MODEL_ARMOR_FAIL_CLOSED=false` で通信失敗時も処理を継続します。

[行動ログ](src/cross_business_ontology_agent/plugins/bigquery_analytics.py) は `AGENT_ANALYTICS_DATASET` を設定した場合だけ有効です。ログの内容と閲覧権限を確認し、記録する場合に限り、配備用の権限で保存先を用意してからアプリを起動します。

```bash
export AGENT_ANALYTICS_DATASET=cross_business_ontology_agent_logs
export AGENT_ANALYTICS_LOCATION=us-central1
make deploy-analytics-dataset
```

- 作成先は `PROJECT_ID`、`GOOGLE_CLOUD_PROJECT`、gcloud の設定の順で決まります。`ANALYTICS_DATASET` と `ANALYTICS_LOCATION` は作成時だけの上書きです。省略時は上記の環境変数を使い、未設定なら例と同じ値を使います。[bq mk --force](https://docs.cloud.google.com/bigquery/docs/reference/bq-cli-reference) は同名の既存データセットを維持します。
- アプリは `GOOGLE_CLOUD_PROJECT` または ADC のプロジェクトを使います。作成先と揃えてください。表名は `AGENT_ANALYTICS_TABLE`（既定 `agent_events`）、厳密に 1 回の配信は `AGENT_ANALYTICS_EXACTLY_ONCE`（既定は無効）で設定します。

### 8. ハブへの分析 Skill の登録・照合・更新

[原稿](agent_registry/definitions/) は [kurashi-works-analysis](agent_registry/definitions/kurashi-works-analysis/SKILL.md)、[analysis-workflow](agent_registry/definitions/analysis-workflow/SKILL.md)、[metric-interpretation](agent_registry/definitions/metric-interpretation/SKILL.md)、[response-format](agent_registry/definitions/response-format/SKILL.md) の 4 件です。アプリには原稿を同梱しません。

[配備処理](agent_registry/deploy.py) は [公式の形式](https://docs.cloud.google.com/agent-registry/register-skills) に従い、`SKILL.md` と任意の `references/*.md` を一時 ZIP にまとめます。ディレクトリ名と `name` は同一、ZIP は 1,000,000 バイト以下です。認証済みの gcloud と `GOOGLE_CLOUD_PROJECT` を使い、`SKILL_LOCATION` の既定は `global` です。

`SKILL_DEFINITIONS` は必須で、対象名を空白で区切ります。`SKILL_REVISIONS` は `Skill名=版ID` の空白区切りで、Makefile に既定の 4 件があります。別環境ではその環境の固定版を指定してください。

```bash
# 登録済みの Skill と原稿を照合
make deploy-analysis-skill SKILL_DEFINITIONS="kurashi-works-analysis analysis-workflow metric-interpretation response-format"

# 原稿を変更し、新版を追加する場合
make update-analysis-skill SKILL_DEFINITIONS=analysis-workflow
```

- **初回登録**　固定版のない名前で `deploy-analysis-skill` を実行すると、[skills create](https://docs.cloud.google.com/sdk/gcloud/reference/agent-registry/skills/create) でブロッキングスキャンを有効にして新規作成します。新しい環境で未登録を確認した場合に限り、例として `make deploy-analysis-skill SKILL_REVISIONS= SKILL_DEFINITIONS=analysis-workflow` を使います。
- **照合**　固定版がある場合は `private-<Skill名>` の既定版・有効状態・スキャン設定を確認し、全版から ZIP の [sha256Hash](https://docs.cloud.google.com/agent-registry/reference/rest/v1/projects.locations.skills.revisions) が一致する版を探します。有効かつスキャン成功・指摘なしの版を再利用します。一致する版がなければ通常の配備は停止します。
- **更新**　固定版を指定した `update-analysis-skill` で、一致する版がないときだけ [revisions create](https://docs.cloud.google.com/sdk/gcloud/reference/agent-registry/skills/revisions/create) を実行します。既定版は切り替えません。

返された版 ID は既定版と異なる場合があります。新規作成後はスキャン結果を確認し、更新時は承認後に [既定版を切り替え](https://docs.cloud.google.com/agent-registry/manage-skills)、確認した既定版に `SKILL_REVISIONS` を揃えます。配備後は分析用 ADC で固定版を別途取得し、本文と参照資料を原稿および ADK の読み込み結果と照合してください。

### 9. Phase 0 の Data Agent の配備と接続先の確認

[定義ディレクトリ](data_agents/definitions/) に Data Agent ごとに JSON を置きます。[配備処理](data_agents/deploy.py) はファイル名から拡張子を除いた部分を ID に、アプリは `description` を業務概要に使います。`publishedContext` の `systemInstruction` に応答規則と表の粒度、`datasourceReferences` に許可する表と Graph、`options.datasource.bigQueryMaxBilledBytes` に課金対象バイト数の上限（10 GiB）を指定しています。

| 定義 | 対象 | 表 | Graph |
|---|---|---:|---:|
| [kurashi-works-ec](data_agents/definitions/kurashi-works-ec.json) | 家電 EC | 9 | 1 |
| [kurashi-works-moving](data_agents/definitions/kurashi-works-moving.json) | 引越し | 10 | 1 |
| [kurashi-works-analysis](data_agents/definitions/kurashi-works-analysis.json) | 事業横断 | 19 | 2 |

ハブの `GOOGLE_CLOUD_PROJECT` と対象事業のプロジェクト ID を指定します。横断用と全件配備には `MOVING_PROJECT_ID` と `EC_PROJECT_ID` の両方が必要です。配備前に実表・Graph と公開設定、未公開の編集を確認します。次の例は用途に応じていずれかを選びます。

```bash
# 家電 EC 専用の 1 件
make deploy-data-agent DATA_AGENT_DEFINITIONS=kurashi-works-ec

# 全 3 件
make deploy-data-agent
```

`deploy.py` は未配備なら作成し、既存なら毎回、表示名・説明・`data_analytics_agent` 全体を更新します。配備先には `GOOGLE_CLOUD_PROJECT`、未指定時は ADC のプロジェクトを使います。定義名は位置引数または Make の `DATA_AGENT_DEFINITIONS` に空白区切りで指定します。未指定時は `definitions/*.json` をファイル名順に処理します。

#### Registry の登録と更新

Data Agent の配備コマンドには Registry の登録・照合処理は含まれません。3 件それぞれで次の手順を行います。

1. Data Agent の公開設定と参照先の表・Graph を定義と照合し、Knowledge Catalog MCP の接続先を確認します。Registry の Service と Agent を確認し、権限不足や片方だけが存在する場合は登録を止めます。
2. 対象 Service・Agent がともに未登録の場合のみ、ハブの global に Data Agent ID と同名の [Service](https://docs.cloud.google.com/agent-registry/manual-registration) を作成します。`NO_SPEC` と `HTTP_JSON` を使い、個別 Data Agent の取得 URL を 1 件だけ指定します。既存登録は上書きしません。Google 管理の MCP は自動同期されるため手動登録しません。
3. 作成後や応答が途切れた場合は、Service の `registryResource` が指す Agent と、MCP の識別子・接続先を確認します。反映待ちの間は参照専用検査だけを再実行します。
4. 同じ URL で公開設定だけを変更した場合は配備定義と公開設定を再照合します。接続先変更時は対象 Service と変更前の値を取得し、合意済みの変更内容と照合した上で、配備者が [Service の PATCH](https://docs.cloud.google.com/agent-registry/reference/rest/v1/projects.locations.services/patch) で `updateMask=interfaces` を指定し、変更後の個別 URL と `HTTP_JSON` を含む 1 件に置き換えます。変更対象以外に差分があれば停止します。処理完了後に変更後の配備定義で手順 3 を再実行します。MCP の自動同期後も同じ検査を行い、不一致の間は利用しません。

ADK は個別 URL で Data Agent を確認し、親の `:chat` に同じリソース名を渡します。Registry の照合は実際の会話や業務データ取得を検査するものではありません。

#### Phase 0 の分析用 IAM

配備用 ADC と分析専用サービスアカウントを分けます。配備者への Service Account Token Creator は対象アカウント単体に限定します。分析用にはハブで BigQuery Job User、Service Usage Consumer、MCP Tool User と、Skill・SkillRevision を除く条件付き Agent Registry API Viewer を使用します。対象 Skill 単体には [Agent Registry API Viewer](https://docs.cloud.google.com/iam/docs/roles-permissions/agentregistry)、対象 Data Agent 単体には [Gemini Data Analytics Data Agent User](https://docs.cloud.google.com/iam/docs/roles-permissions/geminidataanalytics) を付与します。

各事業では対象の Entry Group に Dataplex Content User、データセットに BigQuery Metadata Viewer、許可した各表に BigQuery Data Viewer を付与します。MCP の projectId と課金先にはハブ、entry には各事業の対象を指定します。横断用での確認結果を専用 2 件や追加の Skill 3 件には適用せず、分析主体で個別に疎通を確認してください。Web UI と評価への組み込みは未完了です。

### 10. ローカル評価

`make eval` は [評価セット](eval/evalsets/) と同名の [設定](eval/configs/) を使い、`normal`、`abnormal_pii`、`abnormal_injection`、`scenario_quality`、`scenario_conversation` の順に、従来の EC 用 5 セット（計 8 ケース）を実行します。[独自指標](eval/metrics.py) の Skill 名は `SKILL_REVISIONS` から取得します。評価時だけ `ADK_DISABLE_CONTEXT_CACHE=1` を設定し、ADK コマンドが異常終了した場合は以降の処理を止めます。

モデルを呼び出すため、分析用 ADC とモデルの設定が必要です。PII 検査など Model Armor のブロックを期待するケースでは `MODEL_ARMOR_TEMPLATE` も設定します。現状は分析への接続が未完了で、データ取得を前提にしたケースは検証できません。

結果は `src/cross_business_ontology_agent/.adk/eval_history/` に保存されます。任意の保存先に同期する場合は、内容と公開範囲を確認し、`<bucket>` を保存先のバケット名に置き換えてから `make eval EVAL_STORAGE_URI="gs://<bucket>"` を実行します。全コマンドが正常終了した後に [gcloud storage rsync](https://docs.cloud.google.com/sdk/gcloud/reference/storage/rsync) で履歴ディレクトリを 指定バケットの `evals/` に同期します。
