{{ config(materialized='view') }}
select e.store_id, e.week_of, e.sku, e.on_hand, e.initial_units, e.verified_units,
       e.on_hand - e.verified_units as gap, e.previous_pending, e.consecutive_weeks,
       p.unit_price
from {{ source('operational','weekly_evidence') }} e
join {{ source('operational','products') }} p using (sku)
