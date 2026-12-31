# Cross-Business Ontology Agent

[![License: MITNC-1.1](https://img.shields.io/badge/License-MITNC--1.1-red.svg)](LICENSE)

## 概要

[ec-analytics-agent](https://github.com/PHPer8080/ec-analytics-agent) をベースに、
引越しと家電 EC のデータを日本語で分析できるようにした、Google ADK で構築したデータ分析エージェントです。

両事業の合成データを使い、共通会員基盤や全社オントロジーを加えると事業横断の質問への
回答精度がどう変わるかを検証します。単独事業の質問は専用の Data Agent、
両事業にまたがる質問のみ横断用の Data Agent に送ります。

## 全体構成図

[![引越し・家電 EC と分析エージェント、共通会員基盤、全社オントロジーの構成図](architecture.svg)](architecture.svg)

## 検証フェーズ

| Phase | 参照できるデータ・知識 | 顧客の事業間名寄せ |
|---|---|---|
| **Phase 0** | 事業別のテーブル・用語集・Graph・Context Set のみ | 行わない（根拠不在のため停止） |
| **Phase 1** | Phase 0 ＋ 共通会員基盤・全社用語集 | 共通会員基盤のみ許可 |
| **Phase 2** | Phase 1 ＋ 全社オントロジー（ハブ Graph・Context Set） | 正式な対応関係・Graph 経路で判定 |

## セットアップ手順

### 1. 環境・プロジェクト準備

前提: Python 3.12 / `uv` / GNU Make / `gcloud` / `bq` / Node.js 22.12+ / `npm`

```bash
uv sync --locked --python 3.12
npm install --global @google-cloud/kcmd@0.2.6
make check-test-data
```

課金有効な 3 プロジェクトを用意し、配備完了まで同じシェルで実行します。

```bash
gcloud auth login --update-adc
export GOOGLE_CLOUD_PROJECT="<ハブID>"
export MOVING_PROJECT_ID="<引越しID>"
export EC_PROJECT_ID="<家電ECID>"
```

有効化する API:

<!-- markdownlint-disable MD013 -->
| プロジェクト | API |
|---|---|
| 引越し・家電 EC | BigQuery, Dataplex |
| ハブ | BigQuery, Vertex AI, Gemini Data Analytics, Agent Registry, Dataplex, Model Armor, Cloud Resource Manager, IAM, IAM Service Account Credentials |
<!-- markdownlint-enable MD013 -->

### 2. BigQuery テーブル作成・合成データ投入

```bash
uv run --locked python -m bigquery.table.deploy --target moving
uv run --locked python -m bigquery.table.deploy --target ec
```

<!-- markdownlint-disable MD033 -->
<details>
<summary>空テーブル確認付きの合成データ投入スクリプト（19 表）</summary>
<!-- markdownlint-enable MD033 -->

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

投入件数は `make check-test-data` の出力と照合します（ロードは表単位で確定）。

</details>

### 3. 用語集・Graph・Context Set の配備

```bash
# 差分確認 → 配備（用語集 / Graph）
uv run --locked python -m knowledge_catalog.glossary.deploy --target moving
uv run --locked python -m knowledge_catalog.glossary.deploy --target ec
uv run --locked python -m knowledge_catalog.glossary.deploy --target moving --deploy
uv run --locked python -m knowledge_catalog.glossary.deploy --target ec --deploy
make deploy-bigquery-graph TARGET=moving
make deploy-bigquery-graph TARGET=ec

# 差分確認 → 公開（Context Set）
uv run --locked python -m knowledge_catalog.knowledge.deploy --target moving
uv run --locked python -m knowledge_catalog.knowledge.deploy --target ec
uv run --locked python -m knowledge_catalog.knowledge.deploy --target moving --deploy
uv run --locked python -m knowledge_catalog.knowledge.deploy --target ec --deploy
```

### 4. 分析 Skill の登録（Agent Registry）

初回登録（[4 件の Skill](agent_registry/definitions/) が未登録の場合）:

```bash
export SKILL_DEFINITIONS="kurashi-works-analysis analysis-workflow \
metric-interpretation response-format"
make deploy-analysis-skill SKILL_REVISIONS=
```

返された版 ID を [Makefile](Makefile) の `SKILL_REVISIONS` に設定し、
`SKILL_SHA256` と再照合します。版追加時は `make update-analysis-skill` を使います。

```bash
make deploy-analysis-skill
```

### 5. Data Agent・Model Armor 配備と Registry 手動登録

```bash
make deploy-data-agent
make deploy-model-armor MODEL_ARMOR_DEFINITIONS=kurashi-works-analysis
```

`make deploy-data-agent` 後、ハブの `global` の Agent Registry に次の 3 件を手動登録します
（`NO_SPEC` / `HTTP_JSON`、個別 URL を 1 件ずつ指定し、相互参照・重複なし・MCP `lookup_entry` を確認）。

- `kurashi-works-moving`（引越し）
- `kurashi-works-ec`（家電 EC）
- `kurashi-works-analysis`（事業横断）

<!-- markdownlint-disable MD013 -->
```text
https://geminidataanalytics.googleapis.com/v1/projects/<ハブID>/locations/global/dataAgents/<Data Agent ID>
```
<!-- markdownlint-enable MD013 -->

### 6. 分析用サービスアカウントの権限設定

ハブに分析用 SA を作成し、以下の最小権限を付与します（対象外のリソースには付けません）。

```bash
gcloud iam service-accounts create kurashi-works-analyst --project="$GOOGLE_CLOUD_PROJECT"
```

<!-- markdownlint-disable MD013 -->
| 場所 | 対象リソース | ロール（`roles/` 以下） | 用途 |
|---|---|---|---|
| ハブ | プロジェクト | `bigquery.jobUser`, `serviceusage.serviceUsageConsumer` | クエリ実行・API 利用 |
| ハブ | プロジェクト | `mcp.toolUser`, `aiplatform.expressUser` | MCP ツール・Gemini 推論 |
| ハブ | プロジェクト | `modelarmor.user` | 入出力の安全検査 |
| ハブ | プロジェクト（Skill / SkillRevision 除く条件付き） | `agentregistry.viewer` | Service・MCP サーバーの取得 |
| ハブ | 対象 Skill 4 件（個別） | `agentregistry.viewer` | 分析 Skill の取得 |
| ハブ | Data Agent 3 件 | `geminidataanalytics.dataAgentUser` | 分析依頼の送信 |
| スポーク | Context Set Entry Group | `dataplex.contentUser` | 業務規則の取得 |
| スポーク | 用語集 | `dataplex.catalogViewer` | 用語定義の参照 |
| スポーク | データセット | `bigquery.metadataViewer` | テーブル定義の参照 |
| スポーク | 引越し 10 表 / 家電 EC 9 表 | `bigquery.dataViewer` | 実データの参照（読取専用） |
<!-- markdownlint-enable MD013 -->

対象外の Data Agent やハブの会員表にアクセスできないことを確認します。

### 7. ローカル評価（`make eval`）

評価を実行するユーザーに、`kurashi-works-analyst` 単体への
`roles/iam.serviceAccountTokenCreator`（SA 偽装権限）を付与してから、
手順 1 の 3 ID を設定したシェルで実行します。

```bash
gcloud auth application-default login
export MODEL_ARMOR_TEMPLATE=kurashi-works-analysis
make eval
```

既定は **5 セット・16 シナリオ（延べ 70 判定）** です。詳細は [eval/README.md](eval/README.md) を参照してください。
