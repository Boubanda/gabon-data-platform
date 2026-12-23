"""Exploration de l'API Vessels de Global Fishing Watch (identité des navires) sur quelques cas tests :
  - ELOBEY 6 et un cargo sans nom qui partagent le MMSI 631909000
  - GUO JI 839, présent sous 3 identifiants GFW
  - LIANPENGYU828 et IB FISH 2 (pêche en zone interdite)
Écrit la réponse brute dans data/gfw/identity_explore.json et affiche un résumé.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://gateway.api.globalfishingwatch.org/v3/vessels"
UA = "gabon-maritime-intelligence/0.1 (student project; python)"
IDS = {
    "f45a63cbb-bd40-f60d-501e-60cdcf4fcc2f": "ELOBEY 6",
    "5b51cdcf7-767d-546b-8e71-34ffbbfdd892": "GUO JI 839 (a)",
    "7f6ebd243-3676-a2b4-15c6-c3770bc0c145": "GUO JI 839 (b)",
    "6bfecf185-5377-d2ad-56cd-5fd8893b3a69": "GUOJI839 (c)",
    "5451592f8-8537-1786-50c7-0703261077d5": "LIANPENGYU828",
    "5faa63400-0e34-f551-000c-c7f17b3f2438": "IB FISH 2",
}


def get(url, tok):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}", "Accept": "application/json",
                                               "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main():
    tok = os.environ.get("GFW_TOKEN", "").strip().strip("'\"")
    if not tok:
        sys.exit("GFW_TOKEN absent")
    params = [("datasets[0]", "public-global-vessel-identity:latest")]
    params += [(f"ids[{i}]", vid) for i, vid in enumerate(IDS)]
    variantes = [params + [("includes[0]", "POTENTIAL_RELATED_SELF_REPORTED_INFO")], params]
    data = None
    print(f"Interrogation de l'API Vessels pour {len(IDS)} navires (jusqu'à 1 minute)...", flush=True)
    for p in variantes:
        url = f"{BASE}?{urllib.parse.urlencode(p)}"
        try:
            data = get(url, tok)
            print("OK :", url[:160], "...")
            break
        except urllib.error.HTTPError as e:
            print(f"HTTP {e.code} : {e.read().decode(errors='replace')[:400]}", flush=True)
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"Pas de réponse de l'API : {e}", flush=True)
    if data is None:
        sys.exit("Aucune variante acceptée")
    Path("data/gfw").mkdir(parents=True, exist_ok=True)
    Path("data/gfw/identity_explore.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    entries = data.get("entries", data if isinstance(data, list) else [])
    print(f"{len(entries)} entrée(s). Clés de la 1re : {list(entries[0].keys()) if entries else '-'}")
    for e in entries:
        sr = e.get("selfReportedInfo") or []
        reg = e.get("registryInfo") or []
        print("-" * 80)
        for s in sr:
            print(f"  AIS   id={s.get('id')} nom={s.get('shipname')} mmsi={s.get('ssvid')} pavillon={s.get('flag')} "
                  f"{s.get('transmissionDateFrom', '')[:10]} -> {s.get('transmissionDateTo', '')[:10]}")
        for r in reg:
            print(f"  REGISTRE nom={r.get('shipname')} imo={r.get('imo')} pavillon={r.get('flag')} "
                  f"sources={r.get('sourceCode')}")
        print(f"  propriétaires : {[(o.get('name'), o.get('flag')) for o in (e.get('registryOwners') or [])]}")
        print(f"  autorisations : {[(a.get('sourceCode'), a.get('dateFrom', '')[:10], a.get('dateTo', '')[:10]) for a in (e.get('registryPublicAuthorizations') or [])]}")
    print("Réponse complète : data/gfw/identity_explore.json")


if __name__ == "__main__":
    main()
