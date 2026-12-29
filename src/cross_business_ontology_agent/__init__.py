import os
import warnings
from importlib import import_module

# ADK 側が用意している抑止スイッチ (@experimental デコレータが参照する)
os.environ.setdefault("ADK_SUPPRESS_EXPERIMENTAL_FEATURE_WARNINGS", "1")

for category, message in (
    (UserWarning, r"\[EXPERIMENTAL\] feature"),
    (DeprecationWarning, r"BaseAgentConfig is deprecated"),
    (DeprecationWarning, r"GOOGLE_GENAI_USE_VERTEXAI is deprecated"),
):
    warnings.filterwarnings("ignore", message=message, category=category)

__all__ = ["app", "root_agent"]


# 採点用に定数やガードだけを参照するときは、認証や Registry 取得を開始しない。
def __getattr__(name: str):
    if name == "agent" or name in __all__:
        agent = import_module(".agent", __name__)
        return agent if name == "agent" else getattr(agent, name)
    raise AttributeError(name)
