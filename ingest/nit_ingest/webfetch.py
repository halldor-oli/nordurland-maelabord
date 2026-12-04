"""Kurteis niðurhal opinberra skráa: einn þráður, hlé milli beiðna, skráning (manifest)
svo sama skrá sé aldrei sótt tvisvar. Notað af tengjum sem skrapa yfirlitssíður."""
from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (north-iceland-tourism-intelligence; +https://github.com)"}


def get(url: str, timeout: int = 120) -> bytes:
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


def page_links(url: str, pattern: str) -> list[str]:
    html = get(url).decode("utf-8", "ignore").replace("\\/", "/")
    return sorted(set(re.findall(pattern, html, re.I)))


def sync(folder: Path, items: list[tuple[str, str, str]], pause: float = 0.5) -> list[dict]:
    """items = [(lykill, slóð, skráarheiti)]. Ný slóð á sama lykli leysir eldri skrá af hólmi
    (t.d. mánaðarleg uppfærsla sömu ársskýrslu). Skilar manifest."""
    folder.mkdir(parents=True, exist_ok=True)
    mpath = folder / "manifest.json"
    man = {m["key"]: m for m in (json.loads(mpath.read_text()) if mpath.exists() else [])}
    for key, url, name in items:
        if key in man and man[key]["url"] == url and (folder / man[key]["file"]).exists():
            continue
        if key in man and (folder / man[key]["file"]).exists() and man[key]["file"] != name:
            (folder / man[key]["file"]).unlink()
        (folder / name).write_bytes(get(url))
        man[key] = {"key": key, "url": url, "file": name, "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        time.sleep(pause)
    mpath.write_text(json.dumps(sorted(man.values(), key=lambda m: m["key"]), ensure_ascii=False, indent=1))
    return list(man.values())
