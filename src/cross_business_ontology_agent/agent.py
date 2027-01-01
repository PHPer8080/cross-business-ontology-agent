from google.adk.apps import App

from .agents import root_agent
from .agents.data_analyst import ANALYTICS_TOOL_NAMES, credentials, skill_instructions
from .plugins import build_bigquery_analytics_plugin, build_model_armor_plugin, build_reflect_retry_plugin

plugins = [
    build_model_armor_plugin(credentials),
    build_bigquery_analytics_plugin(credentials, skill_instructions, ANALYTICS_TOOL_NAMES),
    build_reflect_retry_plugin(),
]

# name はエージェントを読み込むディレクトリ名と揃える。揃えないと Runner が警告する
app = App(
    name="cross_business_ontology_agent",
    root_agent=root_agent,
    plugins=[plugin for plugin in plugins if plugin is not None],
)
