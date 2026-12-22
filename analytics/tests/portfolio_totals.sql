with expected as (
    select week_of, count(distinct store_id) as stores, count(*) as products,
           sum(variance_value) as exposure_usd, sum(recovered_units) as recovered_units
    from {{ source('operational','reconciliation') }}
    group by week_of
)
select week_of from expected e full join {{ ref('weekly_portfolio') }} p using(week_of)
where (e.stores,e.products,e.exposure_usd,e.recovered_units)
is distinct from (p.stores,p.products,p.exposure_usd,p.recovered_units)
