-- Independently derived BI numbers must agree with the operational view at every cut.
with expected as (
    select store_id, week_of, count(*) as products,
           sum(greatest(pending,0)) as short_units, sum(greatest(-pending,0)) as over_units,
           sum(variance_value) as exposure_usd,
           sum(variance_value) filter (where direction='short') as pending_usd,
           sum(recovered_units) as recovered_units,
           count(*) filter (where transition='repeated') as repeated_lines,
           count(*) filter (where transition='resolved') as resolved_lines,
           count(*) filter (where action<>'none') as open_lines
    from {{ source('operational','reconciliation') }}
    group by store_id,week_of
)
select store_id,week_of from expected e full join {{ ref('weekly_store') }} b using(store_id,week_of)
where (e.products,e.short_units,e.over_units,e.exposure_usd,coalesce(e.pending_usd,0),
       e.recovered_units,e.repeated_lines,e.resolved_lines,e.open_lines)
is distinct from (b.products,b.short_units,b.over_units,b.exposure_usd,b.pending_usd,
       b.recovered_units,b.repeated_lines,b.resolved_lines,b.open_lines)
