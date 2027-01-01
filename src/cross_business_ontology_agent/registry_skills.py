import os
import re
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from google.adk.skills import Resources, Skill, load_skill_from_markdown
from google.auth.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession

from agent_registry.settings import skill_settings

from .registry_endpoints import read_json


def parse_skill(name: str, archive: bytes) -> Skill:
    with ZipFile(BytesIO(archive)) as bundle:
        paths = bundle.namelist()
        if len(set(paths)) != len(paths) or "SKILL.md" not in paths:
            raise ValueError("Skill の構成が不正です。")
        references = {}
        for path in paths:
            if path == "SKILL.md":
                continue
            if not re.fullmatch(r"references/[\w.-]+\.md", path):
                raise ValueError("許可されていない Skill ファイルです。")
            references[path.removeprefix("references/")] = bundle.read(path).decode()
        try:
            skill = load_skill_from_markdown(
                bundle.read("SKILL.md").decode(), resources=Resources(references=references)
            )
        except ValueError:
            # 外部ライブラリの YAML 解析エラーに本文断片が混ざる可能性があるため固定文言にする。
            raise ValueError("Skill の形式が不正です。") from None
    if skill.name != name or not skill.instructions.strip():
        raise ValueError("Skill の名前または本文が不正です。")
    return skill


def registry_skills(credentials: Credentials) -> list[Skill]:
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    location = os.getenv("SKILL_LOCATION") or "global"
    pins = skill_settings("SKILL_REVISIONS")
    hashes = skill_settings("SKILL_SHA256")
    if not pins or pins.keys() != hashes.keys():
        raise ValueError("Skill の固定版とハッシュの対象が一致しません。")
    parent = f"projects/{project}/locations/{location}/skills"
    if not re.fullmatch(r"projects/[a-z][a-z0-9-]{4,28}[a-z0-9]/locations/[a-z0-9-]+/skills", parent):
        raise ValueError("Skill の取得先が不正です。")

    def fetch(name: str) -> Skill:
        revision = f"{parent}/private-{name}/revisions/{pins[name]}"
        url = f"https://agentregistry.googleapis.com/v1/{revision}"
        with AuthorizedSession(credentials) as session:
            info = read_json(session.get(url, timeout=20, allow_redirects=False))
            scan = info["scanResult"]
            if (
                info["name"] != revision
                or info["state"] != "ACTIVE"
                or scan["scanState"] != "SUCCEEDED"
                or scan.get("findings")
                or info["sha256Hash"] != hashes[name]
            ):
                raise ValueError("Skill の固定版を検証できません。")
            # メディア取得は Registry がダウンロード先にリダイレクトする。
            archive = session.get(url, params={"alt": "media"}, timeout=20)
            archive.raise_for_status()
            if archive.status_code != 200 or sha256(archive.content).hexdigest() != hashes[name]:
                raise ValueError("Skill の内容が一致しません。")
            return parse_skill(name, archive.content)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(fetch, pins))
