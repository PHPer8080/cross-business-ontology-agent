import re
import sys
from dataclasses import dataclass

from knowledge_catalog.api import Catalog
from knowledge_catalog.links import expected_links, missing_links, table_entry


def validate(categories, terms, columns, target):
    for items in (categories, terms):
        ids = [item["id"] for item in items]
        names = [item["displayName"] for item in items]
        if not items or len(set(ids)) != len(ids) or len(set(names)) != len(names):
            sys.exit("定義が空か、ID・表示名が重複しています")
        if not all(isinstance(n, str) and n.strip() == n and n for n in names):
            sys.exit("表示名が不正です")
    identifiers = {term["id"]: term for term in terms}
    groups = {item["id"] for item in categories}
    product = {"moving": "引越し", "ec": "家電EC"}[target]
    for item in categories:
        if not re.fullmatch(rf"{target}-[a-z]+(-[a-z]+)*", item["id"]) or len(item["id"]) > 63:
            sys.exit("カテゴリ ID が不正です")
        if not re.fullmatch(rf"{product}-[^_\s-]+", item["displayName"]):
            sys.exit("カテゴリ表示名が不正です")
    for term in terms:
        if not re.fullmatch("[a-z]+(-[a-z]+)*", term["id"]) or len(term["id"]) > 63:
            sys.exit("用語 ID が不正です")
        if term["category"] not in groups or not term["description"].strip():
            sys.exit("用語の所属または説明が不正です")
        links = term["links"]
        if not isinstance(links, list) or len(links) != len(set(links)):
            sys.exit("リンク先の指定が不正です")
        if "synonymOf" in term:
            other = identifiers.get(term["synonymOf"])
            if not other or "synonymOf" in other or links or other["category"] != term["category"]:
                sys.exit("同義語の参照先が不正です")
        elif not links:
            sys.exit("正式用語のリンク先がありません")
        for field in links:
            table, dot, column = field.partition(".")
            if table not in columns or (dot and column not in columns[table]):
                sys.exit(f"{term['id']} のリンク先が DDL と一致しません")


def missing_resources(api, parent, kind, wanted):
    existing = set()
    for row in api.pages(f"{parent}/{kind}", kind):
        name = row["name"]
        key = name.rsplit("/", 1)[-1]
        if key not in wanted or key in existing or name != f"{parent}/{kind}/{key}":
            sys.exit(f"{kind} に管理外のリソースまたは重複があります")
        if any(row.get(k) != v for k, v in wanted[key].items()):
            sys.exit(f"{kind} の {key} に差異があります")
        existing.add(key)
    return {key: v for key, v in wanted.items() if key not in existing}


@dataclass
class Plan:
    api: Catalog
    root: str
    glossary: str
    categories: dict
    terms: dict
    links: dict

    def inspect(self):
        categories = missing_resources(self.api, self.glossary, "categories", self.categories)
        terms = missing_resources(self.api, self.glossary, "terms", self.terms)
        links = missing_links(self.api, self.root, self.glossary, self.terms.keys() - terms.keys(), self.links)
        return categories, terms, links

    def apply(self, changes):
        for kind, key, items in zip(("categories", "terms"), ("categoryId", "termId"), changes[:2], strict=True):
            for identifier, body in items.items():
                self.api.request(f"{self.glossary}/{kind}", body, **{key: identifier})
            if items and missing_resources(self.api, self.glossary, kind, getattr(self, kind)):
                sys.exit(f"{kind} の反映を確認できません。再検査してください")
        # 用語作成直後はカタログへの反映が遅れることがあるため、リンク作成前に再照合する。
        categories, terms, links = self.inspect()
        if categories or terms:
            sys.exit("カテゴリまたは用語が不足しています")
        for identifier, body in links.items():
            group = "@bigquery" if identifier.startswith("definition-") else "@dataplex"
            path = f"{self.root}/entryGroups/{group}/entryLinks"
            self.api.request(path, body, entryLinkId=identifier)
        if any(self.inspect()):
            sys.exit("配備後の照合が完了していません")


def make_plan(api, root, project, dataset, columns, categories, terms):
    glossary = f"{root}/glossaries/{dataset.replace('_', '-')}"
    for table in columns:
        name = table_entry(root, project, dataset, table)
        entry = api.request(name)
        if entry.get("name") != name or not entry.get("entryType", "").endswith("/entryTypes/bigquery-table"):
            sys.exit(f"{table} のカタログ登録を確認できません")
    parents = {item["id"]: {"parent": glossary, "displayName": item["displayName"]} for item in categories}
    children = {
        item["id"]: {
            "parent": f"{glossary}/categories/{item['category']}",
            "displayName": item["displayName"],
            "description": item["description"],
        }
        for item in terms
    }
    links = expected_links(root, project, dataset, glossary, terms)
    return Plan(api, root, glossary, parents, children, links)
