import os
import re
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from google.adk.skills import Resources, Skill, load_skill_from_markdown
from google.auth.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession


def skill_settings(key: str) -> dict[str, str]:
    items = os.getenv(key, "").split()
    settings = dict(item.split("=") for item in items)
    if len(settings) != len(items) or not all(settings) or not all(settings.values()):
        raise ValueError(f"{key} に重複または空の値があります。")
    return settings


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
        skill = load_skill_from_markdown(bundle.read("SKILL.md").decode(), resources=Resources(references=references))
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
        if not re.fullmatch(r"[a-z][a-z0-9-]{2,62}[a-z0-9]", name) or not re.fullmatch(r"rev-[a-z0-9-]+", pins[name]):
            raise ValueError("Skill 名または版 ID が不正です。")
        revision = f"{parent}/private-{name}/revisions/{pins[name]}"
        url = f"https://agentregistry.googleapis.com/v1/{revision}"
        with AuthorizedSession(credentials) as session:
            response = session.get(url, timeout=20, allow_redirects=False)
            response.raise_for_status()
            info = response.json()
            scan = info["scanResult"]
            if (
                response.status_code != 200
                or info["name"] != revision
                or info["state"] != "ACTIVE"
                or scan["scanState"] != "SUCCEEDED"
                or scan.get("findings")
                or info["sha256Hash"] != hashes[name]
            ):
                raise ValueError("Skill の固定版を検証できません。")
            # メディア取得は Registry がダウンロード先にリダイレクトする。
            archive = session.get(url, params={"alt": "media"}, timeout=20)
            archive.raise_for_status()
            if sha256(archive.content).hexdigest() != hashes[name]:
                raise ValueError("Skill の内容が一致しません。")
            return parse_skill(name, archive.content)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(fetch, pins))
