CREATE SCHEMA `${PROJECT_ID}.kurashi_works_moving`
OPTIONS(location='us-central1', description='くらしワークス社の引越し事業の合成データ。見積・成約・作業割当を扱う。業務日は日本時間（Asia/Tokyo）、金額は円。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.dim_date` (
  calendar_date DATE NOT NULL OPTIONS(description='暦日。日本時間の業務日を表す。'),
  year INT64 NOT NULL OPTIONS(description='暦年（西暦）。'),
  month INT64 NOT NULL OPTIONS(description='月（1〜12）。'),
  month_start_date DATE NOT NULL OPTIONS(description='暦日が属する月の初日。'),
  day_of_week INT64 NOT NULL OPTIONS(description='曜日番号（月曜1〜日曜7）。')
)
OPTIONS(description='日本時間の暦日ごとに1行。各業務日を同じ暦で集計する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.dim_household` (
  household_sk INT64 NOT NULL OPTIONS(description='世帯の版を識別する代理キー。'),
  household_id STRING NOT NULL OPTIONS(description='世帯ID。再引越しでも同じ値を使う。'),
  registered_date DATE NOT NULL OPTIONS(description='世帯の登録日。'),
  registered_prefecture STRING NOT NULL OPTIONS(description='登録時の都道府県。引越し先の集計にはfact_contract.destination_prefectureを使う。'),
  valid_from TIMESTAMP NOT NULL OPTIONS(description='版の有効開始日時。この時点を含む。'),
  valid_to TIMESTAMP OPTIONS(description='版の有効終了日時。この時点を含まない。NULLは有効期限なし。')
)
OPTIONS(description='世帯IDと版ごとに1行。世帯数は世帯IDで重複を除く。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.dim_member` (
  member_sk INT64 NOT NULL OPTIONS(description='世帯員を識別する代理キー。'),
  household_member_id STRING NOT NULL OPTIONS(description='世帯員ID。転居後も同じ値を使う。'),
  member_name STRING NOT NULL OPTIONS(description='世帯員の氏名。'),
  birth_year INT64 NOT NULL OPTIONS(description='世帯員の出生年（西暦）。')
)
OPTIONS(description='世帯員IDごとに1行。所属世帯はbridge_household_memberの所属期間で判定する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.dim_plan` (
  plan_sk INT64 NOT NULL OPTIONS(description='プランを識別する代理キー。'),
  plan_code STRING NOT NULL OPTIONS(description='プランコード。Sは単身、Fは家族。'),
  plan_name STRING NOT NULL OPTIONS(description='プラン名。')
)
OPTIONS(description='プランコードごとに1行。最終見積と成約でプランが異なる場合がある。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.dim_branch` (
  branch_sk INT64 NOT NULL OPTIONS(description='支店の版を識別する代理キー。'),
  branch_code STRING NOT NULL OPTIONS(description='支店コード。版をまたいで支店を識別する。'),
  branch_name STRING NOT NULL OPTIONS(description='支店名。'),
  successor_branch_code STRING OPTIONS(description='統合先の支店コード。dim_branch.branch_codeに対応し、NULLは統合先なし。'),
  valid_from TIMESTAMP NOT NULL OPTIONS(description='版の有効開始日時。この時点を含む。'),
  valid_to TIMESTAMP OPTIONS(description='版の有効終了日時。この時点を含まない。NULLは有効期限なし。')
)
OPTIONS(description='支店コードと版ごとに1行。作業実績は担当支店に集計する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.dim_worker` (
  worker_sk INT64 NOT NULL OPTIONS(description='作業員の版を識別する代理キー。'),
  worker_id STRING NOT NULL OPTIONS(description='作業員ID。版をまたいで作業員を識別する。'),
  worker_name STRING NOT NULL OPTIONS(description='作業員の氏名。'),
  home_branch_code STRING NOT NULL OPTIONS(description='所属支店の支店コード。dim_branch.branch_codeに対応する。'),
  affiliation STRING NOT NULL OPTIONS(description='所属区分。internalは自社、partnerは協力会社。'),
  valid_from TIMESTAMP NOT NULL OPTIONS(description='版の有効開始日時。この時点を含む。'),
  valid_to TIMESTAMP OPTIONS(description='版の有効終了日時。この時点を含まない。NULLは有効期限なし。')
)
OPTIONS(description='作業員IDと版ごとに1行。作業員数は作業日の所属区分を確認して作業員IDで数える。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.bridge_household_member` (
  household_id STRING NOT NULL OPTIONS(description='世帯ID。dim_household.household_idに対応する。'),
  household_member_id STRING NOT NULL OPTIONS(description='世帯員ID。dim_member.household_member_idに対応する。'),
  valid_from TIMESTAMP NOT NULL OPTIONS(description='所属開始日時。この時点を含む。'),
  valid_to TIMESTAMP OPTIONS(description='所属終了日時。この時点を含まない。NULLは所属継続中。'),
  relationship_code STRING NOT NULL OPTIONS(description='続柄コード。01は代表者、02は配偶者、03は子、09はその他。')
)
OPTIONS(description='世帯ID・世帯員ID・所属開始日時ごとに1行。同時に所属できる世帯は1つ。転出入の判定には所属期間を使う。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.fact_quote` (
  quote_id STRING NOT NULL OPTIONS(description='見積番号。再見積でも同じ値を使う。'),
  quote_date DATE NOT NULL OPTIONS(description='最終見積の見積日。dim_date.calendar_dateに対応する。'),
  household_sk INT64 NOT NULL OPTIONS(description='見積日時点の世帯。dim_household.household_skに対応する。'),
  plan_sk INT64 NOT NULL OPTIONS(description='最終見積のプラン。dim_plan.plan_skに対応する。'),
  revision_no INT64 NOT NULL OPTIONS(description='最終見積の版番号。'),
  quote_amount_incl_tax NUMERIC NOT NULL OPTIONS(description='最終見積の税込見積金額（円）。')
)
PARTITION BY DATE_TRUNC(quote_date, MONTH)
OPTIONS(description='見積番号ごとに最終版を1行保持する。未成約も含め、成約率は最終見積の見積日とプランで集計する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.fact_contract` (
  contract_id STRING NOT NULL OPTIONS(description='契約番号。作業件数は作業完了の契約番号で数える。'),
  quote_id STRING NOT NULL OPTIONS(description='見積番号。fact_quote.quote_idに対応し、1見積につき最大1契約。'),
  contract_date DATE NOT NULL OPTIONS(description='成約日。成約日時の日本時間の日付。dim_date.calendar_dateに対応する。'),
  work_date DATE NOT NULL OPTIONS(description='作業日。作業完了時は実績日、それ以外は最終予定日。dim_date.calendar_dateに対応する。'),
  contract_household_sk INT64 NOT NULL OPTIONS(description='成約日時点の世帯。dim_household.household_skに対応する。'),
  work_household_sk INT64 NOT NULL OPTIONS(description='作業日時点の世帯。dim_household.household_skに対応する。'),
  user_member_sk INT64 NOT NULL OPTIONS(description='利用者の世帯員。個人契約では契約者、法人契約では転勤する社員。dim_member.member_skに対応する。'),
  plan_sk INT64 NOT NULL OPTIONS(description='成約プラン。dim_plan.plan_skに対応する。'),
  service_branch_sk INT64 NOT NULL OPTIONS(description='作業日時点の担当支店。dim_branch.branch_skに対応する。'),
  contracted_at TIMESTAMP NOT NULL OPTIONS(description='成約日時。成約の前後関係を時刻まで判定する。'),
  contract_type STRING NOT NULL OPTIONS(description='契約区分。individualは個人契約、corporateは法人契約。'),
  contract_status STRING NOT NULL OPTIONS(description='契約状態。contractedは成約済みで作業未完了、completedは作業完了、cancelledはキャンセル。'),
  corporation_name STRING OPTIONS(description='法人名。法人契約で必須、個人契約はNULL。'),
  contractor_name STRING NOT NULL OPTIONS(description='契約者名。'),
  contractor_phone STRING NOT NULL OPTIONS(description='契約者の電話番号。'),
  original_work_date DATE NOT NULL OPTIONS(description='当初の作業予定日。延期前の日付を保持する。dim_date.calendar_dateに対応する。'),
  cancelled_date DATE OPTIONS(description='キャンセル日。dim_date.calendar_dateに対応し、キャンセル以外はNULL。'),
  origin_address STRING NOT NULL OPTIONS(description='引越し元住所。'),
  destination_address STRING NOT NULL OPTIONS(description='引越し先住所。'),
  destination_prefecture STRING NOT NULL OPTIONS(description='引越し先の都道府県。'),
  base_fee_incl_tax NUMERIC NOT NULL OPTIONS(description='税込基本料金（円）。オプション料金を含まない。'),
  option_fee_incl_tax NUMERIC NOT NULL OPTIONS(description='税込オプション料金（円）。付帯なし、または無償付帯のみの場合は0円。'),
  tax_amount NUMERIC NOT NULL OPTIONS(description='税込基本料金と税込オプション料金に含まれる消費税額の合計（円）。'),
  has_option BOOL NOT NULL OPTIONS(description='オプション付帯の有無。無償付帯もTRUE。')
)
PARTITION BY DATE_TRUNC(work_date, MONTH)
CLUSTER BY service_branch_sk
OPTIONS(description='契約番号ごとに1行。成約後のキャンセルを含む。売上は作業完了分の税込基本料金と税込オプション料金を作業日に計上する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_moving.fact_assignment` (
  contract_id STRING NOT NULL OPTIONS(description='契約番号。fact_contract.contract_idに対応する。作業完了した契約には最低1件の割当がある。'),
  worker_sk INT64 NOT NULL OPTIONS(description='作業日時点の作業員。dim_worker.worker_skに対応する。'),
  work_date DATE NOT NULL OPTIONS(description='作業日。fact_contract.work_dateと一致し、dim_date.calendar_dateに対応する。'),
  service_branch_sk INT64 NOT NULL OPTIONS(description='担当支店。fact_contract.service_branch_skと一致し、dim_branch.branch_skに対応する。'),
  home_branch_sk INT64 NOT NULL OPTIONS(description='作業日時点の所属支店。dim_branch.branch_skに対応する。応援時は担当支店と異なる。')
)
PARTITION BY DATE_TRUNC(work_date, MONTH)
CLUSTER BY service_branch_sk
OPTIONS(description='作業完了した契約と作業員の組ごとに1行。協力会社のみの作業を含む。複数人での作業は契約番号の重複を除いて数える。');
