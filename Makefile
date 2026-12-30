.PHONY: help web eval check-test-data
.PHONY: check-bigquery deploy-bigquery compile-bigquery-graph check-bigquery-graph deploy-bigquery-graph
.PHONY: check-knowledge-catalog deploy-knowledge-catalog check-context-set deploy-context-set
.PHONY: deploy-analysis-skill update-analysis-skill deploy-data-agent
.PHONY: deploy-model-armor deploy-analytics-dataset

UV     ?= uv
PYTHON ?= $(UV) run --locked python
ADK    ?= $(UV) run --locked adk
GRAPH_COMPILER := $(UV) run --no-project --python 3.12 --with 'bigquery-agent-analytics[owl]==0.7.0' --with pyyaml python -m bigquery.graph.compile_graph

export ADK_SUPPRESS_EXPERIMENTAL_FEATURE_WARNINGS := 1
export PYTHONWARNINGS := ignore::UserWarning:google.adk.dependencies.vertexai
export GOOGLE_CLOUD_LOCATION := global
web eval: export GOOGLE_GENAI_USE_ENTERPRISE := true
web eval: override ANALYST_MODE = $@
web eval: override ANALYST_SERVICE_ACCOUNT_ID := kurashi-works-analyst
export ANALYST_SERVICE_ACCOUNT_ID ANALYST_MODE
# ADK が .env から API キーや別の接続先を再設定しないよう、空値を明示する。
web eval: override ADK := env GOOGLE_API_KEY= GEMINI_API_KEY= GOOGLE_VERTEX_BASE_URL= GOOGLE_GEMINI_BASE_URL= $(ADK)

# 配備先で確認した既定版を固定する。新規プロジェクトの初回登録は SKILL_REVISIONS= で実行する。
export SKILL_REVISIONS ?= kurashi-works-analysis=rev-caa56dc1-c5c6-4658-9ea9-13d8f0599847 \
	analysis-workflow=rev-55ad4cb6-34d3-44b8-a122-ec10b409553c \
	metric-interpretation=rev-99292d6a-450d-4261-8f67-52e1b4cf0101 \
	response-format=rev-890a8fe3-9a20-4657-9460-dab8159bd790
# Registry の応答とは独立に、承認した配備元 ZIP と照合する。
export SKILL_SHA256 ?= kurashi-works-analysis=b6e91ded4a14572eae40a55ad88d4d50ea57829ec82b3258f5be5480720dd029 \
	analysis-workflow=1df5e371fe968accb329f59c337220e9e2a255218ef5dc22948528ad9efb774f \
	metric-interpretation=7df17c35e2dd9d1138417a14e4560b34473ed8994f6c0b336dff786ca073c080 \
	response-format=33c08047bf0bcd2b842e69a9e5b4e3f482394d119f764a30b7108983ac201c5b
# 公開した Context Set の ID とページ順・本文を含む照合値。
export MOVING_CONTEXT_SET ?= kurashi-works-moving-spoke
export MOVING_CONTEXT_SHA256 ?= 5da1ba4dfef8c7f0804191fd4ebefa5a17f3a28e4af9acee2f03b2b15692446c
export EC_CONTEXT_SET ?= kurashi-works-ec-spoke
export EC_CONTEXT_SHA256 ?= f93dfcba5dad878457fdc121a4d73ed2a44769b82e75e7f64750ca1227c75810

# アプリのログ記録は AGENT_ANALYTICS_DATASET が設定された場合だけ有効にする。
PROJECT_ID ?= $(or $(GOOGLE_CLOUD_PROJECT),$(shell gcloud config get-value project 2>/dev/null))
ANALYTICS_DATASET ?= $(or $(AGENT_ANALYTICS_DATASET),cross_business_ontology_agent_logs)
ANALYTICS_LOCATION ?= $(or $(AGENT_ANALYTICS_LOCATION),us-central1)

help:  ## 利用可能なターゲットを表示
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

web:  ## ADK Dev UI をローカル起動 (分析用 SA、ハブ・両事業の ID を使用)
	$(ADK) web src

ifneq ($(strip $(EVAL_STORAGE_URI)),)
eval: export ADK_EVAL_STORAGE_URI := $(EVAL_STORAGE_URI)
endif
export EVAL_SETS ?= single quality conversation safety unanswerable
eval: $(foreach name,$(EVAL_SETS),eval/evalsets/$(name).json eval/configs/$(name).json)
eval:  ## EVAL_SETS で評価セットを選択 (既定は全5セット38件、保存先 ADK_EVAL_STORAGE_URI、互換 EVAL_STORAGE_URI)
	@set -ef; trap 'exit 130' INT; trap 'exit 143' TERM; \
	: "$${EVAL_SETS:?評価セットを指定してください}"; \
	case "$$ADK_EVAL_STORAGE_URI" in gs://*/*) echo "gs:// にはバケット名のみ指定してください" >&2; exit 1;; esac; \
	case "$$EVAL_SETS" in *[!a-zA-Z0-9_\ -]*) echo "評価セット名が不正です" >&2; exit 1;; esac; \
	status=0; \
	for name in $$EVAL_SETS; do \
		echo "--- $$name ---"; \
		$(ADK) eval src/cross_business_ontology_agent eval/evalsets/$$name.json \
		  --config_file_path eval/configs/$$name.json || { status=$$?; [ "$$status" -eq 1 ] || exit "$$status"; }; \
	done; \
	exit "$$status"

check-test-data:  ## 合成データの全件検査と固定例 15 件の検算
	$(PYTHON) -m bigquery.test_data.quality
	$(PYTHON) -m bigquery.test_data.generate --regression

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

deploy-data-agent:  ## Data Agent を作成・更新 (省略時は業務用のみ、ログ調査は DATA_AGENT_DEFINITIONS=operations/agent-log-investigator)
	set -f; $(PYTHON) data_agents/deploy.py $$DATA_AGENT_DEFINITIONS

deploy-model-armor:  ## Model Armor テンプレートを作成・更新 (MODEL_ARMOR_DEFINITIONS 省略時は全件)
	set -f; $(PYTHON) model_armor/deploy.py $$MODEL_ARMOR_DEFINITIONS

deploy-analytics-dataset:  ## 行動ログ用の BigQuery データセットを新規作成 (既存なら維持)
	@project="$(or $(PROJECT_ID),$(error GOOGLE_CLOUD_PROJECT を設定してください))"; \
	bq --project_id="$$project" --location="$(ANALYTICS_LOCATION)" mk --dataset --force \
	  --description="ADK エージェントの行動ログ" "$$project:$(ANALYTICS_DATASET)"
