with weekly as (
    select week_of, array_agg(store_id order by store_id) as coverage, count(*) as stores, sum(products) as products,
           sum(short_units) as short_units, sum(over_units) as over_units,
           sum(exposure_usd) as exposure_usd, sum(pending_usd) as pending_usd,
           sum(recovered_units) as recovered_units, sum(initial_short) as initial_short,
           sum(repeated_lines) as repeated_lines, sum(open_lines) as open_lines
    from {{ ref('weekly_store') }}
    group by week_of
)
select w.*, case when week_of - lag(week_of) over timeline = 7
                 and coverage = lag(coverage) over timeline
                 then exposure_usd - lag(exposure_usd) over timeline end as change_usd
from weekly w window timeline as (order by week_of)
