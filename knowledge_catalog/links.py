import hashlib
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


def missing_links(api, root, glossary, terms, links):
    expected = {link_key(body): identifier for identifier, body in links.items()}
    found = {}
    for term in terms:
        entry = term_entry(root, glossary, term)
        for link in api.pages(f"{root}:lookupEntryLinks", "entryLinks", entry=entry):
            kind = link["entryLinkType"].rsplit("/", 1)[-1]
            if kind not in ("definition", "synonym"):
                continue
            key = link_key(link)
            identifier = expected.get(key)
            name = link["name"]
            actual = name.rsplit("/", 1)[-1]
            if not identifier or (actual in links and actual != identifier):
                sys.exit("既存の Entry Link の種別・方向・端点・列に差異があります")
            if identifier in found and found[identifier] != name:
                sys.exit("同一の Entry Link が複数あります")
            found[identifier] = name
    return {key: body for key, body in links.items() if key not in found}
