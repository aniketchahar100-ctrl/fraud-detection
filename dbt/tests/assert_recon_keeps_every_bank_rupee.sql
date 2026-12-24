-- Reconciliation must account for EVERY line the bank sent: no line lost or
-- counted twice by the joins. Same number of lines, same total, to the paisa.

select
    (select count(*)       from {{ ref('stg_bank_settlement') }}) as bank_lines,
    (select sum(bank_lines) from {{ ref('recon_results') }})       as recon_lines,
    (select sum(net_paise) from {{ ref('stg_bank_settlement') }}) as bank_net,
    (select sum(bank_net_paise) from {{ ref('recon_results') }})  as recon_net
where bank_lines <> recon_lines
   or bank_net <> recon_net
