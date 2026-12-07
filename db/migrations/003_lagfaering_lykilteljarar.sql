-- Lagfæring (des. 2026): þáttari las námundaðar áætlanir Vegagerðarinnar fyrir okt.–des. 2026 úr
-- septemberskýrslunni sem mælingar. Eyðir þeim gildum úr útgáfum sem lesnar voru með gamla þáttaranum.
-- Örugg í endurkeyrslu: hefur aðeins áhrif á útgáfur septemberskýrslunnar sem ekki eru endurlestrar.
DELETE FROM core.observation o
USING core.series s, core.vintage v
WHERE o.series_id = s.id AND o.vintage_id = v.id
  AND s.dataset_id = 'vegagerdin.lykilteljarar'
  AND o.grain = 'month' AND o.period >= DATE '2026-10-01'
  AND v.raw_sha256 LIKE '37b658ccc1%' AND v.raw_sha256 NOT LIKE '%:reparse:%';
