import argparse
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from bigquery.table.deploy import project_for

DEFINITIONS_DIR = Path(__file__).parent / "definitions"
LOCATION = "us-central1"


def download(workspace, group):
    subprocess.run(["kcmd", "init", "--entry-group", group, "--format", "okf", "--pull"], cwd=workspace, check=True)
    return Path(workspace) / "bundle"


def pages(bundle, group):
    project, location, name = group.split(".")
    prefix = f"projects/{project}/locations/{location}/entryGroups/{name}/entries/"
    result = {}
    for path in bundle.rglob("*.md"):
        if path == bundle / "index.md":
            continue
        _, header, body = path.read_text(encoding="utf-8").split("---\n", 2)
        meta = yaml.load(header, Loader=yaml.BaseLoader)
        # 再取得時は原稿の相対 ID が x-kcmd の完全なリソース名に変わる。
        parent = meta.get("x-kcmd", {}).get("parentEntry") or meta.get("extra", {}).get("resource", {}).get("parent")
        if parent and not parent.startswith("projects/"):
            parent = prefix + parent
        fields = ("type", "title", "description", "status", "generated", "verified", "sources", "tags")
        result[path.relative_to(bundle)] = (
            {key: meta[key] for key in fields if key in meta},
            parent,
            body.strip(),
        )
    return result


def links(bundle):
    data = yaml.safe_load((bundle / "_links.yaml").read_text(encoding="utf-8"))
    return sorted((link["type"], sorted(link["entries"])) for link in data["links"])


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--target", required=True, choices=("ec", "moving"))
    parser.add_argument("--deploy", action="store_true")
    args = parser.parse_args()
    group = f"{project_for(args.target)}.{LOCATION}.kurashi-works-{args.target}-spoke"
    source = DEFINITIONS_DIR / args.target / "bundle"
    expected, related = pages(source, group), links(source)
    if not expected or not related:
        parser.error("Context Set のページまたは内部リンクがありません")

    with TemporaryDirectory() as workspace:
        bundle = download(workspace, group)
        # 取得済みの同期状態を保ち、原稿にない公開ページやリンクの削除を防ぐ。
        if pages(bundle, group).keys() - expected.keys() or (
            (bundle / "_links.yaml").exists() and any(link not in related for link in links(bundle))
        ):
            parser.error("公開済みのページまたはリンクが定義にありません")
        for path in [*expected, Path("index.md"), Path("_links.yaml")]:
            (bundle / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / path, bundle / path)
        subprocess.run(["kcmd", "push", "--dry-run"], cwd=workspace, check=True)
        if not args.deploy:
            return
        subprocess.run(["kcmd", "push"], cwd=workspace, check=True)

    with TemporaryDirectory() as workspace:
        published = download(workspace, group)
        if pages(published, group) != expected or links(published) != related:
            raise SystemExit("公開後の Context Set と定義が一致しません")
        print("Context Set のページ・内部リンクの照合完了")


if __name__ == "__main__":
    main()
