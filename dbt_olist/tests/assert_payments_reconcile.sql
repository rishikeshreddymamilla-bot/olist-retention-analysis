{#-
  Custom test: do payment totals reconcile with item + freight totals?

  For every order that has both items and payments we compare
      payment_total  vs  items_price + items_freight.
  An order mismatches when the gap is larger than
      max(reconcile_abs_tolerance BRL, reconcile_rel_tolerance * items_total).
  Small gaps are normal in Olist (installment interest, vouchers, rounding),
  so the test only FAILS when the share of mismatching orders is above
  reconcile_max_share. When it fails, it returns one row with the counts.
  Tune the thresholds in dbt_project.yml (vars).
-#}
with orders as (
    select order_id, items_total, payment_total
    from {{ ref('fct_orders') }}
    where payment_total is not null
      and n_items > 0
),

flagged as (
    select
        *,
        abs(payment_total - items_total)
            > greatest({{ var('reconcile_abs_tolerance') }}, {{ var('reconcile_rel_tolerance') }} * items_total)
            as is_mismatch
    from orders
)

select
    count(*) as n_orders,
    sum(case when is_mismatch then 1 else 0 end) as n_mismatch,
    avg(case when is_mismatch then 1.0 else 0.0 end) as share_mismatch
from flagged
having avg(case when is_mismatch then 1.0 else 0.0 end) > {{ var('reconcile_max_share') }}
