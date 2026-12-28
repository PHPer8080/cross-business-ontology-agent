import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from google.adk.models.google_llm import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.adk.skills import Skill
from google.adk.tools.base_toolset import BaseToolset
from google.adk.tools.data_agent.credentials import DATA_AGENT_TOKEN_CACHE_KEY
from google.auth.credentials import AnonymousCredentials
from google.genai import types

from cross_business_ontology_agent import app, root_agent
from cross_business_ontology_agent.agents import data_analyst_agent
from cross_business_ontology_agent.agents.data_analyst import ANALYSIS_SKILL, AnalysisTools, build_data_analyst
from cross_business_ontology_agent.prompts import UNAVAILABLE


def test_app():
    assert app.name == "cross_business_ontology_agent"
    assert app.root_agent is root_agent
    assert root_agent.sub_agents == [data_analyst_agent]
    assert not root_agent.tools and not data_analyst_agent.tools
    assert "引越し" in root_agent.instruction and "家電 EC" in root_agent.instruction
    assert any(getattr(plugin, "throw_exception_if_retry_exceeded", None) is False for plugin in app.plugins)


def test_root_input():
    request = LlmRequest(contents=[types.Content(role="user", parts=[types.Part(text="別エージェントの履歴")])])
    content = types.Content(
        role="user",
        parts=[
            types.Part(text="引越しの売上"),
            types.Part.from_function_response(name="ask_data_agent", response={"result": "内部結果"}),
        ],
    )
    root_agent.before_model_callback(callback_context=SimpleNamespace(user_content=content), llm_request=request)
    assert request.contents == [types.Content(role="user", parts=[types.Part(text="引越しの売上")])]


def test_separate_root_turns(monkeypatch):
    seen = []

    async def simulate_answer(self, llm_request, stream=False, **kwargs):
        seen.append([part.text for content in llm_request.contents for part in content.parts])
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="ご案内します")]))

    monkeypatch.setattr(Gemini, "generate_content_async", simulate_answer)

    async def run():
        async with InMemoryRunner(app=app) as runner:
            session = await runner.session_service.create_session(app_name=app.name, user_id="test")
            for text in ("引越しの対応範囲", "家電 EC の対応範囲"):
                question = types.Content(role="user", parts=[types.Part(text=text)])
                async for event in runner.run_async(user_id="test", session_id=session.id, new_message=question):
                    assert event.author == root_agent.name

    asyncio.run(run())
    assert seen == [["引越しの対応範囲"], ["家電 EC の対応範囲"]]


def test_handoff_without_connection(monkeypatch):
    async def simulate_transfer(self, llm_request, stream=False, **kwargs):
        assert llm_request.contents[0].parts[0].text == "引越しと家電 EC の売上を比較して"
        part = types.Part.from_function_call(name="transfer_to_agent", args={"agent_name": "data_analyst"})
        yield LlmResponse(content=types.Content(role="model", parts=[part]))

    monkeypatch.setattr(Gemini, "generate_content_async", simulate_transfer)

    async def run():
        async with InMemoryRunner(app=app) as runner:
            session = await runner.session_service.create_session(app_name=app.name, user_id="test")
            question = types.Content(role="user", parts=[types.Part(text="引越しと家電 EC の売上を比較して")])
            return [
                event async for event in runner.run_async(user_id="test", session_id=session.id, new_message=question)
            ]

    events = asyncio.run(run())
    assert events[-1].author == "data_analyst"
    assert events[-1].content.parts[0].text == UNAVAILABLE


NAME = "projects/example/locations/global/dataAgents/example"


def connection(name=NAME, skill_name=ANALYSIS_SKILL):
    skill = Skill(
        frontmatter={"name": skill_name, "description": "分析用のテスト"},
        instructions="テスト用の指示",
    )
    return AnalysisTools(NAME, name, skill, Mock(spec=BaseToolset))


@pytest.mark.parametrize("name,skill", [(NAME + "-other", ANALYSIS_SKILL), (NAME, "analysis-workflow")])
def test_no_fallback(monkeypatch, name, skill):
    adc = Mock(side_effect=AssertionError("検査前に ADC を取得しています"))
    monkeypatch.setattr("google.auth.default", adc)
    with pytest.raises(ValueError):
        build_data_analyst(connection(name, skill))
    adc.assert_not_called()


def test_tool_filter_and_access(monkeypatch):
    adc = Mock(return_value=(AnonymousCredentials(), None))
    monkeypatch.setattr("google.auth.default", adc)
    agent = build_data_analyst(connection())
    adc.assert_called_once_with(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    tools = asyncio.run(agent.tools[-1].get_tools())
    assert [tool.name for tool in tools] == ["ask_data_agent"]
    skills = asyncio.run(agent.tools[0].get_tools())
    assert {tool.name for tool in skills} == {"list_skills", "load_skill", "load_skill_resource"}
    assert NAME in agent.instruction and NAME not in root_agent.instruction
    assert "jaffle" not in agent.instruction

    def check(name, query, state=None):
        for guard in agent.before_tool_callback:
            result = guard(
                tool=tools[0],
                args={"data_agent_name": name, "query": query},
                tool_context=SimpleNamespace(state=state or {}),
            )
            if result is not None:
                return result
        return None

    assert check(NAME, "売上を比較して") is None
    assert check("other", "売上を比較して")["error"]
    assert check(NAME, "売上を比較して", {DATA_AGENT_TOKEN_CACHE_KEY: "other"})["error"]
    for query in ("", None, "delete FROM t", "DrOp TABLE t", "UPDATE t SET x = 1"):
        assert check(NAME, query)["error"]
