import os

from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps import App

from .agents import root_agent
from .plugins import build_bigquery_analytics_plugin, build_model_armor_plugin, build_reflect_retry_plugin

plugins = [build_model_armor_plugin(), build_bigquery_analytics_plugin(), build_reflect_retry_plugin()]

# name はエージェントを読み込むディレクトリ名と揃える。揃えないと Runner が警告する
app = App(
    name="cross_business_ontology_agent",
    root_agent=root_agent,
    plugins=[plugin for plugin in plugins if plugin is not None],
    # 適用時は ADK が system_instruction を None にし評価が組み立てられないため、
    # make eval では ADK_DISABLE_CONTEXT_CACHE で無効化する。
    # min_tokens は明示キャッシュの下限以上にする。下回ると作成が 400 になる
    context_cache_config=None if os.environ.get("ADK_DISABLE_CONTEXT_CACHE") else ContextCacheConfig(min_tokens=4096),
)
