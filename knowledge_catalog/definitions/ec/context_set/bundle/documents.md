---
type: Knowledge Base Index
title: "家電ECの業務資料"
description: "家電ECの指標に使う集計単位と基準日の一覧。"
tags: [ec-calendar, ec-customer, ec-product, ec-order, ec-purchase, ec-discount, ec-shipment, ec-sales, ec-return]
status: stable
generated:
  by: "process:codex"
  at: "2026-12-27T23:57:41+09:00"
verified:
  - by: "process:codex-source-check"
    at: "2026-12-28T01:42:20+09:00"
sources:
  - id: ddl
    resource: "リポジトリ内の bigquery/definitions/ec/kurashi_works_ec.sql"
    author: "git-author:891939a9d76519c3c93c19b8109b9f6fe999aeab"
    last_modified: "2026-12-26T22:48:03+09:00"
  - id: glossary
    resource: "リポジトリ内の knowledge_catalog/definitions/ec/kurashi_works_ec.json"
    author: "git-author:56900b2de982080db4e1806939426bb7408742ff"
    last_modified: "2026-12-27T22:59:55+09:00"
extra:
  resource:
    parent: agents
---
# 家電ECの業務資料

| 項目 | 内容 |
| --- | --- |
| 家電ECの集計規則（`documents/business-rules`） | 家電ECの注文・出荷・返品を基に、商品別の販売実績と返品率、会員の購入履歴、ゲスト購入比率の集計方法を定める。 |
