# Usage: GOOGLE_CLOUD_PROJECT=<project_id> python data_agents/deploy.py [<group>/<name>[.json] ...]
# <group> は business または operations。ファイル名を Data Agent ID に使い、参照先のデータセットは JSON で指定する。

import logging
import os
import sys
from pathlib import Path
from string import Template

import google.auth
from google.api_core import exceptions
from google.cloud import geminidataanalytics
from google.protobuf import field_mask_pb2

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

DEFINITIONS_DIR = Path(__file__).parent / "definitions"
DEFAULT_GROUP = "business"
GROUPS = ("business", "operations")
# Conversational Analytics の Data Agent は global のみ対応 (他リージョンは 403)
LOCATION = "global"
UPDATE_MASK_PATHS = ["display_name", "description", "data_analytics_agent"]


def agent_id(definition: Path) -> str:
    return definition.stem


def upsert(
    client: geminidataanalytics.DataAgentServiceClient,
    definition: Path,
    project_id: str,
) -> str:
    body_json = Template(definition.read_text(encoding="utf-8")).substitute(
        GOOGLE_CLOUD_PROJECT=project_id,
        AGENT_ANALYTICS_TABLE=os.environ.get("AGENT_ANALYTICS_TABLE", "agent_events"),
        **{
            key: os.environ[key]
            for key in ("EC_PROJECT_ID", "MOVING_PROJECT_ID", "AGENT_ANALYTICS_DATASET")
            if key in os.environ
        },
    )
    data_agent = geminidataanalytics.DataAgent.from_json(body_json)

    parent = f"projects/{project_id}/locations/{LOCATION}"
    name = f"{parent}/dataAgents/{agent_id(definition)}"
    try:
        client.get_data_agent(name=name)
    except exceptions.NotFound:
        logger.info("作成: %s", name)
        result = client.create_data_agent_sync(parent=parent, data_agent_id=agent_id(definition), data_agent=data_agent)
    else:
        logger.info("更新: %s", name)
        data_agent.name = name
        result = client.update_data_agent_sync(
            data_agent=data_agent,
            update_mask=field_mask_pb2.FieldMask(paths=UPDATE_MASK_PATHS),
        )
    return result.name


def resolve_definitions(names: list[str]) -> list[Path]:
    if not names:
        default_dir = DEFINITIONS_DIR / DEFAULT_GROUP
        if default_dir.is_symlink() or not default_dir.is_dir():
            logger.error("定義ディレクトリが不正です: %s", default_dir)
            sys.exit(1)
        names = [f"{DEFAULT_GROUP}/{path.name}" for path in sorted(default_dir.glob("*.json"))]
    definitions = []
    seen_ids = set()
    allowed = " または ".join(f"{group}/<name>" for group in GROUPS)
    for name in names:
        parsed = Path(name)
        group = parsed.parent.as_posix()
        directory = DEFINITIONS_DIR / group
        path = directory / f"{parsed.stem}.json"
        if (
            group not in GROUPS
            or name != f"{group}/{parsed.name}"
            or parsed.suffix not in ("", ".json")
            or path.name.lower().startswith(("credentials", "service-account", "."))
            or directory.is_symlink()
            or not directory.is_dir()
            or path.is_symlink()
            or not path.is_file()
            or path.name not in {entry.name for entry in directory.iterdir()}
        ):
            logger.error("定義ファイルが見つかりません（%s を指定）: %s", allowed, name)
            sys.exit(1)
        identifier = agent_id(path)
        if identifier in seen_ids:
            logger.error("Data Agent ID が重複しています: %s (%s)", identifier, name)
            sys.exit(1)
        seen_ids.add(identifier)
        definitions.append(path)
    return definitions


def main() -> None:
    credentials, adc_project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT") or adc_project
    if not project_id:
        logger.error("GCP project ID を解決できません。GOOGLE_CLOUD_PROJECT または ADC を確認してください")
        sys.exit(1)

    definitions = resolve_definitions(sys.argv[1:])
    if not definitions:
        logger.error("定義ファイルがありません: %s", DEFINITIONS_DIR / DEFAULT_GROUP)
        sys.exit(1)

    client = geminidataanalytics.DataAgentServiceClient(credentials=credentials)
    for definition in definitions:
        logger.info("デプロイ中: %s", definition.name)
        logger.info("完了: %s", upsert(client, definition, project_id))


if __name__ == "__main__":
    main()
