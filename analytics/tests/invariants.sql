select * from {{ ref('weekly_store') }}
where recovered_units < 0 or recovered_units + short_units <> initial_short
   or repeated_lines < persistent_lines or repeated_lines > open_lines
   or exposure_usd < pending_usd or pending_usd < 0 or products < open_lines
