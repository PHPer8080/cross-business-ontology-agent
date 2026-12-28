CREATE SCHEMA `${PROJECT_ID}.kurashi_works_ec`
OPTIONS(location='us-central1', description='くらしワークス社の家電EC事業の合成データ。注文・注文明細・出荷明細・返品明細を扱う。業務日は日本時間（Asia/Tokyo）、金額は税抜の円。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.dim_date` (
  calendar_date DATE NOT NULL OPTIONS(description='暦日。日本時間の業務日を表す。'),
  year INT64 NOT NULL OPTIONS(description='暦年（西暦）。'),
  month INT64 NOT NULL OPTIONS(description='月（1〜12）。'),
  month_start_date DATE NOT NULL OPTIONS(description='暦日が属する月の初日。'),
  day_of_week INT64 NOT NULL OPTIONS(description='曜日番号（月曜1〜日曜7）。')
)
OPTIONS(description='日本時間の暦日ごとに1行。各業務日を同じ暦で集計する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.dim_account` (
  account_sk INT64 NOT NULL OPTIONS(description='顧客アカウントの版を識別する代理キー。'),
  customer_id STRING NOT NULL OPTIONS(description='顧客アカウントID。統合元も保持する。'),
  registered_at TIMESTAMP NOT NULL OPTIONS(description='顧客アカウントの登録日時。'),
  account_name STRING NOT NULL OPTIONS(description='顧客アカウントの氏名。'),
  phone STRING NOT NULL OPTIONS(description='顧客アカウントの電話番号。'),
  email STRING NOT NULL OPTIONS(description='顧客アカウントのメールアドレス。'),
  address STRING NOT NULL OPTIONS(description='顧客アカウントの登録住所。'),
  valid_from TIMESTAMP NOT NULL OPTIONS(description='版の有効開始日時。この時点を含む。'),
  valid_to TIMESTAMP OPTIONS(description='版の有効終了日時。この時点を含まない。NULLは有効期限なし。')
)
OPTIONS(description='顧客アカウントIDと版ごとに1行。顧客数はbridge_account_mergeで統合先を最後まで辿って集計する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.dim_product` (
  product_sk INT64 NOT NULL OPTIONS(description='商品の版を識別する代理キー。'),
  product_id STRING NOT NULL OPTIONS(description='商品ID。版をまたいで商品を識別する。'),
  product_name STRING NOT NULL OPTIONS(description='商品名。'),
  category STRING NOT NULL OPTIONS(description='商品カテゴリ。'),
  brand STRING NOT NULL OPTIONS(description='ブランド名。'),
  valid_from TIMESTAMP NOT NULL OPTIONS(description='版の有効開始日時。この時点を含む。'),
  valid_to TIMESTAMP OPTIONS(description='版の有効終了日時。この時点を含まない。NULLは有効期限なし。')
)
OPTIONS(description='商品IDと版ごとに1行。商品カテゴリ別の売上は出荷時点の版で集計する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.dim_coupon` (
  coupon_sk INT64 NOT NULL OPTIONS(description='クーポンを識別する代理キー。'),
  coupon_code STRING NOT NULL OPTIONS(description='クーポンコード。'),
  campaign_name STRING NOT NULL OPTIONS(description='キャンペーン名。'),
  start_date DATE NOT NULL OPTIONS(description='クーポンの利用開始日（日本時間）。'),
  end_date DATE NOT NULL OPTIONS(description='クーポンの利用終了日（日本時間）。')
)
OPTIONS(description='クーポンコードごとに1行。クーポン値引き額は注文単位で保持する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.bridge_account_merge` (
  merged_from_id STRING NOT NULL OPTIONS(description='統合元の顧客アカウントID。dim_account.customer_idに対応する。'),
  merged_to_id STRING NOT NULL OPTIONS(description='統合先の顧客アカウントID。dim_account.customer_idに対応する。'),
  merged_at TIMESTAMP NOT NULL OPTIONS(description='顧客アカウントの統合日時。')
)
OPTIONS(description='統合元の顧客アカウントIDごとに1行。集計基準日時までの統合を最後まで辿る。過去の注文は統合元に残る。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.fact_order` (
  order_id STRING NOT NULL OPTIONS(description='注文ID。分納でも同じ値を使う。'),
  order_date DATE NOT NULL OPTIONS(description='注文日。注文日時の日本時間の日付。dim_date.calendar_dateに対応する。'),
  account_sk INT64 OPTIONS(description='注文日時点の顧客アカウント。dim_account.account_skに対応し、ゲスト購入はNULL。'),
  coupon_sk INT64 OPTIONS(description='利用クーポン。dim_coupon.coupon_skに対応し、未使用はNULL。'),
  ordered_at TIMESTAMP NOT NULL OPTIONS(description='注文日時。初回注文の判定には注文日時、注文IDの順を使う。'),
  order_status STRING NOT NULL OPTIONS(description='注文状態。completedは全量出荷済みの完了注文、cancelledは出荷のないキャンセル注文。'),
  guest_email STRING OPTIONS(description='ゲスト購入のメールアドレス。会員注文はNULL。'),
  shipping_fee_excl_tax NUMERIC NOT NULL OPTIONS(description='税抜送料（円）。売上に含めない。'),
  coupon_discount_excl_tax NUMERIC NOT NULL OPTIONS(description='注文単位の税抜クーポン値引き額（円）。未使用は0円。'),
  point_discount_excl_tax NUMERIC NOT NULL OPTIONS(description='注文単位の税抜ポイント値引き額（円）。未使用は0円。')
)
PARTITION BY DATE_TRUNC(order_date, MONTH)
CLUSTER BY account_sk
OPTIONS(description='注文IDごとに1行。ゲスト購入とキャンセルを含む。購入の判定には注文日を使い、送料と値引きは注文ごとに1回だけ集計する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.fact_order_line` (
  order_id STRING NOT NULL OPTIONS(description='注文ID。fact_order.order_idに対応する。'),
  line_no INT64 NOT NULL OPTIONS(description='注文明細番号。注文内で一意。'),
  order_date DATE NOT NULL OPTIONS(description='注文日。fact_order.order_dateと一致し、dim_date.calendar_dateに対応する。'),
  account_sk INT64 OPTIONS(description='注文日時点の顧客アカウント。dim_account.account_skに対応し、ゲスト購入はNULL。'),
  product_sk INT64 OPTIONS(description='注文日時点の商品。dim_product.product_skに対応し、サービスはNULL。'),
  item_type STRING NOT NULL OPTIONS(description='注文明細区分。productは商品、serviceはサービス。'),
  service_code STRING OPTIONS(description='サービスコード。INSTALLは設置、RECYCLEはリサイクル。商品はNULL。'),
  ordered_qty INT64 NOT NULL OPTIONS(description='注文数量。完了注文では分納を含む出荷数量の合計に一致する。'),
  unit_price_excl_tax NUMERIC NOT NULL OPTIONS(description='値引き前の税抜単価（円）。')
)
PARTITION BY DATE_TRUNC(order_date, MONTH)
CLUSTER BY order_id
OPTIONS(description='注文IDと注文明細番号の組ごとに1行。キャンセルを含む。注文数量の検算に使い、売上は出荷明細で集計する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.fact_shipment_line` (
  shipment_line_id STRING NOT NULL OPTIONS(description='出荷明細ID。返品明細を集約してから結合する。'),
  shipment_id STRING NOT NULL OPTIONS(description='出荷ID。同じ出荷に属する出荷明細で共通。'),
  order_id STRING NOT NULL OPTIONS(description='注文ID。注文明細番号と組み合わせてfact_order_line.order_idを参照する。'),
  line_no INT64 NOT NULL OPTIONS(description='注文明細番号。注文IDと組み合わせてfact_order_line.line_noを参照する。'),
  shipment_date DATE NOT NULL OPTIONS(description='出荷日。出荷日時の日本時間の日付。サービスは提供日。dim_date.calendar_dateに対応する。'),
  account_sk INT64 OPTIONS(description='注文日時点の顧客アカウント。dim_account.account_skに対応し、ゲスト購入はNULL。'),
  product_sk INT64 OPTIONS(description='出荷日時点の商品。dim_product.product_skに対応し、サービスはNULL。'),
  shipped_at TIMESTAMP NOT NULL OPTIONS(description='出荷日時。サービスは提供日時。'),
  item_type STRING NOT NULL OPTIONS(description='注文明細区分。productは商品、serviceはサービス。商品カテゴリ別の売上は商品に限る。'),
  service_code STRING OPTIONS(description='サービスコード。INSTALLは設置、RECYCLEはリサイクル。商品はNULL。'),
  shipped_qty INT64 NOT NULL OPTIONS(description='出荷数量。分納時は今回の出荷分のみ。'),
  unit_price_excl_tax NUMERIC NOT NULL OPTIONS(description='値引き前の税抜単価（円）。注文明細と同額。'),
  allocated_discount_excl_tax NUMERIC NOT NULL OPTIONS(description='配賦済み値引き額（税抜、円）。注文のクーポン値引き額とポイント値引き額の合計を商品・サービスの値引き前の金額に比例配賦した額。')
)
PARTITION BY DATE_TRUNC(shipment_date, MONTH)
CLUSTER BY product_sk, order_id
OPTIONS(description='出荷明細IDごとに1行。注文ID・注文明細番号・出荷IDの組は一意。出荷月の税抜売上は出荷数量×税抜単価から配賦済み値引き額と返金額を控除する。');

CREATE TABLE `${PROJECT_ID}.kurashi_works_ec.fact_return` (
  return_line_id STRING NOT NULL OPTIONS(description='返品明細ID。返品と交換の各明細を識別する。'),
  return_id STRING NOT NULL OPTIONS(description='返品受付ID。同じ受付の明細は同じ注文に属する。受付件数は重複を除いて数える。'),
  shipment_line_id STRING NOT NULL OPTIONS(description='出荷明細ID。fact_shipment_line.shipment_line_idに対応する。'),
  order_id STRING NOT NULL OPTIONS(description='注文ID。元の出荷明細のfact_shipment_line.order_idと一致する。'),
  return_date DATE NOT NULL OPTIONS(description='返品・交換日。返品・交換日時の日本時間の日付。dim_date.calendar_dateに対応する。'),
  account_sk INT64 OPTIONS(description='注文日時点の顧客アカウント。dim_account.account_skに対応し、ゲスト購入はNULL。'),
  product_sk INT64 OPTIONS(description='元の出荷日時点の商品。dim_product.product_skに対応する。NULLは商品未特定を表し、商品だけを対象とする今回の検査では不合格。'),
  returned_at TIMESTAMP NOT NULL OPTIONS(description='返品・交換日時。集計基準日時までの返金を反映する。'),
  return_type STRING NOT NULL OPTIONS(description='返品・交換区分。refundは返品、exchangeは交換。返品率には返品のみを含める。'),
  returned_qty INT64 NOT NULL OPTIONS(description='返品・交換数量。同じ出荷明細の累計は出荷数量以下。'),
  refund_excl_tax NUMERIC NOT NULL OPTIONS(description='税抜返金額（円）。交換は0円。')
)
OPTIONS(description='返品明細IDごとに1行。商品が対象。1回の受付に複数明細があり、1出荷明細に複数回の返品があり得る。返金額は元の出荷月から控除する。');
