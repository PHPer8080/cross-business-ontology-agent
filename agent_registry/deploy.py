import argparse
import json
import os
import re
import subprocess
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

from google.adk.skills import load_skill_from_markdown

SKILL_DIR = Path(__file__).with_name("definitions")


def build_archive(name):
    if not re.fullmatch("[a-z][a-z0-9-]{2,62}[a-z0-9]", name):
        raise ValueError("Skill 名が不正です")
    root = SKILL_DIR / name
    refs = root / "references"
    if root.is_symlink() or refs.is_symlink():
        raise ValueError("Skill のリンクは使用できません")
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for path in [root / "SKILL.md", *sorted(refs.glob("*.md"))]:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Skill 原稿が不正です: {path}")
            # 登録済みの ZIP と同じ順序・固定日時で作り、sha256Hash で再利用を判定する。
            archive.writestr(ZipInfo(path.relative_to(root).as_posix()), path.read_bytes())
    return output.getvalue()


def gcloud(*args):
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    location = os.getenv("SKILL_LOCATION") or "global"
    cmd = ["gcloud", "agent-registry", "skills", *args]
    cmd.extend([f"--project={project}", f"--location={location}", "--format=json"])
    return json.loads(subprocess.check_output(cmd, text=True))


def deploy(name, pinned, update):
    raw = build_archive(name)
    if len(raw) > 1_000_000:
        raise ValueError("Skill の ZIP が 1 MB を超えています")
    with ZipFile(BytesIO(raw)) as archive:
        skill = load_skill_from_markdown(archive.read("SKILL.md").decode())
    if skill.name != name:
        raise ValueError("ディレクトリ名と Skill 名が異なります")

    if not pinned and not update:
        args = [
            "create",
            name,
            f"--description={skill.description}",
            "--target-state=active",
            "--scanning-policy=enabled-blocking",
        ]
        field = "defaultRevision"
    else:
        resource = f"private-{name}"
        info = gcloud("describe", resource)
        if not pinned or info["defaultRevision"] != f"{info['name']}/revisions/{pinned}":
            raise ValueError("既定版が固定版と異なります")
        if info["state"] != "STATE_ACTIVE" or info["scanningConfig"]["policy"] != "ENABLED_BLOCKING":
            raise ValueError("Skill の状態またはスキャン設定が不正です")
        digest = sha256(raw).hexdigest()
        for rev in gcloud("revisions", "list", f"--skill={resource}"):
            if rev["sha256Hash"] == digest:
                scan = rev["scanResult"]
                if rev["state"] != "ACTIVE" or scan["scanState"] != "SUCCEEDED" or scan.get("findings"):
                    raise ValueError("版のスキャン成功を確認できません")
                return rev["name"]
        if not update:
            raise ValueError("新版の作成には --update を指定してください")
        # CLI では版 ID が必須。同じ ZIP の再送で版を増やさない。
        args = ["revisions", "create", f"rev-{digest[:32]}", f"--skill={resource}"]
        field = "name"

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{name}.zip"
        path.write_bytes(raw)
        return gcloud(*args, f"--payload={path}")[field]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="+")
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args()
    pins = dict(item.split("=", 1) for item in os.getenv("SKILL_REVISIONS", "").split())
    for name in args.names:
        print(name, deploy(name, pins.get(name), args.update).rsplit("/", 1)[-1])


if __name__ == "__main__":
    main()
