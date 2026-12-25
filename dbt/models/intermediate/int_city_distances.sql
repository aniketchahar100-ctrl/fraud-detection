-- Straight-line distance in km between every pair of cities (haversine formula:
-- distance over the Earth's surface from latitude/longitude). Mumbai-Pune is about 120 km.

with c as (
    select * from {{ ref('city_coordinates') }}
)

select
    a.city                                                          as from_city,
    b.city                                                          as to_city,
    round(2 * 6371 * asin(sqrt(
        pow(sin(radians(b.latitude - a.latitude) / 2), 2)
        + cos(radians(a.latitude)) * cos(radians(b.latitude))
          * pow(sin(radians(b.longitude - a.longitude) / 2), 2)
    )), 1)                                                          as distance_km
from c a
cross join c b
