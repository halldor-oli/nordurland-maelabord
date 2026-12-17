# North Iceland Tourism Intelligence

Gagnakerfi og mælaborð fyrir ferðaþjónustu á Norðurlandi (Norðurland vestra + eystra, 15 sveitarfélög).
Kerfið keyrir sjálfstætt: Python sækir gögn á áætlun, PostgreSQL geymir þau með fullum rekjanleika,
og mælaborðið er kyrrstæð vefsíða sem hægt er að hýsa hvar sem er.

```
config/            sources.yaml (gagnaveituskrá + innsöfnunaruppskriftir), geo.yaml, north_stations.yaml
db/migrations/     001_schema.sql (kjarni), 002_mart.sql (greiningarlag)
ingest/nit_ingest/ innsöfnun: pxweb.py, connectors/ (pxweb, vegagerdin_wfs, isavia_pdf, csv_manual),
                   store.py (hrágögn + Postgres), quality.py, cli.py, export_web.py
data/raw/          óbreytt hrágögn hverrar keyrslu (sha256 + manifest) – ekki í git
data/inbox/isavia/ mánaðarskýrslur Isavia (PDF) sem bíða þáttunar
data/manual/       handskráðar birtar tölur, ein heimild á hverri línu
web/               mælaborð (index.html + data/dashboard.json)
tests/             prófanir (án nets)
```

## Birting og dagleg uppfærsla (GitHub)

Mælaborðið er birt á **https://halldor-oli.github.io/nordurland-maelabord/**.

Verkferlið `.github/workflows/ingest.yml` keyrir kl. 06:17 UTC alla daga (og við hverja breytingu á kóða):

1. Ræsir PostgreSQL og les inn síðustu gagnastöðu af greininni `gagnastada` (`nit.dump`).
2. Sækir allar sjálfvirkar veitur: Hagstofu, Vegagerðina (7 daga teljara, ÁDU-Excel, mánaðarskýrslur
   Hringvegar), Isavia (mánaðarskýrslur frá 2014) og DOKK (skipakomur).
3. Býr til `web/data/dashboard.json`, vistar nýja gagnastöðu og nýjar frumskrár í `data/inbox/`.
4. Birtir `web/` á greininni `gh-pages` (GitHub Pages).

Handvirk keyrsla: *Actions → innsofnun → Run workflow*. Ef veita bregst er birt það sem til er og
viðvörun skráð í keyrslunni. GitHub gerir tímasettar keyrslur óvirkar eftir 60 daga án virkni í
geymslunni; þá þarf að smella á *Enable workflow*.

**Spá:** `python -m nit_ingest.cli forecast` reiknar spá um hótelgistinætur á Norðurlandi (Hagstofa
SAM01102) út næsta almanaksár og áætlun allra gistitegunda (sjá `ingest/nit_ingest/forecast.py`).
Aðferð: meðaltal þriggja árstíðalíkana, valið með afturvirku mati; óvissubil eru reynslubil.
Viðmiðasviðsmyndir (farþegaspá Isavia og ETC-tölur fyrir Evrópu) eru skráðar í
`config/forecast_benchmarks.yaml` – uppfærið þegar ný spá Isavia kemur út (yfirleitt í desember).

**Ferðaleiðir** (`config/ferdaleidir.yaml`, `ingest/nit_ingest/ferdaleidir.py`): Norðurstrandarleið og
Demantshringurinn skilgreindar sem vegkaflar Vegagerðarinnar. Reiknað er ÁDU/SDU/VDU eftir leggjum frá 2010,
keðjuvísitala (2019 = 100), hlutfall leiðar með föstum teljurum og mánaðarumferð á teljurum leiðanna úr
10 mínútna gögnum (frá 16. mars 2026; saga safnast í `data/inbox/vegagerdin/ferdaleidir_dagar.csv`).
Úttak: `web/data/ferdaleidir.json`, sýnt í flipanum Ferðamannaleiðir ásamt helstu stöðum (teljarar FMS, vegteljarar, leit) og leitargreiningu (GA4 + Google Trends í `data/manual/google_trends/leidir.yaml`, sótt handvirkt).

**Teljaragögn Ferðamálastofu** eru sótt mánaðarlega með CSV-hnappi Mælaborðs ferðaþjónustunnar
(flipinn Samanburður, ritið „Talinn fjöldi eftir mánuði“, allir staðir og mánuðir, eitt ár í senn)
og vistuð sem `data/manual/ferdamalastofa/teljarar/<ár>.csv` ásamt `arstolur.csv` til sannprófunar.

Handvirk gögn (t.d. CSV úr Power BI Ferðamálastofu) fara í `data/manual/` eða `data/inbox/` og
eru lesin inn í næstu keyrslu.

## Fljótleg uppsetning (Docker)

```bash
cp .env.example .env            # setjið POSTGRES_PASSWORD
docker compose up -d db web     # gagnagrunnur + mælaborð á http://localhost:8080
docker compose --profile jobs run --rm ingest   # sækja gögn og uppfæra mælaborð
```

Dagleg keyrsla á þjóni (cron):
```
17 6 * * *  cd /srv/nit && docker compose --profile jobs run --rm ingest >> /var/log/nit.log 2>&1
```
Eða GitHub Actions (`.github/workflows/ingest.yml`) með leyndarmálinu `DATABASE_URL`.

**Vegagerðargögn verða að sækjast daglega**: opna vefþjónustan geymir aðeins síðustu 7 daga.

## Án Docker

```bash
pip install -r requirements.txt
export DATABASE_URL=postgresql://user:pw@host:5432/nit PYTHONPATH=ingest
python -m nit_ingest.cli migrate
python -m nit_ingest.cli ingest --all          # eða: ingest hagstofa.SAM01603
python -m nit_ingest.export_web                # skrifar web/data/dashboard.json
cd web && python -m http.server 8080
```
Án `DATABASE_URL` skrifar `ingest` CSV-skrár í `data/core/` í stað gagnagrunns.

## Ný gagnaveita

1. **PXWeb-tafla (Hagstofa)**: bætið færslu í `config/sources.yaml` með `ingest:` (sjá SAM01603).
   Gildi eru valin eftir *heitum*, ekki kóðum. Enginn nýr kóði.
2. **Birtar tölur úr PDF**: skráið í `data/manual/<dataset_id>.csv` með heimild á hverri línu og
   `ingest: {connector: csv_manual}`.
3. **Nýtt snið (API, CSV-straumur)**: nýtt tengi í `ingest/nit_ingest/connectors/` sem skilar
   `IngestResult`; skráið það í `CONNECTORS` í `cli.py`.

Isavia: hleðið nýrri mánaðarskýrslu niður af innanlandsflugvellir.is í `data/inbox/isavia/`;
næsta keyrsla þáttar hana og varar við ef sniðið breytist.

## Gæðareglur sem kerfið framfylgir

- Gildi sem vantar eru `NULL` með `status='unavailable'`, aldrei 0. Engar eyður eru fylltar.
- `status`: measured / provisional / estimate / forecast / unavailable – sýnt í mælaborðinu.
- Hvert gildi tengist `vintage` → `ingest_run` → hráskrá með sha256. Endurskoðanir verða nýjar útgáfur;
  óbreytt gögn eru ekki hlaðin aftur.
- Norðurland = NV + NE úr sama gagnasafni og sömu útgáfu, aðeins þegar bæði gildi eru til
  (`mart.obs_with_north`). Óleggjanlegar stærðir (fjöldi launagreiðenda, nýting) eru aldrei lagðar saman.
- Eftir hverja keyrslu: summa sveitarfélaga = landshluti, neikvæð gildi, óeðlileg stökk.

## Þekktar takmarkanir (desember 2026)

- Frá janúar 2026 birtir Hagstofa mánaðarlegar gistinætur eftir landshlutum aðeins fyrir hótel og þá
  Norðurland sameinað (SAM01102). Allar gistitegundir eftir NV/NE ná til desember 2025.
- Opinber talning erlendra ferðamanna byggir á Keflavíkurflugvelli einum; AEY-farþegar eru ekki með.
- Launagögn (TEK02004) eru eftir búsetu, ekki vinnustað.
- Umferðarsaga byggist upp frá 3. desember 2026; eldri raðir koma úr ársskýrslum Vegagerðarinnar.
- Tveir teljarar skila stundum tveimur færslum í sömu stefnu (OBJECTID n og 100000+n);
  mælaborðið notar þá fyrri þar til Vegagerðin staðfestir hvor gildir.
- `config/north_stations.yaml` er handvalinn listi og þarf yfirferð.

## Ákvarðanir

Sjá skjalið „Áfangi 1: Gagnakortlagning og högun“ (ákvarðanaskrá D1–D9). D9: fyrsta útgáfa mælaborðs
er kyrrstæð síða (ECharts) sem les JSON-útflutning í stað Next.js-forrits – enginn þjónn, enginn
rekstrarkostnaður, sama gagnasnið nýtist síðar í Next.js/FastAPI ef þörf krefur.

## Forrit á tölvu (virkar án nettengingar)

Mælaborðið er líka uppsetjanlegt forrit (PWA). Opnið síðuna í Edge eða Chrome og veljið
„Setja upp sem forrit“ (hnappur efst á síðunni, eða tákn í vistfangastikunni). Forritið fær
eigið tákn í upphafsvalmynd og á skjáborði og opnast í eigin glugga.

- Þegar forritið er opnað sækir það nýjustu síðu og gögn (`data/*.json`), líka kort og
  undirsíður, og geymir í skyndiminni tölvunnar.
- Án nettengingar sýnir það síðustu gögn sem sótt voru og segir hvenær þau voru sótt.
- Kortaflísar (OpenStreetMap) eru aðeins geymdar ef þær hafa sést áður.
- Gögnin sjálf uppfærast í verkferlinu `innsofnun` (daglega 06:17 UTC); forritið sækir það sem þar er birt.
- Kóði: `web/sw.js` (þjónustuþráður), `web/manifest.webmanifest`, tákn í `web/app/`.
