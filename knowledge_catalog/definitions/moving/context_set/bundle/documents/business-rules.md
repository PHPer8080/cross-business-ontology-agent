---
type: Knowledge Base
title: "引越しの集計規則"
description: "引越し事業では、見積・成約・作業・キャンセルの各業務日を区別し、世帯構成、支店別の応援、成約率、付帯率、売上を集計する。"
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
    parent: documents
---
# 引越しの集計規則

業務日は日本時間、金額は円。各割合は分母がゼロの場合、算出しない。

## 世帯・世帯員と契約

`fact_contract` の `contract_household_sk` で成約時、`work_household_sk` で作業時の世帯の版を参照する。世帯数は版や再引越しをまたいで `household_id` の重複を除く。成約時の世帯員は `contracted_at` が所属開始以上、終了未満の人で、終了が空なら所属継続中。利用者は `user_member_sk` で確認し、世帯の代表者と区別する。

## 支店別の作業実績と応援

`fact_assignment` は完了契約と作業員の組ごとに記録される。作業件数は `work_date`・担当支店ごとに `contract_id` の重複を除き、協力会社だけの作業も含める。

`home_branch_sk` と `service_branch_sk` からそれぞれ `dim_branch.branch_code` を取得し、異なる場合は所属支店を応援元、担当支店を応援先とする。自社の応援人数は `worker_sk` で作業日時点の `affiliation` が `internal` の人に絞り、作業日・応援元・応援先ごとに `worker_id` の重複を除く。複数支店をまとめる際は重複を除き直す。割当実績から未割当の人員や余力は分からない。

## 作業割当と売上の重複防止

作業完了分の `base_fee_incl_tax` と `option_fee_incl_tax` の合計を、作業日に担当支店へ `contract_id` ごとに一度だけ計上する。`fact_assignment` を結合すると共同作業の契約が作業員ごとに繰り返されるため、割当行ごとに料金を加算しない。

## 単身プランの提示価格と成約率

`fact_quote` の最終見積日 `quote_date` で期間を絞り、見積の `plan_sk` が示す `plan_code` が `S` の見積を対象とする。`quote_amount_incl_tax` 別に、契約がある `quote_id` 数を未成約を含む全見積番号数で割る。成約時のプラン変更や成約後のキャンセルも成約に含める。

## キャンセルの発生と成約後の追跡

発生件数は `cancelled_date` で期間を絞って数える。成約後キャンセル率は `contract_date` が同じ対象期間にある全契約のうち、`contract_status` が `cancelled` の割合。分母には作業未完了の契約も含むため、今後のキャンセルで値が変わり得る。

## オプション付帯率

`fact_contract` で `contract_status` が `completed` の契約を対象に、同じ作業期間・担当支店の作業件数を分母とする。付帯率の分子は無償を含む `has_option` が真の件数、有償付帯率の分子は `option_fee_incl_tax` が正の件数とする。

出典　`kurashi_works_moving.sql`、`kurashi_works_moving.json`
