# Search Console og Meta (Windsor.ai) – mánaðarleg uppfærsla

Lesið af `ingest/nit_ingest/markadssetning.py` → síðan **Leit og auglýsingar** og dálkar í Ferðamannaleiðum og Gervigreind og efni.
Allar dagsetningar miðast við síðasta heila mánuð (M). Search Console geymir aðeins 16 mánuði; Meta 37 mánuði.

| Skrá | Windsor-tengi | Reitir | Tímabil | Sía |
|---|---|---|---|---|
| gsc_month.csv | searchconsole | year_month, clicks, impressions, position (+ dálkur `note` = „hlutamánuður“ fyrir fyrsta mánuð ef hann er ekki heill) | eins langt aftur og leyft er (16 mán.) til loka M | – |
| gsc_country_month.csv | searchconsole | year_month, country, clicks, impressions, position | 1. dagur fyrsta heila mánaðar innan 16 mán. til loka M | – |
| gsc_query_12m.csv | searchconsole | query, clicks, impressions, position | síðustu 12 heilu mánuðir | impressions ≥ 100 |
| gsc_query_sepnov2025.csv / gsc_query_sepnov2026.csv | searchconsole | query, clicks, impressions, position | sömu 3 mánuðir tvö ár í röð (nú sept.–nóv.) | impressions ≥ 50 |
| gsc_page_12m.csv | searchconsole | page, clicks, impressions, position | síðustu 12 heilu mánuðir | impressions ≥ 200 |
| meta_campaign_country_month.csv | facebook | sækja `date, campaign, campaign_objective, country, spend, impressions, clicks, link_clicks` á dag og leggja saman í year_month | frá 37 mán. aftur til loka M | – |
| meta_age_traffic.csv | facebook | age, spend, impressions, link_clicks | síðustu 13 mánuðir | campaign contains „Traffic“ |

`year_month` er skrifað sem `YYYYMM`. Windsor skilar `2026|3` – breytið í `202603`.
Ef samanburðartímabil leitarorða færist (t.d. í des.–feb.) þarf að uppfæra skráarheitin í `markadssetning.py`.
