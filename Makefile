.PHONY: help generate-test-data check-test-data check-regression fixture-sql
.PHONY: check-bigquery deploy-bigquery compile-bigquery-graph check-bigquery-graph deploy-bigquery-graph
.PHONY: check-knowledge-catalog deploy-knowledge-catalog check-context-set deploy-context-set
.PHONY: deploy-analysis-skill update-analysis-skill deploy-data-agent
.PHONY: deploy-model-armor deploy-analytics-dataset web eval

UV     ?= uv
PYTHON ?= $(UV) run --locked python
ADK    ?= $(UV) run --locked adk
APP_DIR := src/cross_business_ontology_agent
GRAPH_COMPILER := $(UV) run --no-project --python 3.12 --with 'bigquery-agent-analytics[owl]==0.7.0' --with pyyaml python -m bigquery.graph.compile_graph

export ADK_SUPPRESS_EXPERIMENTAL_FEATURE_WARNINGS := 1
export PYTHONWARNINGS := ignore::UserWarning:google.adk.dependencies.vertexai
export GOOGLE_CLOUD_LOCATION := global
# 配備先で確認した既定版を固定する。新規プロジェクトの初回登録は SKILL_REVISIONS= で実行する。
export SKILL_REVISIONS ?= kurashi-works-analysis=rev-caa56dc1-c5c6-4658-9ea9-13d8f0599847 \
	analysis-workflow=rev-55ad4cb6-34d3-44b8-a122-ec10b409553c \
	metric-interpretation=rev-99292d6a-450d-4261-8f67-52e1b4cf0101 \
	response-format=rev-890a8fe3-9a20-4657-9460-dab8159bd790

# アプリのログ記録は AGENT_ANALYTICS_DATASET が設定された場合だけ有効にする。
PROJECT_ID ?= $(GOOGLE_CLOUD_PROJECT)
ANALYTICS_DATASET ?= $(or $(AGENT_ANALYTICS_DATASET),cross_business_ontology_agent_logs)
ANALYTICS_LOCATION ?= $(or $(AGENT_ANALYTICS_LOCATION),us-central1)

help:  ## 利用可能なターゲットを表示
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

generate-test-data:  ## 合成データをメモリ上で生成して件数を表示
	$(PYTHON) -m bigquery.test_data.generate

check-test-data:  ## 生成データの全件検査と表ごとのハッシュ出力
	$(PYTHON) -m bigquery.test_data.quality

check-regression:  ## 集計ロジックを固定例 14 件で検算
	$(PYTHON) -m bigquery.test_data.generate --regression

fixture-sql:  ## 固定例の検算用 SQL を標準出力に表示
	@$(PYTHON) -m bigquery.test_data.fixture_sql

check-bigquery:  ## データセットとテーブルの DDL を 1 文ずつ検証 (TARGET=ec、moving)
	$(PYTHON) -m bigquery.table.deploy --target "$$TARGET" --dry-run

deploy-bigquery:  ## 指定先の BigQuery データセットとテーブルを新規作成 (TARGET=ec、moving)
	$(PYTHON) -m bigquery.table.deploy --target "$$TARGET"

compile-bigquery-graph:  ## ontology と Graph DDL をローカルで再生成 (TARGET=ec、moving)
	$(GRAPH_COMPILER) --target "$$TARGET"

check-bigquery-graph:  ## Graph の再生成結果と DDL を検証 (TARGET=ec、moving)
	$(GRAPH_COMPILER) --target "$$TARGET" --check
	$(PYTHON) -m bigquery.graph.deploy --target "$$TARGET" --dry-run

deploy-bigquery-graph: check-bigquery-graph  ## 検証後に事業別 Graph だけを新規作成 (TARGET=ec、moving)
	$(PYTHON) -m bigquery.graph.deploy --target "$$TARGET"

check-knowledge-catalog:  ## 用語集の配備先と定義を参照専用で検査 (TARGET=ec、moving)
	$(PYTHON) -m knowledge_catalog.glossary.deploy --target "$$TARGET"

deploy-knowledge-catalog:  ## 検査後に用語集・カテゴリ・用語・リンクの不足分を作成 (TARGET=ec、moving)
	$(PYTHON) -m knowledge_catalog.glossary.deploy --target "$$TARGET" --deploy

check-context-set:  ## Context Set の公開差分を確認 (TARGET=ec、moving)
	$(PYTHON) -m knowledge_catalog.knowledge.deploy --target "$$TARGET"

deploy-context-set:  ## Context Set を公開し、再取得して照合 (TARGET=ec、moving)
	$(PYTHON) -m knowledge_catalog.knowledge.deploy --target "$$TARGET" --deploy

deploy-analysis-skill:  ## Skill を初回登録または照合 (SKILL_DEFINITIONS 必須)
	set -f; $(PYTHON) -m agent_registry.deploy -- $$SKILL_DEFINITIONS

update-analysis-skill:  ## Skill の版を追加または再利用 (SKILL_DEFINITIONS 必須、既定版を維持)
	set -f; $(PYTHON) -m agent_registry.deploy --update -- $$SKILL_DEFINITIONS

deploy-data-agent:  ## Data Agent を作成・更新 (DATA_AGENT_DEFINITIONS 省略時は全件)
	set -f; $(PYTHON) data_agents/deploy.py $$DATA_AGENT_DEFINITIONS

deploy-model-armor:  ## Model Armor テンプレートを作成・更新 (MODEL_ARMOR_DEFINITIONS 省略時は全件)
	set -f; $(PYTHON) model_armor/deploy.py $$MODEL_ARMOR_DEFINITIONS

deploy-analytics-dataset:  ## 行動ログ用の BigQuery データセットを新規作成 (既存なら維持)
	@project="$(PROJECT_ID)"; \
	if [ -z "$$project" ]; then project=$$(gcloud config get-value project) || exit 1; fi; \
	: "$${project:?GOOGLE_CLOUD_PROJECT を設定してください}"; \
	bq --project_id="$$project" --location="$(ANALYTICS_LOCATION)" mk --dataset --force \
	  --description="ADK エージェントの行動ログ" "$$project:$(ANALYTICS_DATASET)"

web:  ## ADK Dev UI をローカル起動 (分析データ取得は未接続)
	$(ADK) web --host 127.0.0.1 --port 8000 $(APP_DIR)

# キャッシュ適用時は system_instruction が空になり、評価時に AgentDetails を組み立てられない。
eval: export ADK_DISABLE_CONTEXT_CACHE := 1
eval:  ## 従来の EC 評価 5 セットを実行 (EVAL_STORAGE_URI 指定時は結果を同期)
	@for name in normal abnormal_pii abnormal_injection scenario_quality scenario_conversation; do \
		echo "--- $$name ---"; \
		$(ADK) eval $(APP_DIR) eval/evalsets/$$name.json \
		  --config_file_path eval/configs/$$name.json || exit 1; \
	done
ifneq ($(strip $(EVAL_STORAGE_URI)),)
	gcloud storage rsync $(APP_DIR)/.adk/eval_history "$${EVAL_STORAGE_URI%/}/evals"
endif
