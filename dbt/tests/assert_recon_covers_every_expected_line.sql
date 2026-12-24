-- Every sale, refund and chargeback we expected must appear in recon exactly once,
-- with the same expected money. (STATUS_MISMATCH and UNKNOWN_RRN rows are the
-- bank's extras, which we never expected, so they are left out of the count.)

select
    (select count(*) from {{ ref('int_expected_settlement') }})               as expected_lines,
    (select count(*) from {{ ref('recon_results') }}
      where recon_status not in ('STATUS_MISMATCH', 'UNKNOWN_RRN'))           as recon_lines,
    (select sum(expected_net_paise) from {{ ref('int_expected_settlement') }}) as expected_net,
    (select sum(expected_net_paise) from {{ ref('recon_results') }})         as recon_net
where expected_lines <> recon_lines
   or expected_net <> recon_net
