with totals as (
    select store_id, week_of, count(*) as products,
        sum(greatest(gap,0))::bigint as short_units,
        sum(greatest(-gap,0))::bigint as over_units,
        sum(greatest(gap,0) * unit_price) as pending_usd,
        sum(abs(gap) * unit_price) as exposure_usd,
        sum(greatest(on_hand-initial_units,0))::bigint as initial_short,
        sum(least(greatest(on_hand-initial_units,0),verified_units-initial_units))::bigint as recovered_units,
        count(*) filter (where gap<>0) as open_lines,
        count(*) filter (where consecutive_weeks>=2) as repeated_lines,
        count(*) filter (where consecutive_weeks>=3) as persistent_lines,
        count(*) filter (where previous_pending<>0 and gap=0) as resolved_lines
    from {{ ref('stg_counts') }}
    group by store_id, week_of
)
select store_id::text || '/' || week_of::text as store_week, s.name as store_name, t.*
from totals t join {{ source('operational','stores') }} s using (store_id)
