"""
Génère des escales portuaires synthétiques RÉALISTES, avec des erreurs,
au format CSV (comme un export envoyé par les ports).

Usage :
    python scripts/generate_port_calls.py --rows 1000000

Réalisme :
- 5 ports gabonais, chacun spécialisé (conteneurs à Owendo, pétrole à Cap Lopez...)
- chaque navire enchaîne ses escales dans le temps (jamais deux ports à la fois)
- durées, tonnages et temps de trajet différents selon le type de navire
- un fichier source par mois (escales_AAAA_MM.csv)
- environ 5 % de lignes avec des erreurs, comme dans la vraie vie
"""
import argparse
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

START = datetime(2016, 1, 1)
END = datetime(2026, 12, 15)

# Profil de chaque type de navire
PROFILES = {
    "Container": {
        "ports": {"Owendo": 0.85, "Port-Gentil": 0.15},
        "duree_h": (12, 36),          # durée d'escale
        "tonnes": (5_000, 40_000),    # marchandises traitées
        "trajet_j": (5, 20),          # jours entre deux escales
    },
    "Cargo": {
        "ports": {"Owendo": 0.50, "Port-Gentil": 0.30, "Mayumba": 0.20},
        "duree_h": (24, 96),
        "tonnes": (3_000, 30_000),
        "trajet_j": (7, 30),
    },
    "Tanker": {
        "ports": {"Cap Lopez": 0.50, "Gamba": 0.30, "Port-Gentil": 0.20},
        "duree_h": (18, 60),
        "tonnes": (30_000, 150_000),
        "trajet_j": (10, 40),
    },
}
TYPE_WEIGHTS = {"Container": 0.35, "Cargo": 0.40, "Tanker": 0.25}

ADJ = ["Ocean", "Atlantic", "Blue", "Gabon", "Sea", "Golden", "Royal", "Northern",
       "Southern", "Silver", "Grand", "Pacific", "Coral", "Swift", "Bright", "Iron",
       "Emerald", "Crystal", "Noble", "Brave", "Eastern", "Western", "Lucky", "Star",
       "Red", "Green", "White", "Polar", "Tropical", "Global"]
NOUN = ["Explorer", "Star", "Horizon", "Pride", "Falcon", "Spirit", "Wave", "Voyager",
        "Pioneer", "Eagle", "Dolphin", "Navigator", "Trader", "Carrier", "Queen",
        "Breeze", "Harmony", "Glory", "Venture", "Mariner", "Fortune", "Dawn",
        "Phoenix", "Titan", "Crown", "Arrow", "Bay", "Current", "Express", "Light"]


def pick(weights: dict) -> str:
    return random.choices(list(weights), weights=list(weights.values()))[0]


def vessel_names():
    """Noms uniques : 'Ocean Explorer', puis 'Ocean Explorer II', 'III'..."""
    combos = [f"{a} {n}" for a in ADJ for n in NOUN]
    random.shuffle(combos)
    suffixes = ["", " II", " III", " IV", " V", " VI", " VII", " VIII", " IX", " X"]
    for s in suffixes:
        for c in combos:
            yield c + s
    i = 1
    while True:
        yield f"Vessel {i}"
        i += 1


def fmt(d):
    return d.strftime("%Y-%m-%d %H:%M") if d else ""


def inject_error(row):
    """Abîme une ligne comme le ferait une vraie saisie. Renvoie (row, dupliquer?)."""
    port, name, vtype, arr, dep, tons, src = row
    kind = random.choice(["port_ecriture", "type_ecriture", "type_absent",
                          "depart_avant", "tonnage_negatif", "tonnage_texte",
                          "date_format", "doublon"])
    if kind == "port_ecriture":
        port = port.lower() + " "
    elif kind == "type_ecriture":
        vtype = vtype.lower()
    elif kind == "type_absent":
        vtype = ""
    elif kind == "depart_avant" and dep:
        d = datetime.strptime(arr, "%Y-%m-%d %H:%M") - timedelta(hours=random.randint(1, 48))
        dep = fmt(d)
    elif kind == "tonnage_negatif":
        tons = "-" + tons
    elif kind == "tonnage_texte":
        tons = random.choice(["N/A", "inconnu", "?"])
    elif kind == "date_format":
        d = datetime.strptime(arr, "%Y-%m-%d %H:%M")
        arr = d.strftime("%d/%m/%Y %H:%M")      # format français, non standard
    return (port, name, vtype, arr, dep, tons, src), kind == "doublon"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rows", type=int, default=1_000_000)
    p.add_argument("--error-rate", type=float, default=0.05)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", default="data/port_calls.csv")
    args = p.parse_args()

    random.seed(args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    names = vessel_names()
    written = errors = vessels = 0

    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["port_name", "vessel_name", "vessel_type", "arrival_date",
                    "departure_date", "cargo_tons", "source_file"])

        while written < args.rows:
            vessels += 1
            name = next(names)
            vtype = pick(TYPE_WEIGHTS)
            prof = PROFILES[vtype]
            # Chaque navire entre en service à une date aléatoire
            t = START + timedelta(days=random.randint(0, 900), hours=random.randint(0, 23))

            while t < END and written < args.rows:
                port = pick(prof["ports"])
                arrival = t
                departure = arrival + timedelta(hours=random.randint(*prof["duree_h"]))
                if departure > END:
                    departure = None            # navire encore au port
                tons = str(random.randint(*prof["tonnes"]))
                src = f"escales_{arrival:%Y_%m}.csv"

                row = (port, name, vtype, fmt(arrival), fmt(departure), tons, src)
                duplicate = False
                if random.random() < args.error_rate:
                    row, duplicate = inject_error(row)
                    errors += 1

                w.writerow(row)
                written += 1
                if duplicate and written < args.rows:
                    w.writerow(row)
                    written += 1

                if departure is None:
                    break
                t = departure + timedelta(days=random.randint(*prof["trajet_j"]),
                                          hours=random.randint(0, 23))

    print(f"{written:,} lignes écrites dans {out}".replace(",", " "))
    print(f"{vessels:,} navires simulés".replace(",", " "))
    print(f"{errors:,} lignes avec une erreur injectée".replace(",", " "))


if __name__ == "__main__":
    main()
