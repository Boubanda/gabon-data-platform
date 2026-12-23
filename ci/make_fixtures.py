"""
Fabrique le petit jeu de données de test utilisé par la CI (ci/fixtures/), à partir des CSV locaux de data/.

Objectif : faire tourner TOUS les modèles et tests dbt en quelques secondes sur GitHub, sans accès
aux API ni à Azure. L'échantillon reste petit (quelques centaines de lignes) et garde la cohérence
des données (tous les ports, toutes sortes d'événements).

Données : IMF PortWatch (statistiques publiques) et Global Fishing Watch (CC BY-NC 4.0, attribution :
« © Global Fishing Watch », usage non commercial).

Usage : python ci/make_fixtures.py
"""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

csv.field_size_limit(10**8)
random.seed(42)                       # échantillon reproductible
OUT = Path("ci/fixtures")
OUT.mkdir(parents=True, exist_ok=True)


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        r = csv.reader(f)
        return next(r), list(r)


def write(name, header, rows):
    with open(OUT / name, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{OUT / name} : {len(rows)} lignes")


# PortWatch : tous les ports, 120 derniers jours
h, rows = read("data/portwatch_ports_gab.csv")
write("portwatch_ports_gab.csv", h, rows)
h, rows = read("data/portwatch_daily_gab.csv")
i = h.index("date")
last = max(r[i][:10] for r in rows)
start = (date.fromisoformat(last) - timedelta(days=120)).isoformat()
write("portwatch_daily_gab.csv", h, [r for r in rows if r[i][:10] >= start])

# GFW : toutes les coupures et rencontres, + un échantillon d'escales et de stationnements
h, rows = read("data/gfw_events.csv")
t = h.index("event_type")
by = {}
for r in rows:
    by.setdefault(r[t], []).append(r)
sample = by.get("gap", []) + by.get("encounter", [])
sample += random.sample(by.get("port_visit", []), min(300, len(by.get("port_visit", []))))
sample += random.sample(by.get("loitering", []), min(150, len(by.get("loitering", []))))
# Pêche : tous les événements dans une aire marine protégée (alertes « pêche en zone interdite ») + 100 au hasard
peche = by.get("fishing", [])
pi = h.index("payload")
dans_amp = [r for r in peche if '"mpa":[]' not in r[pi].replace(" ", "")]
sample += dans_amp + random.sample([r for r in peche if r not in dans_amp], min(100, len(peche) - len(dans_amp)))
write("gfw_events.csv", h, sample)

# Radar : cellules récurrentes (objets fixes) + 350 détections au hasard
if Path("data/gfw_sar.csv").exists():
    h, rows = read("data/gfw_sar.csv")
    m, la, lo = h.index("matched"), h.index("lat"), h.index("lon")
    from collections import Counter
    cnt = Counter((r[la], r[lo]) for r in rows if r[m] == "False")
    rec = [r for r in rows if r[m] == "False" and cnt[(r[la], r[lo])] >= 10]
    rest = [r for r in rows if not (r[m] == "False" and cnt[(r[la], r[lo])] >= 10)]
    write("gfw_sar.csv", h, rec + random.sample(rest, min(350, len(rest))))

# Plateformes : peu de lignes, on garde tout
if Path("data/gfw_infra.csv").exists():
    h, rows = read("data/gfw_infra.csv")
    write("gfw_infra.csv", h, rows)

# Identité des navires : une ligne par navire, on garde tout
if Path("data/gfw_identity.csv").exists():
    h, rows = read("data/gfw_identity.csv")
    write("gfw_identity.csv", h, rows)
