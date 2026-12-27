---
type: Knowledge Base
title: "家電ECの集計規則"
description: "家電ECの注文・出荷・返品を基に、商品別の販売実績と返品率、会員の購入履歴、ゲスト購入比率の集計方法を定める。"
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
    parent: documents
---
# 家電ECの集計規則

業務日は日本時間とし、月別集計には `month_start_date` を使う。以下の比率は分母がゼロの場合、未定義とする。

## アカウントと顧客、商品とサービスの区別

アカウント数は版の重複を除いた `customer_id` の数とする。顧客数は集計基準日時点の最終統合先のIDを重複なく数え、統合先がなければ元のIDを使う。設置とリサイクルは `item_type` が `service` の明細で、`product_sk` は `NULL` となる。サービス分は税抜売上に含め、商品数量と商品カテゴリ別の売上からは除く。

## 商品カテゴリ別の出荷数量と税抜売上

`shipment_date` が対象期間内で `item_type` が `product` の出荷明細を使う。`product_sk` から出荷時点の `category` を取得し、分納分も含めて `shipped_qty` を合計する。返品・交換があっても出荷数量は減らさない。

税抜売上は出荷数量に `unit_price_excl_tax` を掛け、`allocated_discount_excl_tax` と集計基準日時までの `refund_excl_tax` を引く。返金は元の出荷月に反映する。送料は含めず、注文単位の値引きを重ねて引かない。

## 商品別の返品率

商品の版をまたいで `product_id` ごとに集計する。分母は対象期間の出荷数量、分子はその出荷に対する `returned_at` が集計基準日時までの返品数量とする。`return_type` が `refund` の `returned_qty` と返金額を `shipment_line_id` ごとに合計してから出荷明細と照合し、返品のない出荷も残す。

## 会員の初回購入と2回目購入

購入は `order_status` が `completed` の注文を `order_id` ごとに一度数える。注文時の `account_sk` から `customer_id` を取得し、`merged_at` が集計基準日時までの統合を最終統合先までたどる。

顧客ごとに確認できる全履歴を `ordered_at`、`order_id` の昇順に並べ、初回と2回目を決める。初回の `order_date` が対象期間に入る顧客のうち、観測期限までに再購入した割合を2回目購入率とする。一定期間内の再購入を比較する場合は、同じ観測期間を確保できる顧客に限る。履歴開始前の購入は判定できない。

## ゲスト購入比率

対象期間の完了注文のうち、`account_sk` が `NULL` の注文の割合とする。ゲストは顧客数に含めず、連絡先の一致だけで同一人物や後日の会員登録を確定しない。

出典　`kurashi_works_ec.sql`、`kurashi_works_ec.json`
