-- Night delivery launched on 28 Sep 2026; a pre-launch night order would signal a timezone error.
select * from {{ ref('fact_orders') }} where is_night and not is_since_launch
