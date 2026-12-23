"""
Alertes automatiques par e-mail (après dbt, chaque nuit).

Signale uniquement ce qui est NOUVEAU depuis le dernier envoi :
  - navire passé en risque « Élevé » ou « Critique » (fct_vessel_risk) ;
  - nouvelle coupure AIS ou nouvelle rencontre en mer dans la ZEE (fct_maritime_alert).
Mémoire des envois : table ops.notifications_envoyees (une même alerte n'est jamais envoyée deux fois).
Premier lancement : l'existant est enregistré comme « déjà vu » et un seul e-mail d'initialisation est envoyé.

Variables d'environnement :
  PG_HOST, PG_PORT, PG_DB, PG_USER, PG_PASSWORD, PG_SSLMODE   connexion PostgreSQL
  SMTP_USER, SMTP_PASSWORD (mot de passe d'application Gmail), NOTIFY_TO   envoi
  SMTP_HOST (smtp.gmail.com par défaut), SMTP_PORT (465), DASHBOARD_URL
Usage :
  python scripts/notify.py             envoi réel (ignoré proprement si SMTP_* absent)
  python scripts/notify.py --dry-run   aperçu dans data/notification_preview.html, rien n'est envoyé ni enregistré
"""
import argparse
import html
import os
import smtplib
import sys
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from load_raw import connect  # noqa: E402

DASHBOARD = os.environ.get(
    "DASHBOARD_URL", "https://app-gabon-dashboard.bravebeach-54da8fc8.polandcentral.azurecontainerapps.io")
TYPES = {"coupure_ais": "Coupure AIS", "rencontre_en_mer": "Rencontre en mer",
         "peche_zone_interdite": "Pêche en zone interdite"}
COULEURS = {"Critique": "#dc2626", "Élevé": "#ea580c"}


def fetch(cur, sql):
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def collect(cur):
    cur.execute("""
        create schema if not exists ops;
        create table if not exists ops.notifications_envoyees (
            cle text primary key, type text not null, envoye_le timestamptz not null default now());""")
    cur.execute("select count(*) from ops.notifications_envoyees")
    premier = cur.fetchone()[0] == 0
    risques = fetch(cur, """
        select 'risk:' || r.vessel_id || ':' || r.niveau_risque as cle, r.nom_navire, r.mmsi, r.pavillon,
               r.categorie_navire, r.score_risque, r.niveau_risque, r.motifs
        from dbt_marts.fct_vessel_risk r
        where r.niveau_risque in ('Élevé', 'Critique')
          and not exists (select 1 from ops.notifications_envoyees n
                          where n.cle = 'risk:' || r.vessel_id || ':' || r.niveau_risque)
        order by r.score_risque desc""")
    alertes = fetch(cur, """
        select 'alert:' || a.event_id as cle, a.type_alerte, a.debut, a.duree_h, a.distance_cote_km,
               a.latitude, a.longitude, v.nom_navire, v.mmsi, v.pavillon, v.categorie_navire,
               r.nom_navire as nom_navire_rencontre, a.detail
        from dbt_marts.fct_maritime_alert a
        join dbt_marts.dim_vessel v using (vessel_id)
        left join dbt_marts.dim_vessel r on r.vessel_id = a.navire_rencontre_id
        where a.type_alerte in ('coupure_ais', 'rencontre_en_mer', 'peche_zone_interdite')
          and not exists (select 1 from ops.notifications_envoyees n where n.cle = 'alert:' || a.event_id)
        order by a.debut desc""")
    cur.execute("select to_regclass('dbt_marts.fct_sar_detection') is not null")
    fantomes = []
    if cur.fetchone()[0]:
        fantomes = fetch(cur, """
            select 'sar:' || d.detection_id as cle, d.date_detection, d.latitude, d.longitude,
                   d.nb_detections, d.distance_port_km
            from dbt_marts.fct_sar_detection d
            where d.priorite_haute
              and not exists (select 1 from ops.notifications_envoyees n where n.cle = 'sar:' || d.detection_id)
            order by d.date_detection desc""")
    # Première fois que le radar est disponible : l'historique radar est enregistré sans être envoyé,
    # pour ne pas recevoir d'un coup toutes les détections des 12 derniers mois.
    cur.execute("select count(*) from ops.notifications_envoyees where type = 'radar'")
    if fantomes and not premier and cur.fetchone()[0] == 0:
        cur.executemany("insert into ops.notifications_envoyees (cle, type) values (%s, 'radar') on conflict do nothing",
                        [(f_["cle"],) for f_ in fantomes])
        print(f"Radar : {len(fantomes)} détection(s) historique(s) enregistrée(s) comme point de départ (sans envoi).")
        fantomes = []
    # Même principe pour la pêche en zone interdite, ajoutée après coup : l'historique sert de point de départ.
    cur.execute("select count(*) from ops.notifications_envoyees where type = 'peche'")
    peches = [a for a in alertes if a["type_alerte"] == "peche_zone_interdite"]
    if peches and not premier and cur.fetchone()[0] == 0:
        cur.executemany("insert into ops.notifications_envoyees (cle, type) values (%s, 'peche') on conflict do nothing",
                        [(a["cle"],) for a in peches])
        print(f"Pêche en zone interdite : {len(peches)} épisode(s) historique(s) enregistré(s) comme point de départ "
              f"(sans envoi).")
        alertes = [a for a in alertes if a["type_alerte"] != "peche_zone_interdite"]
    return premier, risques, alertes, fantomes


def nom(x):
    return html.escape(x or "(sans nom)")


def build_html(premier, risques, alertes, fantomes=()):
    td = "padding:6px 10px;border-bottom:1px solid #e2e8f0;font-size:13px"
    th = td + ";background:#f1f5f9;text-align:left;color:#334155"
    parts = [f"""<div style="font-family:Arial,sans-serif;color:#0f172a;max-width:760px">
<div style="background:#0f2a44;color:#fff;padding:16px 20px;border-radius:10px">
  <div style="font-size:20px;font-weight:bold">⚓ Gabon Maritime Intelligence</div>
  <div style="color:#94a3b8;font-size:13px">{'Initialisation des alertes' if premier else 'Nouvelles alertes'} —
  {datetime.now(timezone.utc):%d/%m/%Y}</div></div>"""]
    if premier:
        parts.append(f"""<p>Les alertes automatiques sont activées. La situation actuelle a été enregistrée comme point de départ :
<b>{len(risques)}</b> navire(s) en risque élevé ou critique, <b>{len(alertes)}</b> coupure(s) AIS ou rencontre(s) en mer
et <b>{len(fantomes)}</b> détection(s) radar de navires sans AIS en mer.
Les prochains e-mails ne signaleront que les <b>nouveautés</b>.</p>""")
    if risques:
        parts.append(f"<h3 style='color:#0f2a44'>🎯 Navires à risque {'(situation actuelle)' if premier else '(nouveaux)'}</h3>"
                     f"<table style='border-collapse:collapse;width:100%'><tr><th style='{th}'>Navire</th>"
                     f"<th style='{th}'>Score</th><th style='{th}'>Motifs</th></tr>")
        for r in risques[:20]:
            c = COULEURS.get(r["niveau_risque"], "#334155")
            parts.append(f"<tr><td style='{td}'><b>{nom(r['nom_navire'])}</b><br><span style='color:#64748b'>"
                         f"{html.escape(r['pavillon'] or '?')} · MMSI {r['mmsi']} · {html.escape(r['categorie_navire'])}</span></td>"
                         f"<td style='{td};color:{c};font-weight:bold'>{r['score_risque']}/100<br>{r['niveau_risque']}</td>"
                         f"<td style='{td}'>{html.escape(r['motifs'] or '')}</td></tr>")
        parts.append("</table>")
    if alertes and not premier:
        parts.append(f"<h3 style='color:#0f2a44'>🚨 Nouvelles alertes en mer ({len(alertes)})</h3>"
                     f"<table style='border-collapse:collapse;width:100%'><tr><th style='{th}'>Date</th>"
                     f"<th style='{th}'>Type</th><th style='{th}'>Navire</th><th style='{th}'>Détail</th></tr>")
        for a in alertes[:30]:
            det = f"{a['duree_h']:.0f} h · {a['distance_cote_km'] or 0:.0f} km de la côte"
            if a["nom_navire_rencontre"]:
                det += f" · avec {nom(a['nom_navire_rencontre'])}"
            if a["type_alerte"] == "peche_zone_interdite" and a.get("detail"):
                det += f" · <b>{html.escape(a['detail'])}</b>"
            parts.append(f"<tr><td style='{td}'>{a['debut']:%d/%m/%Y %H:%M}</td><td style='{td}'>{TYPES[a['type_alerte']]}</td>"
                         f"<td style='{td}'><b>{nom(a['nom_navire'])}</b> ({html.escape(a['pavillon'] or '?')})</td>"
                         f"<td style='{td}'>{det}<br><span style='color:#64748b'>{a['latitude']}, {a['longitude']}</span></td></tr>")
        parts.append("</table>")
    if fantomes and not premier:
        parts.append(f"<h3 style='color:#0f2a44'>🛰️ Navires sans AIS détectés par radar ({len(fantomes)})</h3>"
                     f"<table style='border-collapse:collapse;width:100%'><tr><th style='{th}'>Date</th>"
                     f"<th style='{th}'>Position</th><th style='{th}'>Port le plus proche</th></tr>")
        for f_ in fantomes[:20]:
            parts.append(f"<tr><td style='{td}'>{f_['date_detection']:%d/%m/%Y}</td>"
                         f"<td style='{td}'>{f_['latitude']}, {f_['longitude']}</td>"
                         f"<td style='{td}'>{f_['distance_port_km']:.0f} km</td></tr>")
        parts.append("</table><p style='color:#64748b;font-size:12px'>Radar Sentinel-1 : navire présent mais aucun "
                     "signal AIS correspondant (hors ports, plateformes et objets fixes).</p>")
    parts.append(f"""<p style="margin-top:18px"><a href="{DASHBOARD}" style="background:#14b8a6;color:#fff;padding:10px 16px;
border-radius:8px;text-decoration:none;font-weight:bold">Ouvrir le tableau de bord</a></p>
<p style="color:#64748b;font-size:11px">Signaux calculés à partir des événements AIS de Global Fishing Watch (estimations
« apparentes », ~72 h de retard) : à investiguer, ce ne sont pas des preuves d'infraction. © Global Fishing Watch.</p></div>""")
    return "\n".join(parts)


def send(subject, body_html, body_text):
    user, pwd, dest = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD"), os.environ.get("NOTIFY_TO")
    if not (user and pwd and dest):
        print("SMTP_USER / SMTP_PASSWORD / NOTIFY_TO absents : envoi ignoré.")
        return False
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, f"Gabon Maritime Intelligence <{user}>", dest
    msg.set_content(body_text)
    msg.add_alternative(body_html, subtype="html")
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "465")),
                          timeout=30) as s:
        s.login(user, pwd.strip().strip("'\"").replace(" ", ""))
        s.send_message(msg)
    print(f"E-mail envoyé à {dest} : {subject}")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    conn = connect()
    try:
        with conn.cursor() as cur:
            premier, risques, alertes, fantomes = collect(cur)
            print(f"Nouveautés : {len(risques)} navire(s) à risque, {len(alertes)} alerte(s) en mer, "
                  f"{len(fantomes)} navire(s) fantôme(s) radar"
                  f"{' (premier lancement)' if premier else ''}")
            if not premier and not risques and not alertes and not fantomes:
                print("Rien de nouveau : pas d'e-mail.")
                conn.commit()
                return
            if premier:
                subject = "⚓ Alertes maritimes activées (Gabon)"
            else:
                bits = []
                if risques:
                    bits.append(f"{len(risques)} navire(s) à risque")
                if alertes:
                    bits.append(f"{len(alertes)} alerte(s) en mer")
                if fantomes:
                    bits.append(f"{len(fantomes)} navire(s) sans AIS (radar)")
                subject = "🚨 Gabon maritime : " + ", ".join(bits)
            body = build_html(premier, risques, alertes, fantomes)
            text = (f"{subject}\n\nNavires à risque : {len(risques)}\nAlertes en mer : {len(alertes)}\n\n"
                    f"Détail : {DASHBOARD}\n")
            if args.dry_run:
                out = Path("data/notification_preview.html")
                out.parent.mkdir(exist_ok=True)
                out.write_text(body, encoding="utf-8")
                print(f"Aperçu écrit dans {out} (rien n'a été envoyé ni enregistré). Sujet : {subject}")
                conn.rollback()
                return
            if send(subject, body, text):
                cur.executemany("insert into ops.notifications_envoyees (cle, type) values (%s, %s) on conflict do nothing",
                                [(r["cle"], "risque") for r in risques] + [(a["cle"], "peche" if a["type_alerte"] == "peche_zone_interdite" else "alerte")
                                                                                 for a in alertes]
                                + [(f_["cle"], "radar") for f_ in fantomes])
            conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
