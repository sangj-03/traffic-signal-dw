-- 맵 1개. 사람이 정한 값(이름·격자 크기)은 참조 표에서, 센 값(신호·도로·차로 수)은 도로망 파일에서 온다.

with catalog as (

    select * from {{ ref('map_catalog') }}

),

networks as (

    select * from {{ ref('stg_maps__networks') }}

)

select
    catalog.map_key,
    catalog.map_label,
    catalog.map_kind,
    catalog.grid_rows,
    catalog.grid_cols,
    networks.n_signals,
    -- 두 칸 떨어진 이웃(2-hop)이 네 방향 모두 맵 안에 있는 교차로 수.
    -- 가장자리에서 두 줄 안쪽부터만 해당한다.
    greatest(catalog.grid_rows - 4, 0) * greatest(catalog.grid_cols - 4, 0) as n_signals_with_full_twohop,
    networks.n_edges,
    networks.n_lanes,
    networks.lane_length_km,
    catalog.note
from catalog
left join networks using (map_key)
