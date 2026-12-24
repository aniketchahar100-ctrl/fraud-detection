-- Every refund and chargeback must land on exactly one day in daily_kpis.
-- (Catches one happening on a day with no payments, which the left join would drop.)

select
    (select sum(refunds)     from {{ ref('daily_kpis') }})                          as kpi_refunds,
    (select count(*)         from {{ ref('stg_refunds') }} where status = 'SUCCESS') as all_refunds,
    (select sum(chargebacks) from {{ ref('daily_kpis') }})                          as kpi_chargebacks,
    (select count(*)         from {{ ref('stg_chargebacks') }})                     as all_chargebacks
where kpi_refunds <> all_refunds
   or kpi_chargebacks <> all_chargebacks
