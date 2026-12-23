"""Identité des navires vus au Gabon : API Vessels de Global Fishing Watch (public-global-vessel-identity).

GFW crée un nouvel identifiant (vessel_id) quand un navire change de nom, de type ou cesse d'émettre son
nom : un même navire peut donc apparaître sous plusieurs identifiants. L'API Vessels regroupe ces identités AIS
dans une seule entrée et y rattache les registres officiels (IMO, propriétaires, autorisations de pêche publiques,
statut INN/IUU de Trygg Mat Tracking).

Entrée : tous les vessel_id de data/gfw_events.csv. Appels par lots de 50.
Sortie : data/gfw_identity.csv, une ligne par vessel_id, avec groupe_id (identifiant commun du navire) et les
informations du navire. Le fichier n'est pas refait s'il a moins de 7 jours (--force pour forcer).
Variable d'environnement : GFW_TOKEN.
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://gateway.api.globalfishingwatch.org/v3/vessels"
EVENTS = Path("data/gfw_events.csv")
OUT = Path("data/gfw_identity.csv")
UA = "gabon-maritime-intelligence/0.1 (student project; python)"
LOT = 50
csv.field_size_limit(10**9)


def get(params, tok):
    url = f"{BASE}?{urllib.parse.urlencode(params)}"
    for essai in range(5):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}", "Accept": "application/json",
                                                   "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and essai < 4:
                time.sleep(10 * (essai + 1))
                continue
            raise RuntimeError(f"HTTP {e.code} : {e.read().decode(errors='replace')[:400]}") from None
        except (urllib.error.URLError, TimeoutError):
            if essai < 4:
                time.sleep(10 * (essai + 1))
                continue
            raise


def dernier(liste, cle="name"):
    """Valeur la plus récente d'une liste GFW [{name|value, yearFrom, yearTo}]."""
    if not liste:
        return ""
    x = max(liste, key=lambda i: (i.get("yearTo") or 0, i.get("yearFrom") or 0))
    return x.get(cle) or ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if OUT.exists() and not args.force and time.time() - OUT.stat().st_mtime < 7 * 86400:
        print(f"{OUT} a moins de 7 jours : pas de nouvel appel (--force pour forcer).")
        return
    tok = os.environ.get("GFW_TOKEN", "").strip().strip("'\"")
    if not tok:
        sys.exit("GFW_TOKEN absent (azure/secrets.env)")
    mmsi_de = {}
    with EVENTS.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            v = json.loads(row["payload"]).get("vessel") or {}
            if v.get("id"):
                mmsi_de[v["id"]] = v.get("ssvid") or ""
    # L'API ne regroupe que les identifiants envoyés dans la MÊME requête : on garde ensemble ceux qui
    # partagent un MMSI (les candidats au regroupement), sans couper un groupe entre deux lots.
    par_mmsi = {}
    for vid, m in mmsi_de.items():
        par_mmsi.setdefault(m or vid, []).append(vid)
    lots, courant = [], []
    for m in sorted(par_mmsi):
        g = sorted(par_mmsi[m])
        if courant and len(courant) + len(g) > LOT:
            lots.append(courant)
            courant = []
        courant += g
    if courant:
        lots.append(courant)
    ids = sorted(mmsi_de)
    print(f"{len(ids)} navires à identifier, {len(lots)} appels", flush=True)

    lignes, introuvables = {}, []
    fait = 0
    for lot in lots:
        params = [("datasets[0]", "public-global-vessel-identity:latest")]
        params += [(f"ids[{i}]", v) for i, v in enumerate(lot)]
        data = get(params, tok)
        introuvables += (data.get("metadata") or {}).get("idsNotFound") or []
        for e in data.get("entries") or []:
            sr = sorted(e.get("selfReportedInfo") or [], key=lambda s: s.get("transmissionDateTo") or "")
            if not sr:
                continue
            recent = sr[-1]
            groupe = recent["id"]                        # identifiant le plus récent = identifiant du navire
            reg = e.get("registryInfo") or []
            auths = e.get("registryPublicAuthorizations") or []
            owners = e.get("registryOwners") or []
            iuu = any(((x.get("iuuStatus") or {}).get("value") or "").lower() in ("iuu", "listed", "true", "current")
                      for r in reg for x in (r.get("extraFields") or []))
            csi = (e.get("combinedSourcesInfo") or [{}])[0]
            imo = next((s.get("imo") for s in reversed(sr) if s.get("imo")), None) \
                or next((r.get("imo") for r in reg if r.get("imo")), None)
            for s in sr:
                lignes[s["id"]] = [
                    s["id"], groupe, recent.get("shipname") or "", recent.get("ssvid") or "", imo or "",
                    recent.get("callsign") or "", recent.get("flag") or "",
                    dernier(csi.get("shiptypes")), dernier(csi.get("geartypes")),
                    len(reg), "|".join(sorted({c for r in reg for c in (r.get("sourceCode") or [])})),
                    "|".join(sorted({o.get("name") or "" for o in owners if o.get("name")})),
                    len(auths), "|".join(sorted({c for a in auths for c in (a.get("sourceCode") or [])})),
                    iuu, len(sr), (sr[0].get("transmissionDateFrom") or "")[:10],
                    (recent.get("transmissionDateTo") or "")[:10]]
        fait += len(lot)
        print(f"  {fait} / {len(ids)}", flush=True)
        time.sleep(1)

    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["vessel_id", "groupe_id", "nom", "mmsi", "imo", "indicatif", "pavillon", "type_navire",
                    "engin", "nb_registres", "sources_registres", "proprietaires", "nb_autorisations",
                    "sources_autorisations", "liste_inn", "nb_identites_ais", "premiere_emission",
                    "derniere_emission", "extracted_at"])
        for r in lignes.values():
            w.writerow(r + [now])
    groupes = {r[1] for r in lignes.values()}
    multi = sum(1 for g in groupes if sum(1 for r in lignes.values() if r[1] == g) > 1)
    print(f"OK : {len(lignes)} identifiants -> {len(groupes)} navires ({multi} navires à plusieurs identités) ; "
          f"{sum(1 for r in lignes.values() if r[9])} identifiants avec registre, "
          f"{sum(1 for r in lignes.values() if r[12])} avec autorisation publique, "
          f"{sum(1 for r in lignes.values() if r[14])} sur liste INN ; introuvables : {len(introuvables)} -> {OUT}")


if __name__ == "__main__":
    main()
