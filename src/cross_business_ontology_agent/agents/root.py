from google.adk.agents.llm_agent import LlmAgent
from google.adk.planners.built_in_planner import BuiltInPlanner
from google.genai import types

from ..guards import DATA_AGENT_SUMMARY, build_root_guard
from ..prompts import ROOT_DESCRIPTION, ROOT_SYSTEM_PROMPT
from .data_analyst import SAFETY_SETTINGS, data_analyst_agent, model

root_agent = LlmAgent(
    model=model,
    name="cross_business_ontology_root",
    description=ROOT_DESCRIPTION,
    instruction=ROOT_SYSTEM_PROMPT.format(DATA_AGENT_SUMMARY=DATA_AGENT_SUMMARY),
    sub_agents=[data_analyst_agent],
    before_model_callback=build_root_guard(),
    # handoff の判定だけなので思考量を絞る
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)),
    generate_content_config=types.GenerateContentConfig(safety_settings=SAFETY_SETTINGS),
)
