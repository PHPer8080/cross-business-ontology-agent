.PHONY: help web eval check-test-data
.PHONY: compile-bigquery-graph check-bigquery-graph deploy-bigquery-graph
.PHONY: deploy-analysis-skill update-analysis-skill deploy-data-agent
.PHONY: tf-fmt tf-init-local tf-validate tf-test tf-check-projects tf-init tf-plan tf-apply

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

help:  ## コマンド一覧を表示
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

web:  ## ADK Dev UI を起動
	$(ADK) web src

ifneq ($(strip $(EVAL_STORAGE_URI)),)
eval: export ADK_EVAL_STORAGE_URI := $(EVAL_STORAGE_URI)
endif
EVAL_SETS ?= single safety quality conversation
EVAL_PARALLELISM ?= 2
EVAL_CAFFEINATE ?= 1
# safety は従来どおり両方の異常系を選ぶ。採点指標はセットごとに分ける。
override EVAL_SETS := $(patsubst safety,abnormal_pii abnormal_injection,$(EVAL_SETS))
export EVAL_SETS EVAL_PARALLELISM EVAL_CAFFEINATE
eval: SHELL := /bin/bash
eval: $(foreach name,$(EVAL_SETS),eval/evalsets/$(name).json eval/configs/$(name).json)
eval:  ## 回答を評価 (既定は 5 セット・16 シナリオを各 1 回、延べ 70 判定)
ifneq ($(words $(EVAL_SETS)),$(words $(sort $(EVAL_SETS))))
	$(error 評価セットが重複しています。safety は abnormal_pii と abnormal_injection の両方を含みます)
endif
	@# ADK は件数を詳細より先に出すため、ケース別の判定を表示してから件数を出す。
	@set -ef -o pipefail; trap 'exit 130' INT; trap 'exit 143' TERM; \
	: "$${EVAL_SETS:?評価セットを指定してください}"; \
	case "$$EVAL_PARALLELISM" in ''|0*|*[!0-9]*) echo "EVAL_PARALLELISM は 1 以上の整数を指定してください" >&2; exit 1;; esac; \
	case "$$ADK_EVAL_STORAGE_URI" in gs://*/*) echo "gs:// にはバケット名のみ指定してください" >&2; exit 1;; esac; \
	case "$$EVAL_SETS" in *[!a-zA-Z0-9_\ -]*) echo "評価セット名が不正です" >&2; exit 1;; esac; \
	caffeinate=(); \
	if [ "$$EVAL_CAFFEINATE" != 0 ] && [ "$$(uname -s)" = Darwin ] && command -v caffeinate >/dev/null 2>&1; then \
		caffeinate=(caffeinate -i); \
	fi; \
	status=0; \
	for name in $$EVAL_SETS; do \
		echo "--- $$name ---"; \
		$${caffeinate[@]+"$${caffeinate[@]}"} $(ADK) eval src/cross_business_ontology_agent "eval/evalsets/$$name.json" \
		  --config_file_path eval/configs/$$name.json --num_runs 1 --parallelism "$$EVAL_PARALLELISM" --log_level WARNING --print_detailed_results \
		  | awk -v name="$$name" '\
		    /^  Tests passed: [0-9]+$$/ && !passed { passed=substr($$0, 3) } \
		    /^  Tests failed: [0-9]+$$/ && !failed { failed=substr($$0, 3) } \
		    $$0 == "Eval Set Id: " name { header=NR } \
		    header && NR == header+1 && /^Eval Id: / { id=$$3 } \
		    id && NR == header+2 && /^Overall Eval Status: / { print id "  " $$4; id="" } \
		    END { if (passed && failed) { print passed; print failed; print "" } }' \
		  || { status=$$?; [ "$$status" -eq 1 ] || exit "$$status"; }; \
	done; \
	exit "$$status"

check-test-data:  ## 合成データの全件検査と固定例 15 件の検算
	$(PYTHON) -m bigquery.test_data.quality
	$(PYTHON) -m bigquery.test_data.generate --regression

compile-bigquery-graph:  ## ontology と Graph DDL をローカルで再生成 (TARGET=ec、moving)
	$(GRAPH_COMPILER) --target "$$TARGET"

check-bigquery-graph:  ## Graph の再生成結果と DDL を検証 (TARGET=ec、moving)
	$(GRAPH_COMPILER) --target "$$TARGET" --check
	$(PYTHON) -m bigquery.graph.deploy --target "$$TARGET" --dry-run

deploy-bigquery-graph: check-bigquery-graph  ## 検証後に事業別 Graph だけを新規作成 (TARGET=ec、moving)
	$(PYTHON) -m bigquery.graph.deploy --target "$$TARGET"

deploy-analysis-skill:  ## Skill を初回登録または照合 (SKILL_DEFINITIONS 必須)
	set -f; $(PYTHON) -m agent_registry.deploy -- $$SKILL_DEFINITIONS

update-analysis-skill:  ## Skill の版を追加または再利用 (SKILL_DEFINITIONS 必須、既定版を維持)
	set -f; $(PYTHON) -m agent_registry.deploy --update -- $$SKILL_DEFINITIONS

deploy-data-agent:  ## Data Agent を作成・更新 (省略時は business/ のみ、指定は business|operations/<name>)
	set -f; $(PYTHON) data_agents/deploy.py $$DATA_AGENT_DEFINITIONS

TERRAFORM ?= terraform
TF_TARGETS ?= hub spoke_moving spoke_ec
TF_BACKEND_CONFIG ?= ../backend.hcl

tf-fmt:  ## Terraform ファイルのフォーマットを検査
	$(TERRAFORM) fmt -check -recursive terraform

tf-init-local:  ## Terraform を backend なしで初期化 (TF_TARGETS="hub spoke_moving spoke_ec")
	@set -ef; \
	if [ -z "$(strip $(TF_TARGETS))" ]; then echo "TF_TARGETS を指定してください" >&2; exit 1; fi; \
	for t in $(TF_TARGETS); do \
		case "$$t" in hub|spoke_moving|spoke_ec) ;; *) echo "不正な TF_TARGETS: $$t" >&2; exit 1;; esac; \
		echo "--- init-local: $$t ---"; \
		$(TERRAFORM) -chdir=terraform/$$t init -backend=false; \
	done

tf-validate:  ## Terraform 構成を検査 (TF_TARGETS="hub spoke_moving spoke_ec")
	@set -ef; \
	if [ -z "$(strip $(TF_TARGETS))" ]; then echo "TF_TARGETS を指定してください" >&2; exit 1; fi; \
	for t in $(TF_TARGETS); do \
		case "$$t" in hub|spoke_moving|spoke_ec) ;; *) echo "不正な TF_TARGETS: $$t" >&2; exit 1;; esac; \
		echo "--- validate: $$t ---"; \
		$(TERRAFORM) -chdir=terraform/$$t validate; \
	done

tf-test:  ## Terraform ユニットテストを実行 (TF_TARGETS="hub spoke_moving spoke_ec")
	@set -ef; \
	if [ -z "$(strip $(TF_TARGETS))" ]; then echo "TF_TARGETS を指定してください" >&2; exit 1; fi; \
	for t in $(TF_TARGETS); do \
		case "$$t" in hub|spoke_moving|spoke_ec) ;; *) echo "不正な TF_TARGETS: $$t" >&2; exit 1;; esac; \
		echo "--- test: $$t ---"; \
		$(TERRAFORM) -chdir=terraform/$$t test; \
	done

tf-check-projects:  ## 3 プロジェクト ID の重複・形式と backend prefix 一致を検査
	@set -ef; \
	if [ -z "$(strip $(TF_TARGETS))" ]; then echo "TF_TARGETS を指定してください" >&2; exit 1; fi; \
	: "$${GOOGLE_CLOUD_PROJECT:?GOOGLE_CLOUD_PROJECT を設定してください}"; \
	: "$${MOVING_PROJECT_ID:?MOVING_PROJECT_ID を設定してください}"; \
	: "$${EC_PROJECT_ID:?EC_PROJECT_ID を設定してください}"; \
	for v in "$$GOOGLE_CLOUD_PROJECT" "$$MOVING_PROJECT_ID" "$$EC_PROJECT_ID"; do \
		case "$$v" in \
			*[!a-z0-9-]*) echo "プロジェクト ID の形式が不正: $$v" >&2; exit 1;; \
			[a-z]*[a-z0-9]) \
				len=$${#v}; \
				if [ "$$len" -lt 6 ] || [ "$$len" -gt 30 ]; then echo "プロジェクト ID の長さが不正: $$v" >&2; exit 1; fi;; \
			*) echo "プロジェクト ID の形式が不正: $$v" >&2; exit 1;; \
		esac; \
	done; \
	if [ "$$GOOGLE_CLOUD_PROJECT" = "$$MOVING_PROJECT_ID" ] || \
	   [ "$$GOOGLE_CLOUD_PROJECT" = "$$EC_PROJECT_ID" ] || \
	   [ "$$MOVING_PROJECT_ID" = "$$EC_PROJECT_ID" ]; then \
		echo "3 プロジェクト ID が重複しています" >&2; exit 1; \
	fi; \
	for t in $(TF_TARGETS); do \
		case "$$t" in hub|spoke_moving|spoke_ec) ;; *) echo "不正な TF_TARGETS: $$t" >&2; exit 1;; esac; \
		grep -Eq "^[[:space:]]*prefix[[:space:]]*=[[:space:]]*\"terraform/state/$$t\"$$" "terraform/$$t/terraform.tf" || { \
			echo "terraform/$$t/terraform.tf の backend prefix が一致しません" >&2; exit 1; \
		}; \
	done

tf-init:  ## Terraform backend を初期化 (TF_BACKEND_CONFIG=../backend.hcl)
	@set -ef; \
	if [ -z "$(strip $(TF_TARGETS))" ]; then echo "TF_TARGETS を指定してください" >&2; exit 1; fi; \
	for t in $(TF_TARGETS); do \
		case "$$t" in hub|spoke_moving|spoke_ec) ;; *) echo "不正な TF_TARGETS: $$t" >&2; exit 1;; esac; \
		echo "--- init: $$t ---"; \
		$(TERRAFORM) -chdir=terraform/$$t init -backend-config="$(TF_BACKEND_CONFIG)"; \
	done

tf-plan: tf-check-projects  ## Terraform plan を実行 (TF_TARGETS, TF_PLAN_ARGS 対応)
	@set -ef; \
	for t in $(TF_TARGETS); do \
		echo "--- plan: $$t ---"; \
		case "$$t" in \
			hub) \
				set -- -var="hub_project_id=$$GOOGLE_CLOUD_PROJECT"; \
				if [ -n "$$AGENT_ANALYTICS_DATASET" ]; then set -- "$$@" -var="analytics_dataset_id=$$AGENT_ANALYTICS_DATASET"; fi; \
				if [ -n "$$AGENT_ANALYTICS_TABLE" ]; then set -- "$$@" -var="analytics_table_id=$$AGENT_ANALYTICS_TABLE"; fi;; \
			spoke_moving) set -- -var="hub_project_id=$$GOOGLE_CLOUD_PROJECT" -var="moving_project_id=$$MOVING_PROJECT_ID";; \
			spoke_ec) set -- -var="hub_project_id=$$GOOGLE_CLOUD_PROJECT" -var="ec_project_id=$$EC_PROJECT_ID";; \
		esac; \
		$(TERRAFORM) -chdir=terraform/$$t plan "$$@" $(TF_PLAN_ARGS); \
	done

tf-apply: tf-check-projects  ## Terraform apply を実行 (TF_TARGETS, TF_PLAN_FILE, TF_APPLY_ARGS 対応)
	@set -ef; \
	for t in $(TF_TARGETS); do \
		echo "--- apply: $$t ---"; \
		if [ -n "$(strip $(TF_PLAN_FILE))" ]; then \
			$(TERRAFORM) -chdir=terraform/$$t apply $(TF_APPLY_ARGS) "$(TF_PLAN_FILE)"; \
		else \
			case "$$t" in \
				hub) \
					set -- -var="hub_project_id=$$GOOGLE_CLOUD_PROJECT"; \
					if [ -n "$$AGENT_ANALYTICS_DATASET" ]; then set -- "$$@" -var="analytics_dataset_id=$$AGENT_ANALYTICS_DATASET"; fi; \
					if [ -n "$$AGENT_ANALYTICS_TABLE" ]; then set -- "$$@" -var="analytics_table_id=$$AGENT_ANALYTICS_TABLE"; fi;; \
				spoke_moving) set -- -var="hub_project_id=$$GOOGLE_CLOUD_PROJECT" -var="moving_project_id=$$MOVING_PROJECT_ID";; \
				spoke_ec) set -- -var="hub_project_id=$$GOOGLE_CLOUD_PROJECT" -var="ec_project_id=$$EC_PROJECT_ID";; \
			esac; \
			$(TERRAFORM) -chdir=terraform/$$t apply "$$@" $(TF_APPLY_ARGS); \
		fi; \
	done
