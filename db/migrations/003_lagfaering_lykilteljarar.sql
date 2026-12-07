-- Lagfæring (7. des. 2026): eldri þáttari las námundaðar áætlanir Vegagerðarinnar fyrir okt.–des. 2026 úr
-- septemberskýrslunni sem mælingar. Eyðir gildum fyrir þá mánuði úr öllum útgáfum sem lesnar voru fyrir
-- lagfæringuna. Útgáfur lesnar eftir lagfæringu (t.d. októberskýrslan þegar hún kemur) eru ósnertar.
DELETE FROM core.observation o
USING core.series s, core.vintage v
WHERE o.series_id = s.id AND o.vintage_id = v.id
  AND s.dataset_id = 'vegagerdin.lykilteljarar'
  AND o.grain = 'month' AND o.period >= DATE '2026-10-01'
  AND v.retrieved_at < TIMESTAMPTZ '2026-12-07 11:00:00+00';
