-- 가장 최근 백업 1회(tools/backup.py가 ops.backup_run에 남긴다)와 그로부터 지난 시간.
select
    finished_at,
    lake_files,
    lake_bytes,
    dump_bytes,
    seconds,
    round((extract(epoch from now() - finished_at) / 3600.0)::numeric, 1) as hours_ago
from {{ source('ops', 'backup_run') }}
order by finished_at desc
limit 1
