CREATE SCHEMA `${PROJECT_ID}.member_platform`
OPTIONS(location='us-central1', description='くらしワークス社の共通会員基盤。加入・退会と事業別IDの紐付け履歴を管理する。業務日の基準は日本時間（Asia/Tokyo）。');

CREATE TABLE `${PROJECT_ID}.member_platform.members` (
  member_id STRING NOT NULL OPTIONS(description='共通会員1人を識別する共通会員ID。'),
  joined_at TIMESTAMP NOT NULL OPTIONS(description='共通会員に加入した日時。'),
  withdrawn_at TIMESTAMP OPTIONS(description='共通会員を退会した日時。NULLは未退会。')
)
OPTIONS(description='共通会員1人につき1行。退会後も会員の記録を保持する。');

CREATE TABLE `${PROJECT_ID}.member_platform.member_links` (
  member_id STRING NOT NULL OPTIONS(description='紐付け先の共通会員ID。members.member_id を参照する。'),
  business STRING NOT NULL OPTIONS(description='事業区分。moving は引越し、appliance は家電EC。'),
  local_id STRING NOT NULL OPTIONS(description='事業別ID。moving は dim_member.household_member_id、appliance は dim_account.customer_id を参照する。'),
  linked_at TIMESTAMP NOT NULL OPTIONS(description='事業別IDと共通会員IDの紐付けが成立した日時。'),
  unlinked_at TIMESTAMP OPTIONS(description='紐付けを解除した日時。NULLは未解除。'),
  unlink_reason STRING OPTIONS(description='解除理由。misdetected は誤紐付けの訂正、withdrawn は退会。NULLは未解除。')
)
OPTIONS(description='共通会員IDと事業別IDの紐付け履歴1件につき1行。解除済みの履歴を含む。');
