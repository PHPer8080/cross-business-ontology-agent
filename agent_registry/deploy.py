import argparse
import asyncio
import base64
import os
import re
import subprocess
import sys
import time
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from zipfile import BadZipFile, ZipFile

import google.auth
import requests
from google.adk.integrations.skill_registry import GCPSkillRegistry
from google.adk.skills import Resources, load_skill_from_markdown
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from requests.exceptions import RequestException

from bigquery.deploy import project_for
from knowledge_catalog.deploy import check_dataset, definition_for, read_json

SKILL = "kurashi-works-analysis"
RESOURCE = f"private-{SKILL}"
LOCATIONS = ("global", "us", "eu")
URL = "https://agentregistry.googleapis.com"
HASHES = {
    "SKILL.md": "86a7f95c41baf3afcd40dc8dd2c4410694ac3388c80ee1ffa51098298f7e6e9a",
    "references/checklist.md": "4bb9600890377f5226309a346414081e21416d044ba05ef5aaed6949ff99b286",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_payload(raw):
    require(0 < len(raw) <= 1_000_000, "ZIP サイズが範囲外です")
    with ZipFile(BytesIO(raw)) as archive:
        require(sorted(archive.namelist()) == sorted(HASHES), "ZIP の構成が異なります")
        files = {}
        for path, expected in HASHES.items():
            entry = archive.getinfo(path)
            require(entry.file_size <= 1_000_000 and entry.external_attr >> 28 in (0, 8), "不正な ZIP エントリです")
            data = archive.read(entry)
            require(sha256(data).hexdigest() == expected, f"{path} の内容が異なります")
            files[path] = data.decode("utf-8")
    skill = load_skill_from_markdown(
        files["SKILL.md"], resources=Resources(references={"checklist.md": files["references/checklist.md"]})
    )
    require(skill.name == SKILL, "Skill 名が異なります")
    return skill


def registry_request(session, path, *, body=None, media=False):
    response = session.request("POST" if body else "GET", URL + path, json=body, timeout=60, allow_redirects=False)
    if media and response.status_code in (302, 303, 307, 308):
        # 署名付き URL に Registry の認証ヘッダーや課金先を転送しない。
        redirect = response.headers["Location"]
        parts = urlsplit(redirect)
        host = parts.hostname or ""
        require(
            parts.scheme == "https" and (host == "storage.googleapis.com" or host.endswith(".storage.googleapis.com")),
            "ダウンロード先が想定外です",
        )
        response = requests.get(redirect, timeout=60, allow_redirects=False)
    require(
        200 <= response.status_code < 300, f"Agent Registry HTTP {response.status_code}。権限と対象を確認してください"
    )
    if media:
        return response.content
    result = response.json()
    require(isinstance(result, dict), "Registry 応答が不正です")
    return result


def find_skill(session, parent, name):
    # 一覧の取得失敗や部分応答を未登録と取り違えない。
    page = ""
    seen = set()
    while True:
        query = urlencode({"pageToken": page}) if page else ""
        info = registry_request(session, f"/v1/{parent}/skills" + ("?" + query if query else ""))
        require(not info.get("unreachable"), "一覧に取得不能な場所があります")
        for row in info.get("skills", []):
            if row["name"].endswith("/" + RESOURCE):
                require(row["name"] == name, "登録先のプロジェクトまたは場所が異なります")
                return True
        page = info.get("nextPageToken")
        if not page:
            return False
        require(page not in seen, "ページの繰り返しを検出しました")
        seen.add(page)


def create_skill(session, parent, raw, skill):
    body = {
        "displayName": SKILL,
        "description": skill.description,
        "type": "SIMPLE",
        "targetState": "TARGET_STATE_ACTIVE",
        "scanningConfig": {"policy": "ENABLED_BLOCKING"},
        "initialRevision": {"archiveUploadSource": {"archiveContent": base64.b64encode(raw).decode("ascii")}},
    }
    operation = registry_request(session, f"/v1/{parent}/skills?skillId={SKILL}", body=body)
    end = time.monotonic() + 300
    while not operation.get("done"):
        require(time.monotonic() < end, "作成処理中です。再作成せず照合してください")
        path = operation["name"]
        require(re.fullmatch(re.escape(parent) + "/operations/[A-Za-z0-9._~-]+", path), "作成処理の場所が異なります")
        time.sleep(4)
        operation = registry_request(session, "/v1/" + path)
    require(not operation.get("error"), "Skill の作成処理が失敗しました")
    require(operation["response"]["name"] == parent + "/skills/" + RESOURCE, "作成先が異なります")


def active_revision(session, name):
    end = time.monotonic() + 300
    while True:
        info = registry_request(session, "/v1/" + name)
        require(
            info["name"] == name and info.get("targetState") == "TARGET_STATE_ACTIVE",
            "対象または有効化設定が異なります",
        )
        require(info.get("scanningConfig", {}).get("policy") == "ENABLED_BLOCKING", "スキャン設定が異なります")
        rev = info.get("defaultRevision", "")
        require(re.fullmatch(re.escape(name) + "/revisions/[A-Za-z0-9._~-]+", rev), "既定版の参照先が異なります")
        detail = registry_request(session, "/v1/" + rev)
        require(detail["name"] == rev, "版が一致しません")
        scan = detail.get("scanResult", {})
        require(
            not scan.get("findings") and scan.get("scanState") not in {"FAILED", "DISABLED", "UNSUPPORTED_FORMAT"},
            "スキャン不合格。取得を中止します",
        )
        if info.get("state") == "STATE_ACTIVE" and detail["state"] == "ACTIVE" and scan.get("scanState") == "SUCCEEDED":
            return rev
        require(
            time.monotonic() < end and detail["state"] != "FAILED",
            "有効化を確認できません。時間を置いて照合してください",
        )
        time.sleep(5)


def deploy(session, project, number, location, raw=None):
    parent = f"projects/{number}/locations/{location}"
    name = f"{parent}/skills/{RESOURCE}"
    if not find_skill(session, parent, name):
        require(raw is not None, "対象の Skill は未登録です")
        skill = verify_payload(raw)
        print(f"{location} / {SKILL} を新規登録します", flush=True)
        create_skill(session, parent, raw, skill)
    else:
        print("既存登録を変更せず照合します", flush=True)
    revision = active_revision(session, name)
    raw_download = registry_request(session, f"/download/v1/{revision}?alt=media", media=True)
    expected = verify_payload(raw_download)
    print("Registry 再取得一致", RESOURCE, revision.split("/")[-1], "本文 1 件・参照資料 1 件", flush=True)
    client = GCPSkillRegistry(project_id=project, location=location, credentials=session.credentials)
    try:
        actual = asyncio.run(client.get_skill(name=RESOURCE))
    except RuntimeError as exc:
        status = re.search(r"status (\d{3})", str(exc))
        reason = f"HTTP {status[1]}" if status else "接続エラー"
        raise ValueError(f"ADK の再取得に失敗しました（{reason}）") from None
    require(
        actual.frontmatter == expected.frontmatter
        and actual.instructions == expected.instructions
        and actual.resources == expected.resources,
        "ADK 取得内容の不一致",
    )
    require(active_revision(session, name) == revision, "照合中に既定版が変化しました")
    print("ADK 再取得一致", actual.name, "本文 1 件・参照資料 1 件")
    for path, digest in HASHES.items():
        print(path, digest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--location", default=os.getenv("SKILL_LOCATION"))
    parser.add_argument("--deploy", type=Path, metavar="ZIP")
    args = parser.parse_args()
    if not args.location:
        args.location = input("ハブの Skill 配置先 (global / us / eu) > ").strip()
    require(args.location in LOCATIONS, "配置先は global / us / eu から選択してください")
    raw = None
    if args.deploy:
        require(not args.deploy.is_symlink(), "ZIP のシンボリックリンクは使用できません")
        path = args.deploy.resolve()
        require(
            not path.is_relative_to(Path(__file__).resolve().parents[1]) and path.name == f"{SKILL}.zip",
            "リポジトリ外の指定 ZIP が必要です",
        )
        require(path.is_file() and path.stat().st_size <= 1_000_000, "ZIP を確認できません")
        raw = path.read_bytes()
        require(
            sha256(raw).hexdigest() == "b6e91ded4a14572eae40a55ad88d4d50ea57829ec82b3258f5be5480720dd029",
            "配備 ZIP のハッシュが一致しません",
        )
        verify_payload(raw)
    if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
        os.environ["GOOGLE_CLOUD_PROJECT"] = input("ハブのプロジェクト ID > ").strip()
    project = project_for("hub")
    info = read_json(["gcloud", "projects", "describe", project, "--format=json(projectId,projectNumber)"])
    number = str(info["projectNumber"])
    require(info["projectId"] == project and number.isdigit(), "プロジェクトの照合に失敗しました")
    dataset, columns, _ = definition_for("hub")
    check_dataset(project, dataset, set(columns))
    print("ハブのプロジェクト・データセット・全表一致", flush=True)
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    with AuthorizedSession(credentials) as session:
        deploy(session, project, number, args.location, raw)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, BadZipFile) as error:
        sys.exit(str(error))
    except (GoogleAuthError, RequestException, subprocess.CalledProcessError, OSError, KeyError) as error:
        sys.exit(f"接続・取得失敗 ({type(error).__name__})。再実行時は先に登録状態を照合してください")
