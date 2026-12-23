-- Staging: the bank's raw text, translated into OUR format.
--
-- This is a VIEW: a saved query, not a copy of the data. Every time you
-- SELECT from it, DuckDB runs the query on the latest raw rows, so it is
-- always up to date and can never drift out of sync with raw_bank_settlement.

CREATE OR REPLACE VIEW stg_bank_settlement AS
SELECT
    -- dates: "02-12-2026" (day-month-year text)  ->  2026-12-02 (a real DATE)
    strptime(SETTLEMENT_DATE, '%d-%m-%Y')::DATE                AS settlement_date,

    TRIM(RRN)                                                  AS rrn,
    TRIM(MERCHANT_ID)                                          AS merchant_id,

    -- "01-12-2026 04:54:18"  ->  a real TIMESTAMP
    strptime(TXN_DATETIME, '%d-%m-%Y %H:%M:%S')                AS txn_datetime,

    CHANNEL                                                    AS channel,

    -- money: "978.76" rupees (text)  ->  97876 paise (whole number)
    -- DECIMAL keeps it exact; a normal float would turn 978.76 into 978.7599999...
    CAST(CAST(GROSS_AMT AS DECIMAL(18, 2)) * 100 AS BIGINT)    AS gross_paise,
    CAST(CAST(MDR_AMT   AS DECIMAL(18, 2)) * 100 AS BIGINT)    AS mdr_paise,
    CAST(CAST(GST_AMT   AS DECIMAL(18, 2)) * 100 AS BIGINT)    AS gst_paise,
    CAST(CAST(NET_AMT   AS DECIMAL(18, 2)) * 100 AS BIGINT)    AS net_paise,

    filename                                                   AS source_file,
    loaded_at
FROM raw_bank_settlement;
