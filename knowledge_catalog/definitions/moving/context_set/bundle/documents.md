---
type: Knowledge Base Index
title: "引越しの業務資料"
description: "引越しの指標に使う集計単位と基準日の一覧。"
tags: [moving-calendar, moving-household, moving-quote, moving-contract, moving-operations, moving-sales]
status: stable
generated:
  by: "process:codex"
  at: "2026-12-27T23:57:41+09:00"
verified:
  - by: "process:codex-source-check"
    at: "2026-12-28T01:42:20+09:00"
sources:
  - id: ddl
    resource: "リポジトリ内の bigquery/definitions/moving/kurashi_works_moving.sql"
    author: "git-author:891939a9d76519c3c93c19b8109b9f6fe999aeab"
    last_modified: "2026-12-26T22:48:03+09:00"
  - id: glossary
    resource: "リポジトリ内の knowledge_catalog/definitions/moving/kurashi_works_moving.json"
    author: "git-author:56900b2de982080db4e1806939426bb7408742ff"
    last_modified: "2026-12-27T22:59:55+09:00"
extra:
  resource:
    parent: agents
---
# 引越しの業務資料

| 項目 | 内容 |
| --- | --- |
| 引越しの集計規則（`documents/business-rules`） | 引越し事業では、見積・成約・作業・キャンセルの各業務日を区別し、世帯構成、支店別の応援、成約率、付帯率、売上を集計する。 |
