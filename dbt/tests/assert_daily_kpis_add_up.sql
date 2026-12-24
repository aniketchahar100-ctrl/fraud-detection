-- The daily totals must add up to exactly the number of rows in the fact table.
-- (Catches a day being dropped or counted twice.)

select
    (select sum(total_payments) from {{ ref('daily_kpis') }})   as kpi_total,
    (select count(*) from {{ ref('fct_transactions') }})        as fact_total
where kpi_total <> fact_total
