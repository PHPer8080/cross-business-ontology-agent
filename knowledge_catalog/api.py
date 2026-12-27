import json
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize_resource(row, project, number):
    # 事前に照合したプロジェクトだけを正規化し、BigQuery のエントリ ID 内の文字列は保持する。
    for key in ("name", "parent"):
        if key in row:
            row[key] = row[key].replace(f"projects/{project}/locations/", f"projects/{number}/locations/")
    for ref in row.get("entryReferences", []):
        normalize_resource(ref, project, number)


class Catalog:
    def __init__(self, project, number):
        self.project = project
        self.number = number
        # CLI と同じアカウントを使い、トークンを引数やログに残さない。
        result = subprocess.run(["gcloud", "auth", "print-access-token"], capture_output=True, text=True, check=True)
        self.token = result.stdout.strip()
        self.client = build_opener(NoRedirect)

    def request(self, path, body=None, **params):
        url = f"https://dataplex.googleapis.com/v1/{path}"
        if params:
            url += "?" + urlencode(params)
        request = Request(
            url,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with self.client.open(request, timeout=30) as response:
                data = json.load(response)
        except HTTPError as error:
            sys.exit(f"Knowledge Catalog API が失敗しました（HTTP {error.code}）")
        except (URLError, TimeoutError):
            sys.exit("Knowledge Catalog API に接続できません")
        if not isinstance(data, dict) or "error" in data:
            sys.exit("Knowledge Catalog API の応答が不正です")
        normalize_resource(data, self.project, self.number)
        for key in ("categories", "terms", "entryLinks"):
            for row in data.get(key, []):
                normalize_resource(row, self.project, self.number)
        return data

    def pages(self, path, field, **params):
        seen = set()
        while True:
            data = self.request(path, **params)
            rows = data.get(field, [])
            if (
                data.pop("unreachableLocations", None)
                or not isinstance(rows, list)
                or data.keys() - {field, "nextPageToken"}
            ):
                sys.exit("一覧の形式が不正です")
            yield from rows
            token = data.get("nextPageToken")
            if not token:
                return
            if not isinstance(token, str) or token in seen:
                sys.exit("ページ情報が不正です")
            seen.add(token)
            params["pageToken"] = token
