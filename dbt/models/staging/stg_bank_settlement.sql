-- The bank's raw text, translated into OUR format.
-- Dates become real dates; rupee text becomes whole paise.
-- Refund and chargeback lines are NEGATIVE: the bank takes that money back.

select
    -- "02-12-2026" (day-month-year text)  ->  2026-12-02 (a real DATE)
    strptime(SETTLEMENT_DATE, '%d-%m-%Y')::date                 as settlement_date,
    upper(trim(TXN_TYPE))                                       as txn_type,     -- SALE, REFUND, CHARGEBACK
    trim(RRN)                                                   as rrn,
    trim(MERCHANT_ID)                                           as merchant_id,
    -- "01-12-2026 04:54:18"  ->  a real TIMESTAMP
    strptime(TXN_DATETIME, '%d-%m-%Y %H:%M:%S')                 as txn_datetime,
    CHANNEL                                                     as channel,
    -- "978.76" rupees (text)  ->  97876 paise. DECIMAL keeps it exact; a float would not.
    cast(cast(GROSS_AMT as decimal(18, 2)) * 100 as bigint)     as gross_paise,
    cast(cast(MDR_AMT   as decimal(18, 2)) * 100 as bigint)     as mdr_paise,
    cast(cast(GST_AMT   as decimal(18, 2)) * 100 as bigint)     as gst_paise,
    cast(cast(NET_AMT   as decimal(18, 2)) * 100 as bigint)     as net_paise,
    filename                                                    as source_file,
    loaded_at
from {{ source('raw', 'raw_bank_settlement') }}
