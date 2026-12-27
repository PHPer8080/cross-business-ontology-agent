import hashlib
import re
import sys

TYPE_ROOT = "projects/dataplex-types/locations/global/entryLinkTypes/"


def term_entry(root, glossary, term):
    return f"{root}/entryGroups/@dataplex/entries/{glossary}/terms/{term}"


def table_entry(root, project, dataset, table):
    group = f"{root}/entryGroups/@bigquery"
    return f"{group}/entries/bigquery.googleapis.com/projects/{project}/datasets/{dataset}/tables/{table}"


def link_key(link):
    refs = link.get("entryReferences", [])
    if len(refs) != 2:
        sys.exit("Entry Link の端点数が不正です")
    ends = sorted((ref.get("type", "UNSPECIFIED"), ref.get("name", ""), ref.get("path", "")) for ref in refs)
    return link["entryLinkType"], tuple(ends)


def expected_links(root, project, dataset, glossary, terms):
    links = {}
    for term in terms:
        name = term_entry(root, glossary, term["id"])
        if "synonymOf" in term:
            other = term_entry(root, glossary, term["synonymOf"])
            refs = [{"name": n, "type": "UNSPECIFIED"} for n in sorted([name, other])]
            add_link(links, "synonym", refs)
        for field in term["links"]:
            table, _, column = field.partition(".")
            source = {"name": table_entry(root, project, dataset, table), "type": "SOURCE"}
            if column:
                source["path"] = f"Schema.{column}"
            add_link(links, "definition", [source, {"name": name, "type": "TARGET"}])
    return links


def add_link(links, kind, refs):
    body = {"entryLinkType": TYPE_ROOT + kind, "entryReferences": refs}
    key = link_key(body)
    digest = hashlib.sha256(repr(key).encode()).hexdigest()[:24]
    identifier = f"{kind}-{digest}"
    if identifier in links:
        sys.exit("Entry Link ID が重複しています")
    links[identifier] = body


def verified_type(api, name, kind, aliases):
    official = TYPE_ROOT + kind
    if name == official or name in aliases:
        return official
    if not re.fullmatch(rf"projects/[0-9]+/locations/global/entryLinkTypes/{kind}", name):
        sys.exit("Entry Link の種別の配置先が異なります")
    # 同名の独自種別を許可しないよう、システム種別の API 応答で番号を照合する。
    resource = api.request(official)
    if resource.get("name") != name:
        uid = resource.get("uid")
        if resource.get("name") != official or not isinstance(uid, str) or not uid.strip():
            sys.exit("Entry Link のシステム種別を確認できません")
        candidate = api.request(name)
        if candidate.get("name") not in (name, official) or candidate.get("uid") != uid:
            sys.exit("Entry Link のシステム種別の UID が異なります")
    aliases.add(name)
    return official


def missing_links(api, root, glossary, terms, links):
    expected = {link_key(body): identifier for identifier, body in links.items()}
    found = {}
    aliases = set()
    for term in terms:
        entry = term_entry(root, glossary, term)
        for link in api.pages(f"{root}:lookupEntryLinks", "entryLinks", entry=entry):
            kind = link["entryLinkType"].rsplit("/", 1)[-1]
            if kind not in ("definition", "synonym"):
                continue
            canonical = verified_type(api, link["entryLinkType"], kind, aliases)
            key = link_key({**link, "entryLinkType": canonical})
            identifier = expected.get(key)
            name = link["name"]
            actual = name.rsplit("/", 1)[-1]
            if actual in links and actual != identifier:
                wanted_type, wanted_refs = link_key(links[actual])
                if wanted_type != canonical:
                    sys.exit("既存の Entry Link の種別が異なります")
                if sorted(ref[1] for ref in wanted_refs) != sorted(ref[1] for ref in key[1]):
                    sys.exit("既存の Entry Link の端点が異なります")
                if [ref[:2] for ref in wanted_refs] != [ref[:2] for ref in key[1]]:
                    sys.exit("既存の Entry Link の方向が異なります")
                sys.exit("既存の Entry Link の列パスが異なります")
            if not identifier:
                sys.exit("対象用語に定義外の Entry Link があります")
            if identifier in found and found[identifier] != name:
                sys.exit("同一の Entry Link が複数あります")
            found[identifier] = name
    return {key: body for key, body in links.items() if key not in found}
