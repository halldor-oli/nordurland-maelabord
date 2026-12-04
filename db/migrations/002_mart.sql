-- Greiningarlag. Norðurland er alltaf reiknað sem NV + NE úr SAMA gagnasafni og SÖMU útgáfu.
BEGIN;

-- Norðurland samanlagt fyrir öll gagnasöfn sem hafa bæði NV og NE (aðeins þegar bæði gildi eru til)
CREATE OR REPLACE VIEW mart.obs_with_north AS
SELECT dataset_id, measure, unit, dims, geo_id, geo_level, geo_name, in_north, period, grain, value, status
FROM mart.obs
UNION ALL
SELECT o.dataset_id, o.measure, o.unit, o.dims, 'nordurland', 'north', 'Norðurland', true, o.period, o.grain,
       sum(o.value),
       CASE WHEN bool_or(o.status = 'provisional') THEN 'provisional' ELSE 'measured' END
FROM mart.obs o
WHERE o.geo_id IN ('nv','ne')
  AND o.measure NOT IN ('employers','room_occupancy','bed_occupancy')
  AND NOT EXISTS (SELECT 1 FROM mart.obs x WHERE x.dataset_id = o.dataset_id AND x.geo_id = 'nordurland')
GROUP BY o.dataset_id, o.measure, o.unit, o.dims, o.period, o.grain
HAVING count(o.value) = 2;

-- Mánaðarlegar gistinætur og gestakomur: landshlutar (SAM01601) + sveitarfélög (SAM01603)
CREATE OR REPLACE VIEW mart.accommodation_monthly AS
SELECT dataset_id, geo_id, geo_name, geo_level, dims->>'nationality' AS nationality, measure, period, value, status
FROM mart.obs_with_north
WHERE dataset_id IN ('hagstofa.SAM01601','hagstofa.SAM01603') AND grain = 'month'
  AND measure IN ('overnight_stays','arrivals');

-- Ár: summa mánaða (aðeins full ár) – sjálfstætt reiknuð til að forðast hlutasummur
CREATE OR REPLACE VIEW mart.accommodation_yearly AS
SELECT dataset_id, geo_id, geo_name, geo_level, nationality, measure,
       extract(year FROM period)::int AS year, sum(value) AS value,
       count(value) AS months,
       CASE WHEN bool_or(status='provisional') THEN 'provisional' ELSE 'measured' END AS status
FROM mart.accommodation_monthly
GROUP BY 1,2,3,4,5,6,7;

COMMIT;
