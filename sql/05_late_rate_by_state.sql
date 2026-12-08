-- Business question: Which customer states get their orders late most often?
-- late_rate = delivered orders that arrived after the estimated date / delivered orders.
-- States with fewer than 100 delivered orders are dropped (rates too noisy).
select
    customer_state                                                  as state,
    count(*)                                                        as delivered_orders,
    sum(case when delivered_late then 1 else 0 end)                 as late_orders,
    round(avg(case when delivered_late then 1.0 else 0.0 end), 4)   as late_rate,
    round(avg(case when delivered_late then days_late end), 1)      as avg_days_late_when_late,
    round(avg(delivery_days), 1)                                    as avg_delivery_days
from marts.fct_orders
where delivered_late is not null
group by 1
having count(*) >= 100
order by late_rate desc;
