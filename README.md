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

### 1. 環境・プロジェクト準備と Terraform 基盤構築

前提: Python 3.12 / `uv` / GNU Make / Terraform (`>= 1.14`) /
`gcloud` / `bq` / Node.js 22.12+ / `npm`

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

Terraform（`terraform/{hub,spoke_moving,spoke_ec}/`）で以下を管理します
（Terragrunt 不使用・GCS Remote State 3 分割）。

- **`hub`**
  - API 11 件
  - 分析用 SA・偽装権限・プロジェクト IAM・条件付き `agentregistry.viewer`
  - Model Armor テンプレート
  - Agent Registry Service 3 件
  - Data Agent IAM 3 件
  - 行動ログ Dataset（＋任意で `agent_events` 表 IAM）
- **`spoke_moving` / `spoke_ec`**
  - API 3 件
  - BigQuery Dataset・テーブル（引越し 10 表・家電 EC 9 表）
  - BigQuery Dataset / 全表 IAM
  - Dataplex 用語集・Context Set Entry Group IAM

有効化する API:

<!-- markdownlint-disable MD013 -->
| プロジェクト | API |
|---|---|
| ハブ | BigQuery, Vertex AI, Gemini Data Analytics, Agent Registry, Dataplex, Model Armor, Cloud Resource Manager, IAM, IAM Service Account Credentials, Service Usage, Cloud Storage |
| 引越し・家電 EC | BigQuery, Dataplex, Service Usage |
<!-- markdownlint-enable MD013 -->

1. 新規プロジェクトでは、Terraform と GCS バケット作成の前に前提 API を有効化します。

   ```bash
   gcloud services enable serviceusage.googleapis.com storage.googleapis.com \
     --project="${GOOGLE_CLOUD_PROJECT}"
   gcloud services enable serviceusage.googleapis.com \
     --project="${MOVING_PROJECT_ID}"
   gcloud services enable serviceusage.googleapis.com \
     --project="${EC_PROJECT_ID}"
   ```

2. ハブに Terraform State 用の GCS バケットを作成します
   （初回のみ手動作成、配備者専用。分析用 SA には権限を付与しません）。

   ```bash
   cat <<'JSON' > /tmp/tf-state-encryption.json
   {
     "gmekEnforcement": {"restrictionMode": "NotRestricted"},
     "cmekEnforcement": {"restrictionMode": "NotRestricted"},
     "csekEnforcement": {"restrictionMode": "FullyRestricted"}
   }
   JSON
   gcloud storage buckets create "gs://tf-state-${GOOGLE_CLOUD_PROJECT}" \
     --project="${GOOGLE_CLOUD_PROJECT}" \
     --location=us-central1 \
     --default-storage-class=STANDARD \
     --uniform-bucket-level-access \
     --public-access-prevention \
     --soft-delete-duration=7d \
     --encryption-enforcement-file=/tmp/tf-state-encryption.json
   gcloud storage buckets update "gs://tf-state-${GOOGLE_CLOUD_PROJECT}" \
     --project="${GOOGLE_CLOUD_PROJECT}" \
     --versioning
   rm -f /tmp/tf-state-encryption.json
   ```

3. `.gitignore` 対象のローカル設定ファイルを作成し、backend を初期化します。
   `terraform/hub/terraform.tfvars` では `analyst_impersonators` に自分のアカウントを指定し、
   新規構築の初回は `enable_analytics_log_table_iam = false` にします。

   ```bash
   cp terraform/backend.hcl.example terraform/backend.hcl
   cp terraform/hub/terraform.tfvars.example terraform/hub/terraform.tfvars
   # それぞれ bucket 名と analyst_impersonators を編集してから実行
   make tf-init
   ```

4. 新規構築の初回のみ、外部スクリプト配備より先に基盤リソースを適用します
   （`import` 不要。`-target` は追加のみ）。既定以外の
   `AGENT_ANALYTICS_DATASET` を使う場合は、hub 側に
   `-var="analytics_dataset_id=${AGENT_ANALYTICS_DATASET}"` も付けます。

   ```bash
   terraform -chdir=terraform/hub apply \
     -var="hub_project_id=${GOOGLE_CLOUD_PROJECT}" \
     -target=module.project_apis \
     -target=google_service_account.analyst \
     -target=google_service_account_iam_member.analyst_token_creator \
     -target=google_project_iam_member.analyst_project_roles \
     -target=google_project_iam_member.analyst_agent_registry_viewer \
     -target=google_model_armor_template.main \
     -target=google_bigquery_dataset.analytics_logs
   terraform -chdir=terraform/spoke_moving apply \
     -var="hub_project_id=${GOOGLE_CLOUD_PROJECT}" \
     -var="moving_project_id=${MOVING_PROJECT_ID}" \
     -target=module.project_apis \
     -target=google_bigquery_dataset.main \
     -target=google_bigquery_table.main
   terraform -chdir=terraform/spoke_ec apply \
     -var="hub_project_id=${GOOGLE_CLOUD_PROJECT}" \
     -var="ec_project_id=${EC_PROJECT_ID}" \
     -target=module.project_apis \
     -target=google_bigquery_dataset.main \
     -target=google_bigquery_table.main
   ```

### 2. 合成データ投入

Dataset とテーブル（19 表）は手順 1 の Terraform で作成済みです。
以下で空テーブルを確認しながら合成データを投入します。

<!-- markdownlint-disable MD033 -->
<details>
<summary>空テーブル確認付きの合成データ投入スクリプト（19 表）</summary>
<!-- markdownlint-enable MD033 -->

```bash
uv run --locked python - <<'PY'
import json
from google.cloud import bigquery
from bigquery.common import project_for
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

Skill 4 件への個別 `roles/agentregistry.viewer` は Terraform Provider に
専用 IAM リソースがないため管理外です。登録後、分析用 SA に対して対象 Skill 4 件
（`private-<Skill名>`）へ個別に `roles/agentregistry.viewer` を付与します。

<!-- markdownlint-disable MD013 -->
```bash
for name in kurashi-works-analysis analysis-workflow metric-interpretation response-format; do
  gcloud agent-registry skills add-iam-policy-binding "private-${name}" \
    --project="${GOOGLE_CLOUD_PROJECT}" \
    --location=global \
    --member="serviceAccount:kurashi-works-analyst@${GOOGLE_CLOUD_PROJECT}.iam.gserviceaccount.com" \
    --role="roles/agentregistry.viewer"
done
```
<!-- markdownlint-enable MD013 -->

### 5. Data Agent 配備

```bash
make deploy-data-agent
```

`data_agents/definitions/business/` の 3 件（`kurashi-works-moving`、`kurashi-works-ec`、
`kurashi-works-analysis`）を作成・更新します。

### 6. Agent Registry Service 登録と分析用 IAM の適用（Terraform）

Data Agent 本体と各スポークのテーブル・用語集・Context Set が揃った状態で、`make tf-plan` と
`make tf-apply` を実行します。Agent Registry Service 3 件の登録（`NO_SPEC` / `HTTP_JSON`）と、
分析用 SA の IAM 一式が一括適用されます。

```bash
make tf-plan
make tf-apply
```

アプリ側の環境変数 `AGENT_ANALYTICS_DATASET` / `AGENT_ANALYTICS_TABLE` を
既定値から変更する場合は、同じシェルに設定して `make tf-plan` / `make tf-apply`
を実行すると `-var` 経由で `hub` の対象データセット・テーブル名に反映されます。

<!-- markdownlint-disable MD013 -->
| 場所 | 対象リソース | ロール（`roles/` 以下） | 管理 |
|---|---|---|---|
| ハブ | プロジェクト | `bigquery.jobUser`, `serviceusage.serviceUsageConsumer`, `mcp.toolUser`, `aiplatform.expressUser`, `modelarmor.user` | Terraform |
| ハブ | プロジェクト（Skill / SkillRevision 除く条件付き） | `agentregistry.viewer` | Terraform |
| ハブ | 対象 Skill 4 件（個別） | `agentregistry.viewer` | `gcloud`（手順 4） |
| ハブ | Data Agent 3 件 | `geminidataanalytics.dataAgentUser` | Terraform |
| ハブ | 行動ログ表 `agent_events`（任意） | `bigquery.dataEditor` | Terraform（下記） |
| スポーク | Context Set Entry Group | `dataplex.contentUser` | Terraform |
| スポーク | 用語集 | `dataplex.catalogViewer` | Terraform |
| スポーク | データセット | `bigquery.metadataViewer` | Terraform |
| スポーク | 引越し 10 表 / 家電 EC 9 表 | `bigquery.dataViewer` | Terraform |
<!-- markdownlint-enable MD013 -->

<!-- markdownlint-disable MD013 -->
行動ログ表 `agent_events` について、分析用 SA にはデータセット単位のテーブル作成権限を付与していないため、ADK 初回実行での自動作成はできません。
ログ記録を有効化する場合は、次のいずれかでテーブルを作成した後に `terraform/hub/terraform.tfvars` で `enable_analytics_log_table_iam = true` に変更し、`make tf-plan TF_TARGETS=hub` / `make tf-apply TF_TARGETS=hub` を実行してください。

1. 配備者権限で対象データセットに `agent_events` テーブルを事前作成する。
2. データセットへ一時的に `roles/bigquery.dataEditor` を付与して ADK を初回実行し、テーブル作成後にデータセット権限を削除してから表 IAM を有効化する。
<!-- markdownlint-enable MD013 -->

対象外の Data Agent やハブの会員表・Terraform State バケットにアクセスできないことを確認します。

### 7. ローカル評価（`make eval`）

SA 偽装権限（`roles/iam.serviceAccountTokenCreator`）は手順 1 の
`terraform/hub/terraform.tfvars`（`analyst_impersonators`）で付与済みです。
手順 1 の 3 ID を設定したシェルで実行します。

```bash
gcloud auth application-default login
export MODEL_ARMOR_TEMPLATE=kurashi-works-analysis
make eval
```

既定は **5 セット・16 シナリオ（延べ 70 判定）** です。詳細は [eval/README.md](eval/README.md) を参照してください。
