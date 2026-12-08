-- The raw file has ~1M rows with many points per zip prefix (and some points
-- outside Brazil). We keep points inside Brazil's bounding box and average them
-- so the grain is one row per 5-digit zip prefix.
select
    lpad(trim(geolocation_zip_code_prefix), 5, '0')     as zip_prefix,
    avg(try_cast(geolocation_lat as double))            as lat,
    avg(try_cast(geolocation_lng as double))            as lng,
    count(*)                                            as n_points
from {{ source('raw', 'geolocation') }}
where try_cast(geolocation_lat as double) between -34 and 6
  and try_cast(geolocation_lng as double) between -74 and -34
group by 1
