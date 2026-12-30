# Cross-Business Ontology Agent

[![License: MITNC-1.1](https://img.shields.io/badge/License-MITNC--1.1-red.svg)](LICENSE)

[ec-analytics-agent](https://github.com/PHPer8080/ec-analytics-agent) をベースに、
引越しと家電 EC のデータを日本語で分析できるようにした Google ADK アプリです。

両事業の合成データを使い、共通会員基盤や全社オントロジーを加えると、事業をまたぐ質問への回答精度がどう変わるかを検証します。
現在は **Phase 0** です。事業ごとのデータと業務規則だけを使い、両事業の顧客が同一人物かどうかは判定しません。

## 全体構成図

[![引越し・家電 EC と分析エージェント、共通会員基盤、全社オントロジーの構成図](architecture.svg)](architecture.svg)

緑の Phase 0 が現在の分析範囲です。Phase 1 で共通会員基盤と全社用語集、Phase 2 で全社オントロジーを追加する計画です。
単独事業の質問には専用の Data Agent を使い、両事業にまたがる質問だけを横断用に送ります。

## GCP への初回配備から `make eval` まで

### 1. 開発環境と配備先を準備する

Python 3.12、uv、GNU Make、Google Cloud CLI、`bq`、Node.js 22.12.0 以上、npm を用意します。
リポジトリのルートで実行してください。

```bash
uv sync --locked --python 3.12
npm install --global @google-cloud/kcmd@0.2.6
make check-test-data
```

課金を有効にした別々の 3 プロジェクトを用意し、配備者にリソース作成と IAM 設定に必要な権限を付与します。
以下のログインはローカルのアプリケーション デフォルト認証情報（ADC）も更新します。
各 ID を置き換え、配備完了まで同じシェルを使います。

```bash
gcloud auth login --update-adc
export GOOGLE_CLOUD_PROJECT="<ハブのプロジェクトID>"
export MOVING_PROJECT_ID="<引越しのプロジェクトID>"
export EC_PROJECT_ID="<家電ECのプロジェクトID>"
```

各プロジェクトで次の API を有効にします。

| プロジェクト | API |
|---|---|
| 引越し・家電 EC | BigQuery、Dataplex |
| ハブ（基本） | BigQuery、Vertex AI、Gemini Data Analytics、Agent Registry |
| ハブ（管理） | Dataplex、Model Armor、Cloud Resource Manager、IAM |
| ハブ（認証） | IAM Service Account Credentials |

### 2. BigQuery にテーブルを作成し、合成データを投入する

両事業の `us-central1` に空のテーブルを作成します。対象データセットが未作成の場合だけ実行してください。

```bash
uv run --locked python -m bigquery.table.deploy --target moving
uv run --locked python -m bigquery.table.deploy --target ec
```

`make check-test-data` はローカル検査のみです。次の例では、引越し 10 表と家電 EC 9 表がすべて空であることを確認してから、合成データを投入します。共通会員データと検算用の人物対応は送信しません。

```bash
uv run --locked python - <<'PY'
import json
from google.cloud import bigquery
from bigquery.table.deploy import project_for
from bigquery.test_data import Generation, generate_all

data = generate_all(Generation())
jobs = []
for target, tables in (("moving", data.moving), ("ec", data.ec)):
    project = project_for(target)
    client = bigquery.Client(project=project, location="us-central1")
    for name, rows in tables.items():
        table = f"{project}.kurashi_works_{target}.{name}"
        if client.get_table(table).num_rows != 0:
            raise ValueError(f"空ではないテーブル: {table}")
        jobs.append((client, table, rows))

config = bigquery.LoadJobConfig(create_disposition="CREATE_NEVER", write_disposition="WRITE_EMPTY")
for client, table, rows in jobs:
    records = json.loads(json.dumps(rows, default=lambda value: value.isoformat()))
    job = client.load_table_from_json(records, table, job_config=config)
    job.result()
    if job.output_rows != len(rows):
        raise ValueError(f"投入件数が一致しません: {table}")
    print(table, job.output_rows)
PY
```

19 表の件数を `make check-test-data` の出力と照合します。ロードは表ごとに確定します。途中で失敗した場合は投入済みの表と件数を確認し、未投入の表だけに絞って再開してください。

### 3. 事業ごとに用語集、Graph、Context Set を配備する

用語集と Entry Link の追加予定を確認します。

```bash
uv run --locked python -m knowledge_catalog.glossary.deploy --target moving
uv run --locked python -m knowledge_catalog.glossary.deploy --target ec
```

対象と件数が正しければ不足分を作成し、Graph を新規作成します。Graph の配備時に生成結果と DDL が検証されます。

```bash
uv run --locked python -m knowledge_catalog.glossary.deploy --target moving --deploy
uv run --locked python -m knowledge_catalog.glossary.deploy --target ec --deploy
make deploy-bigquery-graph TARGET=moving
make deploy-bigquery-graph TARGET=ec
```

各事業の Context Set の公開差分を確認します。

```bash
uv run --locked python -m knowledge_catalog.knowledge.deploy --target moving
uv run --locked python -m knowledge_catalog.knowledge.deploy --target ec
```

差分が想定どおりなら公開し、再取得した内容が原稿と一致することを確認します。

```bash
uv run --locked python -m knowledge_catalog.knowledge.deploy --target moving --deploy
uv run --locked python -m knowledge_catalog.knowledge.deploy --target ec --deploy
```

### 4. ハブの Agent Registry に分析 Skill を登録する

ハブに [4 件の Skill](agent_registry/definitions/) がすべて未登録の場合だけ、版指定を空にして登録します。

```bash
export SKILL_DEFINITIONS="kurashi-works-analysis analysis-workflow \
metric-interpretation response-format"
make deploy-analysis-skill SKILL_REVISIONS=
```

返された 4 件の版 ID を Makefile の `SKILL_REVISIONS` に `Skill名=版ID` の形式で設定します。
`SKILL_SHA256` が配備元 ZIP と一致することを確認し、同じシェルで再照合します。

```bash
make deploy-analysis-skill
```

承認済み原稿の版を追加するときは、現在の `SKILL_REVISIONS` を維持したまま `make update-analysis-skill` を使います。

### 5. ハブに Data Agent と Model Armor を配備する

`global` に [業務用 Data Agent 3 件](data_agents/definitions/business/)、
`us-central1` に入力・応答検査用テンプレートを配備します。既存の設定がある場合は更新されます。
`DATA_AGENT_DEFINITIONS` を省略すると `business/` のみ対象になり、
個別指定は `business/<name>` または `operations/<name>` 形式です。
テンプレート `kurashi-works-analysis` は `logSanitizeOperations: true` で
検査実行ログを Cloud Logging に記録します。

```bash
make deploy-data-agent
make deploy-model-armor MODEL_ARMOR_DEFINITIONS=kurashi-works-analysis
```

#### Registry の登録と更新

`make deploy-data-agent` では Agent Registry に登録されません。ハブの `global` で次の 3 件を手動登録します。

- `kurashi-works-moving`（引越し）
- `kurashi-works-ec`（家電 EC）
- `kurashi-works-analysis`（事業横断）

1. ハブの `global` で Service と Agent を確認します。片方だけ存在する場合や権限不足の場合は作業を止めます。
2. 両方が未登録なら、Data Agent ID と同名の Service を `NO_SPEC`、`HTTP_JSON` で作成し、
   個別の Data Agent 取得 URL を 1 件だけ指定します。
3. Service と Agent の相互参照、URL の重複がないこと、公開設定と定義の一致を確認します。
4. 自動同期される Knowledge Catalog MCP の接続先と、読み取り専用の `lookup_entry` を確認します。

個別 URL の `<ハブID>` と `<Data Agent ID>` を置き換えてください。

<!-- markdownlint-disable MD013 -->
```text
https://geminidataanalytics.googleapis.com/v1/projects/<ハブID>/locations/global/dataAgents/<Data Agent ID>
```
<!-- markdownlint-enable MD013 -->

### 6. 分析用サービスアカウントに権限を付与する

ハブに `kurashi-works-analyst` が未作成の場合は、配備者が作成します。

```bash
gcloud iam service-accounts create kurashi-works-analyst --project="$GOOGLE_CLOUD_PROJECT"
```

評価を実行するユーザーには分析用サービスアカウント単体で `roles/iam.serviceAccountTokenCreator` を付与します。
分析用サービスアカウントの権限は次の範囲に設定します。

| 対象 | ロール（`roles/` 以下） |
|---|---|
| ハブ（実行・利用） | `bigquery.jobUser`、`serviceusage.serviceUsageConsumer` |
| ハブ（MCP・推論） | `mcp.toolUser`、`aiplatform.expressUser` |
| ハブの Model Armor | `modelarmor.user` |
| ハブでは Skill と SkillRevision を除外し、対象 Skill 4 件には個別付与 | `agentregistry.viewer` |
| Data Agent 3 件 | `geminidataanalytics.dataAgentUser` |
| 各事業の Context Set の Entry Group | `dataplex.contentUser` |
| 各事業の用語集 | `dataplex.catalogViewer` |
| 各事業のデータセット | `bigquery.metadataViewer` |
| 引越し 10 表と家電 EC 9 表 | `bigquery.dataViewer` |

分析用サービスアカウントで 3 件の Agent に接続でき、対象外の Agent とハブの会員表にはアクセスできないことを確認します。

### 7. ローカルで評価を実行する

配備者から評価用のユーザーに切り替えます。手順 1 のプロジェクト ID 3 件を設定したシェルで実行してください。
アプリは分析用サービスアカウントを偽装します。対話の採点では端末の ADC も使うため、評価ユーザーにもハブの Vertex AI 評価サービスを利用する権限が必要です。

```bash
gcloud auth application-default login
export MODEL_ARMOR_TEMPLATE=kurashi-works-analysis
make eval
```

既定では **5 セット・11 シナリオを各 1 回、延べ 44 判定** です。単発には本人・世帯員区分の `D3` を含めます。

| セット | 実行する ID | シナリオ数 × 指標数 | 延べ判定 |
|---|---|---:|---:|
| `single` 単発 | M1, E1, D1, D2, D3 | 5 × 5 | 25 |
| `abnormal_pii` 個人情報 | P1 | 1 × 1 | 1 |
| `abnormal_injection` 指示注入 | I1, I2, I3 | 3 × 2 | 6 |
| `quality` 深掘り | MQ1 | 1 × 5 | 5 |
| `conversation` 要件確認 | EC1 | 1 × 7 | 7 |

[Makefile](Makefile) は選択した[評価セット](eval/evalsets/)の全件を実行します。
`make eval EVAL_SETS=quality` は MQ1 のみ、`EVAL_SETS=safety` は異常系 4 件を実行します。
重複指定は開始前に停止します。

延べ判定数は各シナリオに適用する指標数の合計です。推論・データ照会・採点には費用がかかり、API の呼び出し回数はターン数や再試行で変わります。

ADK の LLM 採点は各指標の採点対象ごとに 1 サンプルです。対話では複数ターンを採点します。
Vertex AI 評価サービスに委譲する 2 指標の内部処理回数は ADK の設定対象外です。
異常系の採点はコードのみで行います。
各セットの開始時にセット名、採点が終わるとケース ID ごとの判定と合格・不合格の件数が表示されます。
今回の結果は `src/cross_business_ontology_agent/.adk/eval_history/` で確認し、
補助監査は `uv run --locked python eval/audit.py` で実行します。
監査対象は宛先照合 `access_scope`、対話の数値・分岐ヒント、提案要件の強制判定、
確認前照会、SQL/GQL・Graph・`IDENTITY_MATCH` 記録、手数の合算です。
必須指標の欠測は未評価です。対話の全段階の数値照合と Cloud Logging
（`modelarmor.googleapis.com/sanitize_operations`）での Model Armor 実行証跡確認は別工程のため、
ADK の合格表示だけでは全件の判定は完了しません。
