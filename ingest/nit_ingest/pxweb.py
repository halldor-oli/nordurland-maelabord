"""Biðlari fyrir PXWeb API v1 (Hagstofa Íslands).

- Velur gildi eftir *heitum* (valueTexts) svo stillingar lifi af breytingar á kóðum.
- Skiptir stórum fyrirspurnum upp eftir tímabreytu (PXWeb hafnar of mörgum reitum).
- Virðir hraðatakmörk (~30 köll / 10 s).
"""
from __future__ import annotations

import itertools
import json
import time
import urllib.request

MAX_CELLS = 90_000
_last_call = [0.0]


def _http(url: str, body: dict | None = None, retries: int = 4) -> bytes:
    for attempt in range(retries):
        wait = 0.4 - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
        try:
            data = json.dumps(body).encode() if body is not None else None
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json",
                                                                   "User-Agent": "north-iceland-tourism-intelligence/0.1"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"PXWeb {e.code} for {url}: {e.read()[:300]!r}") from e
        except urllib.error.URLError:
            if attempt < retries - 1:
                time.sleep(3 * (attempt + 1))
                continue
            raise
    raise RuntimeError("unreachable")


def metadata(url: str) -> dict:
    return json.loads(_http(url))


def resolve_selection(meta: dict, select: dict) -> dict[str, list[str]]:
    """{breyta: [heiti]|"*"} -> {kóði breytu: [gildakóðar]}. Breytur sem ekki eru nefndar: öll gildi."""
    out = {}
    for v in meta["variables"]:
        want = select.get(v["code"], "*")
        if want == "*":
            out[v["code"]] = list(v["values"])
            continue
        text2code = {t: c for c, t in zip(v["values"], v["valueTexts"])}
        codes = []
        for w in want:
            w = str(w)
            if w in text2code:
                codes.append(text2code[w])
            elif w in v["values"]:
                codes.append(w)
            else:
                raise KeyError(f"Gildið '{w}' fannst ekki í breytunni '{v['code']}' "
                               f"(dæmi um gildi: {v['valueTexts'][:8]})")
        out[v["code"]] = codes
    return out


def _chunks(sel: dict[str, list[str]], meta: dict):
    cells = 1
    for vals in sel.values():
        cells *= len(vals)
    if cells <= MAX_CELLS:
        yield sel
        return
    time_var = next((v["code"] for v in meta["variables"] if v.get("time")), None)
    split_var = time_var or max(sel, key=lambda k: len(sel[k]))
    others = cells // len(sel[split_var])
    per = max(1, MAX_CELLS // max(others, 1))
    vals = sel[split_var]
    for i in range(0, len(vals), per):
        sub = dict(sel)
        sub[split_var] = vals[i:i + per]
        yield sub


def fetch(url: str, select: dict) -> tuple[dict, list[bytes]]:
    """Skilar (lýsigögn, [hrá json-stat2 svör])."""
    meta = metadata(url)
    sel = resolve_selection(meta, select)
    raws = []
    for part in _chunks(sel, meta):
        q = [{"code": k, "selection": {"filter": "item", "values": v}} for k, v in part.items()]
        raws.append(_http(url, {"query": q, "response": {"format": "json-stat2"}}))
    return meta, raws


def iter_rows(jsonstat: dict):
    """Gengur gegnum json-stat2 tening: skilar ({breyta: heiti}, gildi, staða)."""
    ids = jsonstat["id"]
    cats = [jsonstat["dimension"][i]["category"] for i in ids]
    keys = [sorted(c["index"], key=lambda k: c["index"][k]) for c in cats]
    status = jsonstat.get("status") or {}
    values = jsonstat["value"]
    for n, combo in enumerate(itertools.product(*keys)):
        labels = {dim: cats[j]["label"][combo[j]] for j, dim in enumerate(ids)}
        st = status.get(str(n)) if isinstance(status, dict) else (status[n] if status else None)
        yield labels, values[n], st
