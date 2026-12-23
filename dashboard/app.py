"""
Gabon Maritime Intelligence — tableau de bord

Lit les tables dbt (dbt_marts, dbt_referentiel, dbt_staging) : escales, navires, alertes, trafic.
Sources : Global Fishing Watch (événements AIS, ~72 h de retard) et IMF PortWatch.
Lancement : docker compose up -d --build dashboard  ->  http://localhost:8501
"""
import json
import os
from pathlib import Path

import folium
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from folium.plugins import HeatMap
from sqlalchemy import create_engine, text
from streamlit_folium import st_folium

st.set_page_config(page_title="Gabon Maritime Intelligence", page_icon="⚓", layout="wide",
                   initial_sidebar_state="expanded")

# ------------------------------------------------------------------ identité visuelle
TEAL, NAVY, CARD, MUTED = "#14b8a6", "#0b1220", "#111c31", "#94a3b8"
ALERTS = {  # code -> (libellé, couleur)
    "coupure_ais": ("Coupure AIS", "#ef4444"),
    "rencontre_en_mer": ("Rencontre en mer", "#f59e0b"),
    "stationnement_prolonge": ("Stationnement prolongé", "#3b82f6"),
    "peche_zone_interdite": ("Pêche en zone interdite", "#ec4899"),
}
ZONE_COLORS = {"Port-Gentil": "#14b8a6", "Libreville-Owendo": "#38bdf8",
               "Terminaux pétroliers sud": "#f59e0b", "Terminaux pétroliers offshore": "#a78bfa"}
CAT_COLORS = {"Cargo / marchandises": "#38bdf8", "Passagers": "#f472b6",
              "Autre (offshore, remorqueur, service)": "#14b8a6", "Pêche": "#f59e0b",
              "Transporteur frigorifique": "#ef4444", "Engin de pêche (balise)": "#64748b",
              "Inconnu / autre": "#475569"}

st.markdown(f"""
<style>
  #MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{display: none;}}
  .block-container {{padding-top: 1.2rem; padding-bottom: 1rem; max-width: 1500px;}}
  .gmi-header {{display:flex; align-items:center; gap:16px; padding:18px 24px; margin-bottom:18px;
     border-radius:14px; background:linear-gradient(120deg,#0f2a44 0%,#0b1f33 55%,#0a3a3a 100%);
     border:1px solid #1e3a5f;}}
  .gmi-header h1 {{font-size:1.55rem; margin:0; color:#f8fafc; letter-spacing:.3px;}}
  .gmi-header p {{margin:2px 0 0 0; color:{MUTED}; font-size:.9rem;}}
  .gmi-badge {{margin-left:auto; text-align:right; color:{MUTED}; font-size:.8rem; line-height:1.5;}}
  .gmi-badge b {{color:{TEAL};}}
  .kpi {{background:{CARD}; border:1px solid #1e2d4a; border-radius:12px; padding:14px 18px; height:100%;}}
  .kpi .lbl {{color:{MUTED}; font-size:.78rem; text-transform:uppercase; letter-spacing:.6px;}}
  .kpi .val {{color:#f8fafc; font-size:1.75rem; font-weight:700; margin-top:4px;}}
  .kpi .dlt {{font-size:.8rem; margin-top:2px;}}
  .up {{color:#22c55e;}} .down {{color:#ef4444;}} .flat {{color:{MUTED};}}
  .section {{color:#f1f5f9; font-size:1.05rem; font-weight:600; margin:10px 0 4px 0;
     border-left:3px solid {TEAL}; padding-left:10px;}}
  .note {{color:{MUTED}; font-size:.8rem;}}
  [data-testid="stSidebar"] {{background:#0d172a; border-right:1px solid #1e2d4a;}}
  button[data-baseweb="tab"] {{font-size:.95rem;}}
</style>""", unsafe_allow_html=True)

# La page est en français : on le déclare et on interdit la traduction automatique du navigateur
# (elle transformait « Couches » en « Canapés »...).
components.html("""<script>
const d = window.parent.document;
d.documentElement.lang = "fr";
d.documentElement.setAttribute("translate", "no");
d.documentElement.classList.add("notranslate");
if (!d.querySelector('meta[name="google"]')) {
  const m = d.createElement("meta"); m.name = "google"; m.content = "notranslate"; d.head.appendChild(m);
}
</script>""", height=0)

LOGO = f"""<svg width="44" height="44" viewBox="0 0 64 64" fill="none">
<circle cx="32" cy="32" r="30" stroke="{TEAL}" stroke-width="3"/>
<circle cx="32" cy="16" r="4.5" stroke="#e2e8f0" stroke-width="3"/>
<path d="M32 21v26M22 28h20" stroke="#e2e8f0" stroke-width="3" stroke-linecap="round"/>
<path d="M16 38c3 8 9 12 16 12s13-4 16-12" stroke="#e2e8f0" stroke-width="3" stroke-linecap="round"/>
<path d="M10 52c4 0 4-3 8-3s4 3 8 3 4-3 8-3 4 3 8 3 4-3 8-3 4 3 8 3" stroke="{TEAL}" stroke-width="2.5"/>
</svg>"""


MOIS_FR = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def axe_mois_fr(fig, dates):
    """Remplace les libellés anglais de Plotly (« May 2026 ») par des mois en français."""
    mois = sorted(pd.to_datetime(pd.Series(dates)).dt.to_period("M").dt.to_timestamp().unique())
    if mois:
        fig.update_xaxes(tickvals=mois, ticktext=[f"{MOIS_FR[m.month - 1]} {str(m.year)[2:]}" for m in mois])
    return fig


def plot_style(fig, height=340):
    fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      height=height, margin=dict(l=10, r=10, t=10, b=10), font=dict(color="#cbd5e1"),
                      legend=dict(orientation="h", y=-0.18, x=0, title=None), hovermode="x unified")
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#1e2d4a")
    return fig


# ------------------------------------------------------------------ données
@st.cache_resource
def engine():
    url = (f"postgresql+psycopg2://{os.environ['DB_USER']}:{os.environ['DB_PASSWORD']}"
           f"@{os.environ.get('DB_HOST', 'localhost')}:{os.environ.get('DB_PORT', '5432')}"
           f"/{os.environ['DB_NAME']}")
    ssl = os.environ.get("DB_SSLMODE")
    return create_engine(url, connect_args={"sslmode": ssl} if ssl else {})


@st.cache_data(ttl=900, show_spinner="Chargement des données maritimes…")
def load():
    def q(sql):
        with engine().connect() as c:
            return pd.read_sql(text(sql), c)
    visits = q("""select f.*, v.nom_navire, v.pavillon, v.categorie_navire, v.mmsi
                  from dbt_marts.fct_gfw_port_visit f join dbt_marts.dim_vessel v using (vessel_id)""")
    alerts = q("""select a.*, v.nom_navire, v.pavillon, v.categorie_navire, v.mmsi,
                         r.nom_navire as nom_navire_rencontre
                  from dbt_marts.fct_maritime_alert a join dbt_marts.dim_vessel v using (vessel_id)
                  left join dbt_marts.dim_vessel r on r.vessel_id = a.navire_rencontre_id""")
    monthly = q("select * from dbt_marts.agg_gfw_port_mensuel")
    vessels = q("select * from dbt_marts.dim_vessel")
    ports = q("select * from dbt_referentiel.gfw_ports_gabon")
    density = q("""select latitude, longitude from dbt_staging.stg_gfw__events
                   where in_zee_gabon and event_type in ('loitering', 'port_visit')""")
    for df in (visits, alerts):
        df["debut"] = pd.to_datetime(df["debut"], utc=True).dt.tz_convert(None)
        df["fin"] = pd.to_datetime(df["fin"], utc=True).dt.tz_convert(None)
    visits["date_arrivee"] = pd.to_datetime(visits["date_arrivee"])
    monthly["mois"] = pd.to_datetime(monthly["mois"])
    alerts["type_libelle"] = alerts["type_alerte"].map(lambda t: ALERTS[t][0])
    for df in (visits, alerts, vessels):
        df["nom_navire"] = df["nom_navire"].fillna("(sans nom)")
    # position de référence de chaque port = médiane des positions d'escale
    pos = visits.groupby("gfw_port_id")[["latitude", "longitude"]].median().reset_index()
    ports = ports.merge(pos, on="gfw_port_id", how="left")
    return visits, alerts, monthly, vessels, ports, density


@st.cache_data(ttl=900)
def load_risk():
    # Si la table n'existe pas encore, l'exception remonte et Streamlit NE met PAS le résultat en cache :
    # le score apparaîtra dès qu'il sera calculé, sans attendre l'expiration du cache.
    with engine().connect() as c:
        r = pd.read_sql(text("select * from dbt_marts.fct_vessel_risk"), c)
    r["nom_navire"] = r["nom_navire"].fillna("(sans nom)")
    return r


@st.cache_data(ttl=900)
def load_sar():
    # Même principe que load_risk : une table absente lève une exception, qui n'est pas mise en cache.
    with engine().connect() as c:
        det = pd.read_sql(text("select * from dbt_marts.fct_sar_detection"), c)
        mois = pd.read_sql(text("select * from dbt_marts.agg_sar_mensuel order by mois"), c)
    det["date_detection"] = pd.to_datetime(det["date_detection"])
    mois["mois"] = pd.to_datetime(mois["mois"])
    return det, mois


@st.cache_data(ttl=900)
def load_identite():
    with engine().connect() as c:
        return pd.read_sql(text("select * from dbt_marts.dim_navire_identite"), c)


@st.cache_data(ttl=900)
def load_amp():
    with engine().connect() as c:
        df = pd.read_sql(text("select * from dbt_marts.fct_peche_aire_protegee"), c)
    df["debut"] = pd.to_datetime(df["debut"], utc=True).dt.tz_convert(None)
    return df


@st.cache_data(ttl=3600)
def load_plateformes():
    with engine().connect() as c:
        return pd.read_sql(text("select * from dbt_marts.dim_plateforme_offshore"), c)


try:
    visits, alerts, monthly, vessels, ports, density = load()
    try:
        sar, sar_mois = load_sar()
    except Exception:          # radar pas encore ingéré dans cette base
        sar, sar_mois = pd.DataFrame(), pd.DataFrame()
    try:
        plateformes = load_plateformes()
    except Exception:
        plateformes = pd.DataFrame()
    try:
        amp = load_amp()
    except Exception:
        amp = pd.DataFrame()
    try:
        identite = load_identite()
    except Exception:
        identite = pd.DataFrame()
    try:
        risk = load_risk()
    except Exception:          # modèle pas encore construit dans cette base
        risk = pd.DataFrame(columns=["vessel_id", "score_risque", "niveau_risque", "motifs"])
except Exception as e:
    st.error(f"Impossible de lire les tables dbt : {e}")
    st.stop()

DATA_END = visits["fin"].max()

# ------------------------------------------------------------------ en-tête
st.markdown(f"""<div class="gmi-header notranslate" translate="no">{LOGO}
  <div><h1>Gabon Maritime Intelligence</h1>
  <p>Trafic portuaire et activité des navires dans la zone économique exclusive du Gabon</p></div>
  <div class="gmi-badge">Données au <b>{DATA_END:%d/%m/%Y}</b><br/>
  Sources : Global Fishing Watch · IMF PortWatch</div></div>""", unsafe_allow_html=True)

# ------------------------------------------------------------------ filtres
with st.sidebar:
    st.markdown("### ⚙️ Filtres")
    dmin, dmax = visits["date_arrivee"].min().date(), visits["date_arrivee"].max().date()
    defaut = max(dmin, (DATA_END - pd.Timedelta(days=365)).date())
    periode = st.date_input("Période", value=(defaut, dmax), min_value=dmin, max_value=dmax, format="DD/MM/YYYY")
    all_zones = list(ZONE_COLORS)
    zones = st.multiselect("Zones portuaires", all_zones, default=all_zones)
    all_cats = [c for c in CAT_COLORS if c in set(vessels["categorie_navire"])]
    cats = st.multiselect("Catégories de navires", all_cats,
                          default=[c for c in all_cats if c != "Engin de pêche (balise)"])
    longs = st.toggle("Inclure les séjours > 30 jours", value=False,
                      help="Navires désarmés, en réparation ou servant de stockage flottant.")
    st.markdown("---")
    st.markdown(f"<span class='note'>Les événements Global Fishing Watch sont des estimations "
                f"algorithmiques (« apparentes »). Les alertes sont des signaux à investiguer, "
                f"pas des preuves d'infraction.</span>", unsafe_allow_html=True)

d1, d2 = (periode if isinstance(periode, tuple) and len(periode) == 2 else (dmin, dmax))
d1, d2 = pd.Timestamp(d1), pd.Timestamp(d2) + pd.Timedelta(days=1)

v = visits[visits["debut"].between(d1, d2) & visits["zone_portuaire"].isin(zones)
           & visits["categorie_navire"].isin(cats)]
if not longs:
    v = v[~v["sejour_long"]]
a = alerts[alerts["debut"].between(d1, d2) & alerts["categorie_navire"].isin(cats)]

# ------------------------------------------------------------------ indicateurs (30 j vs 30 j précédents)
def window(df, days_from, days_to):
    return df[(df["debut"] > DATA_END - pd.Timedelta(days=days_from))
              & (df["debut"] <= DATA_END - pd.Timedelta(days=days_to))]


base_v = visits[visits["zone_portuaire"].isin(zones) & visits["categorie_navire"].isin(cats) & ~visits["sejour_long"]]
base_a = alerts[alerts["categorie_navire"].isin(cats)]
cur_v, prev_v = window(base_v, 30, 0), window(base_v, 60, 30)
cur_a, prev_a = window(base_a, 30, 0), window(base_a, 60, 30)


def kpi(col, label, value, prev=None, fmt="{:,.0f}", inverse=False, suffix=""):
    if prev:
        pct = (value - prev) / prev * 100
        good = pct >= 0 if not inverse else pct <= 0
        cls = "flat" if abs(pct) < 1 else ("up" if good else "down")
        arrow = "→" if abs(pct) < 1 else ("↑" if pct > 0 else "↓")
        pct_txt = "0 %" if abs(pct) < 0.5 else f"{pct:+.0f} %".replace("-", "−")
        dlt = f"<div class='dlt {cls}'>{arrow} {pct_txt} vs 30 j précédents</div>"
    else:
        dlt = "<div class='dlt flat'>&nbsp;</div>"
    txt = fmt.format(value).replace(",", " ").replace(".", ",") + suffix
    col.markdown(f"<div class='kpi'><div class='lbl'>{label}</div><div class='val'>{txt}</div>{dlt}</div>",
                 unsafe_allow_html=True)


st.markdown("<div class='section'>Les 30 derniers jours</div>", unsafe_allow_html=True)
k = st.columns(5)
kpi(k[0], "Escales", len(cur_v), len(prev_v))
kpi(k[1], "Navires distincts", cur_v["vessel_id"].nunique(), prev_v["vessel_id"].nunique())
med_c, med_p = cur_v["duree_h"].median(), prev_v["duree_h"].median()
kpi(k[2], "Durée médiane d'escale", med_c if pd.notna(med_c) else 0, med_p if pd.notna(med_p) else None,
    fmt="{:.1f}", suffix=" h", inverse=True)
kpi(k[3], "Alertes en mer", len(cur_a), len(prev_a), inverse=True)
kpi(k[4], "Coupures AIS", (cur_a["type_alerte"] == "coupure_ais").sum(),
    (prev_a["type_alerte"] == "coupure_ais").sum(), inverse=True)
st.write("")

tab_map, tab_traffic, tab_alerts, tab_radar, tab_risk, tab_vessel = st.tabs(
    ["🗺️  Carte maritime", "📊  Trafic portuaire", "🚨  Alertes", "🛰️  Radar", "🎯  Risque navires", "🚢  Fiche navire"])

SAR_COLORS = {"En mer": "#a855f7", "Zone offshore": "#64748b", "Objet fixe probable": "#94a3b8",
              "Bande côtière": "#bfa6d9", "Zone portuaire": "#cbd5e1", "Identifié (AIS)": "#14b8a6"}


def passages_radar(df):
    """Dates de passage du satellite dans la période, de la plus récente à la plus ancienne."""
    if not len(df):
        return []
    return sorted(df.loc[df["date_detection"].between(d1, d2), "date_detection"].dt.normalize().unique(),
                  reverse=True)

NIVEAUX = {"Critique": "#ef4444", "Élevé": "#f97316", "Modéré": "#f59e0b", "Faible": "#22c55e"}


# ------------------------------------------------------------------ carte
GABON = json.loads((Path(__file__).parent / "geo" / "gabon.geojson").read_text(encoding="utf-8"))
GABON_BOUNDS = [[-4.3, 7.6], [2.4, 14.6]]   # le pays + sa façade maritime


def base_map(center=(-0.95, 11.1), zoom=6.25, fond="Clair", fit_gabon=True):
    m = folium.Map(location=center, zoom_start=zoom, tiles=None, control_scale=True, prefer_canvas=True,
                   zoom_snap=0.25, zoom_delta=0.5)
    fonds = {
        "Satellite": ("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                      "Imagerie © Esri, Maxar, Earthstar Geographics"),
        "Sombre": ("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/"
                   "MapServer/tile/{z}/{y}/{x}", "© Esri, HERE, Garmin, OpenStreetMap contributors"),
        "Clair": ("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/"
                  "MapServer/tile/{z}/{y}/{x}", "© Esri, HERE, Garmin, OpenStreetMap contributors"),
    }
    for name, (url, attr) in fonds.items():
        folium.TileLayer(url, attr=attr, name=f"Fond : {name}", show=(name == fond), overlay=False).add_to(m)
    # noms de villes et frontières par-dessus le fond choisi
    ref = {"Satellite": "Reference/World_Boundaries_and_Places",
           "Clair": "Canvas/World_Light_Gray_Reference",
           "Sombre": "Canvas/World_Dark_Gray_Reference"}[fond]
    folium.TileLayer(f"https://server.arcgisonline.com/ArcGIS/rest/services/{ref}/MapServer/tile/{{z}}/{{y}}/{{x}}",
                     attr="© Esri", name="Villes et frontières", overlay=True, show=True).add_to(m)
    folium.TileLayer("https://tiles.openseamap.org/seamark/{z}/{x}/{y}.png", attr="© OpenSeaMap",
                     name="Balisage nautique (OpenSeaMap)", overlay=True, show=False).add_to(m)
    folium.GeoJson(GABON, name="Gabon", tooltip="Gabon",
                   style_function=lambda _: {"color": TEAL, "weight": 2.5, "fillColor": TEAL,
                                             "fillOpacity": 0.07}).add_to(m)
    if fit_gabon:
        m.fit_bounds(GABON_BOUNDS)
    return m


LABEL_LEFT = {"Terminaux pétroliers offshore", "Port-Gentil"}   # étiquettes côté mer pour éviter les chevauchements
LABEL_SHORT = {"Terminaux pétroliers sud": "Terminaux sud", "Terminaux pétroliers offshore": "Terminaux offshore"}


def label(text_, color, left=False):
    """Étiquette discrète à côté d'un point (nom de la zone + nombre d'escales)."""
    w = 175
    anchor = (w + 12, 10) if left else (-12, 10)
    align = "right" if left else "left"
    border = f"border-{'right' if left else 'left'}:3px solid {color}"
    return folium.DivIcon(icon_size=(w, 20), icon_anchor=anchor, html=(
        f"<div class='notranslate' translate='no' style='text-align:{align}'><span style='font:600 11px sans-serif;"
        f"color:#0f172a;background:rgba(255,255,255,.9);{border};border-radius:4px;padding:2px 6px;"
        f"white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.35)'>{text_}</span></div>"))


def alert_popup(r):
    dist = f"{r.distance_cote_km:.0f}" if pd.notna(r.distance_cote_km) else "?"
    autre = f"<br/>Navire rencontré : <b>{r.nom_navire_rencontre}</b>" if pd.notna(r.nom_navire_rencontre) else ""
    if r.type_alerte == "peche_zone_interdite" and pd.notna(r.detail):
        autre = f"<br/>Aire protégée : <b>{r.detail}</b><br/><span style='color:#64748b'>Pêche apparente (GFW), à vérifier</span>"
    return (f"<div style='font-family:sans-serif;font-size:12px;min-width:220px'>"
            f"<b style='color:{ALERTS[r.type_alerte][1]}'>{r.type_libelle}</b><br/>"
            f"<b>{r.nom_navire}</b> · {r.pavillon or '?'} · MMSI {r.mmsi}<br/>{r.categorie_navire}<br/>"
            f"Début : {r.debut:%d/%m/%Y %H:%M} · durée {r.duree_h:.0f} h<br/>"
            f"Distance de la côte : {dist} km{autre}</div>")


with tab_map:
    c_opt, c_map = st.columns([1, 4])
    with c_opt:
        st.markdown("<div class='section'>Couches</div>", unsafe_allow_html=True)
        fond = st.radio("Fond de carte", ["Clair", "Satellite", "Sombre"], horizontal=False)
        vue_ports = st.radio("Ports", ["Par zone portuaire", "Détail par port", "Masquer"],
                             help="« Par zone » regroupe les ports voisins (ex. Owendo + Libreville) "
                                  "pour une carte lisible.")
        show_heat = st.checkbox("Densité d'activité", value=False)
        show_flows = st.checkbox("Liaisons entre ports", value=False)
        show_dark = st.checkbox("Navires fantômes (radar, en mer)", value=len(sar) > 0,
                                help="Détections radar sans AIS, au large : loin des ports, de la côte, "
                                     "des plateformes et des objets fixes.")
        show_infra = st.checkbox("Plateformes offshore", value=len(plateformes) > 0,
                                 help="Structures fixes en mer détectées par satellite (Global Fishing Watch).")
        passages = passages_radar(sar)
        choix_passage = None
        if show_dark and passages:
            CUMUL = "Toute la période (cumul)"
            choix_passage = st.selectbox(
                "Passage satellite", [CUMUL] + [pd.Timestamp(x) for x in passages], index=1,
                format_func=lambda x: x if isinstance(x, str) else f"{x:%d/%m/%Y}"
                + (" (dernier)" if x == passages[0] else ""),
                help="Le satellite radar prend une « photo » tous les 2 à 3 jours environ. Par défaut : "
                     "la plus récente. « Cumul » superpose toutes les photos de la période.")
        alert_types = st.multiselect("Alertes", list(ALERTS), default=["coupure_ais", "rencontre_en_mer", "peche_zone_interdite"],
                                     format_func=lambda t: ALERTS[t][0])
        st.markdown("<span class='note'>Cliquez sur un port ou une alerte pour le détail. "
                    "Le sélecteur en haut à droite de la carte active ou masque chaque couche.</span>",
                    unsafe_allow_html=True)
    m = base_map(fond=fond)
    if show_heat and len(density):
        fg = folium.FeatureGroup(name="Densité d'activité (escales et stationnements)")
        HeatMap(density[["latitude", "longitude"]].astype(float).values.tolist(), radius=11, blur=14,
                min_opacity=0.25, gradient={0.2: "#1e3a8a", 0.45: "#0ea5e9", 0.7: "#14b8a6", 1: "#fde047"}
                ).add_to(fg)
        fg.add_to(m)
    if show_flows and len(v):
        seq = v.sort_values(["vessel_id", "debut"])[["vessel_id", "gfw_port_id"]].copy()
        seq["suivant"] = seq.groupby("vessel_id")["gfw_port_id"].shift(-1)
        od = seq.dropna().query("gfw_port_id != suivant")
        od = od.assign(paire=[tuple(sorted(x)) for x in zip(od["gfw_port_id"], od["suivant"])])
        flows = od.groupby("paire").size().reset_index(name="trajets")
        p = ports.set_index("gfw_port_id")
        fg = folium.FeatureGroup(name="Liaisons entre ports")
        mx = max(flows["trajets"].max(), 1) if len(flows) else 1
        for r in flows.itertuples():
            a_, b_ = r.paire
            if a_ in p.index and b_ in p.index and pd.notna(p.loc[a_, "latitude"]) and pd.notna(p.loc[b_, "latitude"]):
                folium.PolyLine([(p.loc[a_, "latitude"], p.loc[a_, "longitude"]),
                                 (p.loc[b_, "latitude"], p.loc[b_, "longitude"])],
                                weight=1.5 + 9 * r.trajets / mx, color="#fbbf24", opacity=0.75,
                                tooltip=f"{p.loc[a_, 'port_name']} ↔ {p.loc[b_, 'port_name']} : {r.trajets} trajets"
                                ).add_to(fg)
        fg.add_to(m)
    if vue_ports != "Masquer" and len(v):
        fg = folium.FeatureGroup(name="Ports")
        key = "zone_portuaire" if vue_ports == "Par zone portuaire" else "gfw_port_id"
        stats = (v.merge(ports[["gfw_port_id", "port_name", "type_site"]], on="gfw_port_id")
                  .groupby(key).agg(lat=("latitude", "median"), lon=("longitude", "median"),
                                    escales=("event_id", "count"), navires=("vessel_id", "nunique"),
                                    duree=("duree_h", "median"), zone=("zone_portuaire", "first"),
                                    ports_=("port_name", lambda x: ", ".join(sorted(set(x)))))
                  .reset_index())
        mx = stats["escales"].max()
        for r in stats.itertuples():
            color = ZONE_COLORS.get(r.zone, TEAL)
            radius = 6 + 9 * (r.escales / mx) ** 0.5          # 6 à 15 px : visible sans masquer la côte
            nom = r.zone if key == "zone_portuaire" else r.ports_
            esc = f"{r.escales:,}".replace(",", " ")
            popup = (f"<div style='font-family:sans-serif;font-size:12px;min-width:200px'><b>{nom}</b><br/>"
                     f"Ports : {r.ports_}<br/>{esc} escales · {r.navires} navires<br/>"
                     f"Durée médiane d'escale : {r.duree:.0f} h</div>")
            folium.CircleMarker((r.lat, r.lon), radius=radius, color="#ffffff", weight=2, fill=True,
                                fill_color=color, fill_opacity=0.9, tooltip=f"{nom} — {r.escales} escales",
                                popup=folium.Popup(popup, max_width=280)).add_to(fg)
            if key == "zone_portuaire":
                folium.Marker((r.lat, r.lon), icon=label(f"{LABEL_SHORT.get(nom, nom)} · {esc}", color,
                                                         left=nom in LABEL_LEFT)).add_to(fg)
        fg.add_to(m)
    if show_infra and len(plateformes):
        pf = plateformes[plateformes["en_service"]]
        fg = folium.FeatureGroup(name=f"Plateformes offshore en service ({len(pf)})")
        for r in pf.itertuples():
            folium.CircleMarker(
                (float(r.latitude), float(r.longitude)), radius=3, color="#0f172a", weight=1,
                fill=True, fill_color="#e2e8f0", fill_opacity=0.95,
                tooltip=f"Plateforme ({r.type_libelle.lower()})",
                popup=folium.Popup(f"<div style='font-family:sans-serif;font-size:12px'><b>Structure offshore</b>"
                                   f"<br/>Type : {r.type_libelle} (confiance {r.confiance})<br/>"
                                   + (f"En place avant 2017 (début des images satellite)<br/>"
                                      if pd.Timestamp(r.premiere_detection) <= pd.Timestamp("2017-01-31")
                                      else f"Apparue en {pd.Timestamp(r.premiere_detection):%m/%Y}<br/>")
                                   + f"Détections satellite : {r.nb_detections}<br/>"
                                   f"<span style='color:#64748b'>Sentinel-1/2, © Global Fishing Watch</span></div>",
                                   max_width=260)
            ).add_to(fg)
        fg.add_to(m)
    if show_dark and len(sar):
        dk = sar[sar["priorite_haute"] & sar["date_detection"].between(d1, d2)]
        if isinstance(choix_passage, pd.Timestamp):
            dk = dk[dk["date_detection"].dt.normalize() == choix_passage]
            nom_couche = f"Navires fantômes, radar du {choix_passage:%d/%m/%Y} ({len(dk)})"
        else:
            nom_couche = f"Navires fantômes, radar cumul période ({len(dk)})"
        fg = folium.FeatureGroup(name=nom_couche)
        for r in dk.itertuples():
            # CircleMarker (natif Leaflet) : RegularPolygonMarker charge leaflet-dvf, incompatible avec
            # Leaflet 1.9, ce qui faisait planter toute la carte.
            folium.CircleMarker(
                (float(r.latitude), float(r.longitude)), radius=6, color="#ffffff", weight=1.5,
                fill=True, fill_color="#a855f7", fill_opacity=0.9,
                tooltip=f"Navire sans AIS (radar) — {r.date_detection:%d/%m/%Y}",
                popup=folium.Popup(
                    f"<div style='font-family:sans-serif;font-size:12px'><b style='color:#a855f7'>"
                    f"Détection radar sans AIS</b><br/>Sentinel-1, {r.date_detection:%d/%m/%Y}<br/>"
                    f"À {r.distance_cote_km:.0f} km de la côte, {r.distance_port_km:.0f} km du port le plus proche"
                    + (f", {r.distance_plateforme_km:.0f} km de la plateforme la plus proche"
                       if pd.notna(r.distance_plateforme_km) else "")
                    + "<br/><span style='color:#64748b'>Aucun signal AIS ne correspond : navire qui "
                      "n'émet pas, ou petite embarcation sans AIS.</span></div>", max_width=280)
            ).add_to(fg)
        fg.add_to(m)
    for t in alert_types:
        sub = a[a["type_alerte"] == t]
        fg = folium.FeatureGroup(name=f"Alertes : {ALERTS[t][0]} ({len(sub)})")
        for r in sub.itertuples():
            folium.CircleMarker((r.latitude, r.longitude), radius=5, color=ALERTS[t][1], weight=2,
                                fill=True, fill_opacity=0.9, tooltip=f"{r.type_libelle} — {r.nom_navire}",
                                popup=folium.Popup(alert_popup(r), max_width=300)).add_to(fg)
        fg.add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    with c_map:
        st_folium(m, height=660, use_container_width=True, returned_objects=[], key=f"carte_{fond}_{vue_ports}")

# ------------------------------------------------------------------ trafic
with tab_traffic:
    debut_donnees = DATA_END.normalize() - pd.Timedelta(days=365)   # fenêtre d'ingestion GFW
    fin_donnees = DATA_END.normalize()
    complet = (monthly["mois"] >= debut_donnees) & (monthly["mois"] + pd.offsets.MonthEnd(0) <= fin_donnees)
    mm = monthly[complet & monthly["zone_portuaire"].isin(zones) & monthly["mois"].between(d1, d2)]
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("<div class='section'>Escales mensuelles par zone portuaire</div>", unsafe_allow_html=True)
        fig = px.line(mm.sort_values("mois"), x="mois", y="nb_escales", color="zone_portuaire", markers=True,
                      color_discrete_map=ZONE_COLORS, labels={"mois": "", "nb_escales": "Escales",
                                                              "zone_portuaire": "Zone"})
        st.plotly_chart(axe_mois_fr(plot_style(fig), mm["mois"]), use_container_width=True)
        st.markdown("<span class='note'>Mois complets uniquement.</span>", unsafe_allow_html=True)
    with c2:
        st.markdown("<div class='section'>Composition du trafic</div>", unsafe_allow_html=True)
        comp = v.groupby(["zone_portuaire", "categorie_navire"]).size().reset_index(name="escales")
        fig = px.bar(comp, y="zone_portuaire", x="escales", color="categorie_navire", orientation="h",
                     color_discrete_map=CAT_COLORS, labels={"zone_portuaire": "", "escales": "Escales",
                                                            "categorie_navire": "Catégorie"})
        fig = plot_style(fig)
        fig.update_layout(hovermode="closest", legend=dict(y=-0.3))
        st.plotly_chart(fig, use_container_width=True)

    c3, c4 = st.columns([2, 3])
    with c3:
        st.markdown("<div class='section'>Pavillons les plus présents</div>", unsafe_allow_html=True)
        fl = v.groupby("pavillon")["vessel_id"].nunique().sort_values(ascending=False).head(10).reset_index()
        fig = px.bar(fl, x="vessel_id", y="pavillon", orientation="h", labels={"vessel_id": "Navires", "pavillon": ""},
                     color_discrete_sequence=[TEAL])
        fig = plot_style(fig, 320)
        fig.update_layout(yaxis=dict(autorange="reversed"), hovermode="closest")
        st.plotly_chart(fig, use_container_width=True)
    with c4:
        st.markdown("<div class='section'>Tableau des ports</div>", unsafe_allow_html=True)
        top = (v.merge(ports[["gfw_port_id", "port_name", "type_site"]], on="gfw_port_id")
                 .groupby(["port_name", "zone_portuaire", "type_site"])
                 .agg(escales=("event_id", "count"), navires=("vessel_id", "nunique"),
                      duree=("duree_h", "median")).sort_values("escales", ascending=False).reset_index())
        st.dataframe(top, hide_index=True, use_container_width=True, height=320, column_config={
            "_index": None,
            "port_name": st.column_config.TextColumn("Port", width="small"),
            "zone_portuaire": st.column_config.TextColumn("Zone", width="medium"),
            "type_site": st.column_config.TextColumn("Type", width="small"),
            "escales": st.column_config.ProgressColumn("Escales", format="%d", min_value=0,
                                                       max_value=int(top["escales"].max() or 1)),
            "navires": "Navires", "duree": st.column_config.NumberColumn("Durée médiane (h)", format="%.1f")})

# ------------------------------------------------------------------ alertes
with tab_alerts:
    st.info("Signaux d'activité inhabituelle calculés par Global Fishing Watch : **à investiguer, "
            "ce ne sont pas des preuves d'infraction.**", icon="ℹ️")
    types = st.multiselect("Types d'alertes", list(ALERTS), default=list(ALERTS),
                           format_func=lambda t: ALERTS[t][0], key="types_alertes")
    t = a[a["type_alerte"].isin(types)].sort_values("debut", ascending=False)
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("<div class='section'>Alertes par mois</div>", unsafe_allow_html=True)
        pm = t.assign(mois=t["debut"].dt.to_period("M").dt.to_timestamp()).groupby(
            ["mois", "type_libelle"]).size().reset_index(name="alertes")
        fig = px.bar(pm, x="mois", y="alertes", color="type_libelle",
                     color_discrete_map={v_[0]: v_[1] for v_ in ALERTS.values()},
                     labels={"mois": "", "alertes": "Alertes", "type_libelle": "Type"})
        st.plotly_chart(axe_mois_fr(plot_style(fig, 300), pm["mois"]), use_container_width=True)
    with c2:
        st.markdown("<div class='section'>Navires les plus signalés</div>", unsafe_allow_html=True)
        tn = (t.groupby(["nom_navire", "pavillon", "categorie_navire"]).size()
                .sort_values(ascending=False).head(8).reset_index(name="alertes"))
        st.dataframe(tn, hide_index=True, use_container_width=True, height=300, column_config={
            "_index": None, "nom_navire": "Navire", "pavillon": "Pavillon", "categorie_navire": "Catégorie",
            "alertes": st.column_config.ProgressColumn("Alertes", format="%d", min_value=0,
                                                       max_value=int(tn["alertes"].max()) if len(tn) else 1)})
    st.markdown("<div class='section'>Journal des alertes</div>", unsafe_allow_html=True)
    journal = pd.DataFrame({
        "Début": t["debut"], "Type": t["type_libelle"], "Navire": t["nom_navire"], "Pavillon": t["pavillon"],
        "Catégorie": t["categorie_navire"], "MMSI": t["mmsi"], "Durée (h)": t["duree_h"].round(1),
        "Distance côte (km)": t["distance_cote_km"], "Navire rencontré": t["nom_navire_rencontre"].fillna(""),
        "Latitude": t["latitude"], "Longitude": t["longitude"]})
    st.dataframe(journal, hide_index=True, use_container_width=True, height=380,
                 column_config={"_index": None,
                                "Début": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm")})
    st.download_button("⬇️ Exporter le journal (CSV)", journal.to_csv(index=False).encode("utf-8"),
                       "alertes_zee_gabon.csv", "text/csv")

    if len(amp):
        st.markdown("<div class='section'>Pêche dans les aires marines protégées</div>", unsafe_allow_html=True)
        ap_ = amp[amp["debut"].between(d1, d2) & (amp["regime_peche"] != "Hors Gabon")]
        c1, c2 = st.columns([3, 2])
        with c1:
            pa = (ap_.groupby(["nom_aire", "regime_peche"])["event_id"].nunique()
                     .reset_index(name="episodes").sort_values("episodes"))
            fig = px.bar(pa, x="episodes", y="nom_aire", color="regime_peche", orientation="h",
                         color_discrete_map={"Interdite": "#ec4899", "Réglementée": "#94a3b8"},
                         labels={"episodes": "Épisodes de pêche apparente", "nom_aire": "", "regime_peche": "Pêche"})
            st.plotly_chart(plot_style(fig, 380), use_container_width=True)
        with c2:
            pn = (ap_[ap_["regime_peche"] == "Interdite"]
                  .groupby(["nom_navire", "pavillon"], dropna=False)
                  .agg(episodes=("event_id", "nunique"), heures=("duree_h", "sum"),
                       aires=("nom_aire", lambda x: ", ".join(sorted(set(x)))))
                  .sort_values("episodes", ascending=False).reset_index())
            st.dataframe(pn, hide_index=True, use_container_width=True, height=380, column_config={
                "_index": None, "nom_navire": "Navire", "pavillon": "Pavillon",
                "episodes": st.column_config.NumberColumn("Épisodes en zone interdite", format="%d"),
                "heures": st.column_config.NumberColumn("Heures", format="%.0f"), "aires": "Aires"})
        st.caption("Régime de pêche : décret n°00161/PR du 1er juin 2017 (parcs marins : pêche industrielle et "
                   "artisanale interdite ; réserves aquatiques : pêche encadrée) ; Parc national de Mayumba : pêche "
                   "interdite dans sa partie marine. Pêche « apparente » estimée par Global Fishing Watch à partir "
                   "de l'AIS : signal à vérifier par les autorités, pas une preuve d'infraction.")

# ------------------------------------------------------------------ radar
with tab_radar:
    if not len(sar):
        st.warning("Les détections radar ne sont pas encore disponibles dans cette base.")
    else:
        sp = sar[sar["date_detection"].between(d1, d2)]
        large = sp[~sp["categorie"].isin(["Zone portuaire", "Bande côtière"])]
        opa = 100 * large.loc[~large["avec_ais"], "nb_detections"].sum() / max(large["nb_detections"].sum(), 1)
        pas = passages_radar(sar)
        dernier = pd.Timestamp(pas[0]) if pas else None
        nb_dernier = int(sp.loc[sp["priorite_haute"] & (sp["date_detection"].dt.normalize() == dernier)].shape[0]) \
            if dernier is not None else 0
        k = st.columns(4)
        kpi(k[0], f"Sans AIS en mer, dernier passage ({dernier:%d/%m})" if dernier is not None
            else "Sans AIS en mer, dernier passage", nb_dernier)
        kpi(k[1], "Sans AIS en mer (cumul période)", int(sp["priorite_haute"].sum()))
        kpi(k[2], "Taux d'opacité au large", opa, fmt="{:.0f}", suffix=" %")
        kpi(k[3], "Passages satellite (période)", len(pas))
        st.caption("Une détection = un objet vu par le radar lors d'un passage. Le cumul additionne toutes les "
                   "photos de la période : un même navire vu 10 fois compte 10 fois. Pour la situation la plus "
                   "récente, regardez le dernier passage.")
        st.write("")
        c1, c2 = st.columns([3, 2])
        with c1:
            st.markdown("<div class='section'>Détections radar par mois</div>", unsafe_allow_html=True)
            pm = (sp.assign(mois=sp["date_detection"].dt.to_period("M").dt.to_timestamp())
                    .groupby(["mois", "categorie"])["nb_detections"].sum().reset_index())
            fig = px.bar(pm, x="mois", y="nb_detections", color="categorie", color_discrete_map=SAR_COLORS,
                         category_orders={"categorie": list(SAR_COLORS)},
                         labels={"mois": "", "nb_detections": "Détections", "categorie": ""})
            st.plotly_chart(axe_mois_fr(plot_style(fig, 330), pm["mois"]), use_container_width=True)
        with c2:
            st.markdown("<div class='section'>Taux d'opacité mensuel</div>", unsafe_allow_html=True)
            mo = sar_mois[sar_mois["mois"].between(d1 - pd.offsets.MonthBegin(1), d2)]
            fig = px.line(mo, x="mois", y=["taux_opacite_pct", "taux_opacite_large_pct"], markers=True,
                          color_discrete_sequence=["#94a3b8", "#a855f7"], labels={"mois": "", "value": "%"})
            fig.for_each_trace(lambda t: t.update(name={"taux_opacite_pct": "Toutes zones",
                                                        "taux_opacite_large_pct": "Au large"}[t.name]))
            st.plotly_chart(axe_mois_fr(plot_style(fig, 330), mo["mois"]), use_container_width=True)
        st.markdown("<div class='section'>Navires fantômes en mer (priorité haute)</div>", unsafe_allow_html=True)
        dk = sp[sp["priorite_haute"]].sort_values("date_detection", ascending=False)
        st.dataframe(pd.DataFrame({
            "Date": dk["date_detection"], "Latitude": dk["latitude"], "Longitude": dk["longitude"],
            "Distance à la côte (km)": dk["distance_cote_km"], "Port le plus proche (km)": dk["distance_port_km"],
            "Plateforme la plus proche (km)": dk["distance_plateforme_km"]}),
            hide_index=True, use_container_width=True, height=300,
            column_config={"_index": None, "Date": st.column_config.DateColumn(format="DD/MM/YYYY")})
        with st.expander("ℹ️  Comment lire ces détections radar ?"):
            st.markdown("""
Le satellite radar européen **Sentinel-1** détecte les coques métalliques de jour comme de nuit, à travers les
nuages. Global Fishing Watch compare chaque détection aux positions **AIS** du même moment.

| Catégorie | Signification |
|---|---|
| **Identifié (AIS)** | la détection correspond à un navire qui émet son AIS |
| **Zone portuaire** | sans AIS, à moins de 15 km d'un port : pirogues, barges, remorqueurs (souvent non équipés) |
| **Bande côtière** | sans AIS, à moins de 20 km de la côte : pêche artisanale, non soumise à l'AIS |
| **Objet fixe probable** | sans AIS, détecté dans un rayon de ~2 km au moins 10 jours : barge amarrée, épave, structure |
| **Zone offshore** | sans AIS, à moins de 10 km d'une plateforme pétrolière (ravitailleurs, remorqueurs, barges) |
| **En mer** | sans AIS et loin de tout cela : **navire « fantôme » potentiel**, à examiner en priorité |

**Taux d'opacité au large** : part des détections radar sans AIS correspondant, hors ports et bande côtière
(où le trafic sans AIS est normal). Le même jour, deux détections sans AIS à moins de ~2 km sont comptées
comme un seul objet.
⚠️ Un navire sans AIS n'est pas forcément illégal (petits navires non soumis à l'obligation) : c'est un signal
à recouper. Le satellite ne passe pas tous les jours. Source : © Global Fishing Watch, données Copernicus Sentinel-1.
""")

# ------------------------------------------------------------------ risque
with tab_risk:
    if not len(risk):
        st.warning("Le score de risque n'est pas encore calculé dans cette base (lancer dbt build).")
    else:
        rk = risk[risk["categorie_navire"].isin(cats)]
        k = st.columns(4)
        for col, niv in zip(k, ["Critique", "Élevé", "Modéré", "Faible"]):
            n = int((rk["niveau_risque"] == niv).sum())
            col.markdown(f"<div class='kpi' style='border-top:3px solid {NIVEAUX[niv]}'><div class='lbl'>"
                         f"Risque {niv.lower()}</div><div class='val'>{n}</div>"
                         f"<div class='dlt flat'>navires</div></div>", unsafe_allow_html=True)
        st.write("")
        c1, c2 = st.columns([3, 2])
        with c1:
            st.markdown("<div class='section'>Navires à examiner en priorité</div>", unsafe_allow_html=True)
            top = rk[rk["score_risque"] >= 15].sort_values(["score_risque", "nb_coupures"], ascending=False)
            st.dataframe(top[["nom_navire", "score_risque", "niveau_risque", "motifs", "pavillon", "categorie_navire"]]
                         .reset_index(drop=True),
                         hide_index=True, use_container_width=True, height=470, column_config={
                             "_index": None,
                             "nom_navire": st.column_config.TextColumn("Navire", width="medium"),
                             "pavillon": st.column_config.TextColumn("Pavillon", width="small"),
                             "categorie_navire": st.column_config.TextColumn("Catégorie", width="medium"),
                             "score_risque": st.column_config.ProgressColumn("Score /100", format="%d", min_value=0,
                                                                             max_value=100, width="medium"),
                             "niveau_risque": st.column_config.TextColumn("Niveau", width="small"),
                             "motifs": st.column_config.TextColumn("Motifs", width="large")})
        with c2:
            st.markdown("<div class='section'>Origine des points (navires signalés)</div>", unsafe_allow_html=True)
            sig = rk[rk["score_risque"] >= 15]      # sinon les 5 pts de pavillon des 900 navires « faibles » écrasent tout
            parts = pd.DataFrame({
                "composante": ["Coupures AIS", "Rencontres en mer", "Pêche en zone interdite",
                               "Stationnements inhabituels", "Pavillon", "Identité"],
                "points": [sig["pts_coupures"].sum(), sig["pts_rencontres"].sum(),
                           sig["pts_aires_protegees"].sum() if "pts_aires_protegees" in sig else 0,
                           sig["pts_stationnements"].sum(), sig["pts_pavillon"].sum(), sig["pts_identite"].sum()]})
            fig = px.bar(parts.sort_values("points"), x="points", y="composante", orientation="h",
                         color_discrete_sequence=[TEAL], labels={"points": "Points cumulés", "composante": ""})
            fig = plot_style(fig, 230)
            fig.update_layout(hovermode="closest")
            st.plotly_chart(fig, use_container_width=True)
            st.markdown("<div class='section'>Répartition des scores</div>", unsafe_allow_html=True)
            fig = px.histogram(rk[rk["score_risque"] > 0], x="score_risque", color="niveau_risque", nbins=20,
                               color_discrete_map=NIVEAUX, labels={"score_risque": "Score", "niveau_risque": "Niveau"},
                               category_orders={"niveau_risque": list(NIVEAUX)})
            fig = plot_style(fig, 220)
            fig.update_layout(hovermode="closest", yaxis_title="Navires")
            st.plotly_chart(fig, use_container_width=True)
        with st.expander("ℹ️  Comment le score est-il calculé ?"):
            st.markdown("""
Score de **0 à 100** par navire, sur les 365 derniers jours, dans la ZEE du Gabon. Les règles sont volontairement
**simples et explicables** : chaque point apparaît dans la colonne « Motifs ».

| Composante | Règle | Maximum |
|---|---|---|
| Coupures AIS volontaires | 10 pts la 1re, +5 par coupure suivante (max 30), +1 pt par 24 h de coupure cumulées (max 10) | 40 |
| Rencontres en mer | 20 pts si un transporteur frigorifique est impliqué (transbordement possible), 5 pts entre navires de pêche (pêche en bœuf probable), max 30 ; +10 si navire de pêche sans autorisation publique correspondante | 40 |
| Pêche en zone interdite | 15 pts au 1er épisode de pêche apparente dans un parc marin ou un parc national, +1 par épisode suivant | 25 |
| Stationnements inhabituels | 5 pts par stationnement > 24 h **hors des zones offshore habituelles** | 15 |
| Pavillon | 10 pts si inconnu, 5 si pavillon de complaisance (liste ITF) | 10 |
| Identité | 5 pts si le navire n'a pas de nom, 5 si navire de pêche sans aucune autorisation publique connue (registres GFW), 5 si son MMSI est émis sous plusieurs noms | 15 |

**Zones offshore habituelles** : cellules d'environ 11 km où au moins 5 navires de service différents stationnent
(desserte des plateformes pétrolières), plus un rayon de 10 km autour de chaque plateforme réelle détectée par
satellite (Global Fishing Watch). Y stationner est normal et ne compte pas.

**Niveaux** : faible < 15 ≤ modéré < 35 ≤ élevé < 60 ≤ critique. Le total est plafonné à 100.

**Pourquoi distinguer les rencontres** : deux chalutiers d'une même flotte qui naviguent côte à côte pratiquent
souvent la pêche en bœuf (un filet tiré à deux), une technique normale. Une rencontre avec un transporteur
frigorifique peut en revanche correspondre à un transbordement de poisson en mer, hors de tout contrôle portuaire.

⚠️ Outil de **priorisation**, pas une preuve : les événements Global Fishing Watch sont des estimations, et un
pavillon de complaisance est courant dans la marine marchande légale (Panama, Liberia, Îles Marshall...).
""")

# ------------------------------------------------------------------ fiche navire
with tab_vessel:
    # Un navire réel peut avoir plusieurs identifiants GFW : on les regroupe (dim_navire_identite).
    if len(identite):
        vers_principal = identite.set_index("vessel_id")["vessel_id_principal"]
    else:
        vers_principal = pd.Series(vessels["vessel_id"].values, index=vessels["vessel_id"])
    counts = (pd.concat([visits["vessel_id"], alerts["vessel_id"]]).map(vers_principal)
                .value_counts().rename("n"))
    vv = vessels.merge(counts, left_on="vessel_id", right_index=True).sort_values("n", ascending=False)
    vv["libelle"] = (vv["nom_navire"] + "  ·  " + vv["pavillon"].fillna("?") + "  ·  MMSI "
                     + vv["mmsi"].astype(str) + "  ·  " + vv["categorie_navire"])
    choix = st.selectbox("Rechercher un navire (nom, pavillon ou MMSI)", vv["libelle"], index=0)
    nav = vv[vv["libelle"] == choix].iloc[0]
    ids_nav = vers_principal[vers_principal == nav.vessel_id].index.tolist() or [nav.vessel_id]
    hv = visits[visits["vessel_id"].isin(ids_nav)].sort_values("debut")
    ha = alerts[alerts["vessel_id"].isin(ids_nav)].sort_values("debut")
    k = st.columns(5)
    kpi(k[0], "Escales au Gabon", len(hv))
    kpi(k[1], "Ports fréquentés", hv["gfw_port_id"].nunique())
    kpi(k[2], "Temps médian à quai", hv["duree_h"].median() if len(hv) else 0, fmt="{:.1f}", suffix=" h")
    kpi(k[3], "Alertes", len(ha))
    rv = risk[risk["vessel_id"] == nav.vessel_id] if len(risk) else risk
    if len(rv):
        sc, niv = int(rv.iloc[0]["score_risque"]), rv.iloc[0]["niveau_risque"]
        k[4].markdown(f"<div class='kpi' style='border-top:3px solid {NIVEAUX[niv]}'><div class='lbl'>Score de risque</div>"
                      f"<div class='val'>{sc}<span style='font-size:1rem;color:{MUTED}'> /100</span></div>"
                      f"<div class='dlt' style='color:{NIVEAUX[niv]}'>{niv}</div></div>", unsafe_allow_html=True)
        if rv.iloc[0]["motifs"]:
            st.caption(f"Motifs : {rv.iloc[0]['motifs']}")
    if len(identite):
        idn = identite[identite["vessel_id"].isin(ids_nav)]
        r0 = idn.iloc[0] if len(idn) else None
        if r0 is not None:
            def val(x, defaut="—"):
                return defaut if pd.isna(x) or x in ("", None) else x
            noms = sorted({n for n in idn["nom_navire"].dropna()}) or ["(sans nom)"]
            autor = (f"{int(r0.nb_autorisations)} ({val(r0.sources_autorisations)})"
                     if pd.notna(r0.nb_autorisations) and r0.nb_autorisations > 0 else "aucune publique connue")
            st.markdown(
                f"<div class='note'>🪪 <b>Identité</b> — IMO {val(r0.imo)} · indicatif {val(r0.indicatif)} · "
                f"engin {str(val(r0.engin)).lower()} · registres : {val(r0.sources_registres, 'aucun')} · "
                f"autorisations de pêche : {autor}"
                + (" · ⚠️ <b>inscrit sur une liste INN</b>" if r0.liste_inn else "")
                + (f"<br/>{len(idn)} identités AIS regroupées ({r0.methode_regroupement.lower()}) : {', '.join(noms)}"
                   if len(idn) > 1 else "")
                + ("<br/>⚠️ Ce MMSI est aussi émis sous un autre nom" if idn["mmsi_noms_differents"].any() else "")
                + "</div>", unsafe_allow_html=True)
    else:
        kpi(k[4], "Dernière escale", 0, fmt="", suffix=f"{hv['debut'].max():%d/%m/%Y}" if len(hv) else "—")
    st.write("")
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("<div class='section'>Parcours du navire</div>", unsafe_allow_html=True)
        pts = pd.concat([hv[["debut", "latitude", "longitude"]].assign(kind="escale"),
                         ha[["debut", "latitude", "longitude"]].assign(kind="alerte")]).sort_values("debut")
        center = (pts["latitude"].median(), pts["longitude"].median()) if len(pts) else (-1.3, 9.3)
        mv = base_map(center=center, zoom=7, fond="Clair", fit_gabon=len(pts) == 0)
        if len(pts):
            la, lo = pts["latitude"].astype(float), pts["longitude"].astype(float)
            mv.fit_bounds([[la.min() - 0.4, lo.min() - 0.4], [la.max() + 0.4, lo.max() + 0.4]])
        if len(pts) > 1:
            folium.PolyLine(pts[["latitude", "longitude"]].astype(float).values.tolist(),
                            color=TEAL, weight=2, opacity=0.6).add_to(mv)
        par_port = (hv.merge(ports[["gfw_port_id", "port_name"]], on="gfw_port_id")
                      .groupby("port_name").agg(latitude=("latitude", "median"), longitude=("longitude", "median"),
                                                n=("event_id", "count")).reset_index())
        nmax = max(par_port["n"].max(), 1) if len(par_port) else 1
        for r in par_port.itertuples():
            folium.CircleMarker((r.latitude, r.longitude), radius=5 + 9 * (r.n / nmax) ** 0.5, color="#fff", weight=1,
                                fill=True, fill_color=TEAL, fill_opacity=0.9,
                                tooltip=f"{r.port_name} : {r.n} escales").add_to(mv)
        for r in ha.itertuples():
            folium.CircleMarker((r.latitude, r.longitude), radius=6, color=ALERTS[r.type_alerte][1], weight=2,
                                fill=True, fill_opacity=0.9,
                                popup=folium.Popup(alert_popup(r), max_width=300)).add_to(mv)
        folium.LayerControl(collapsed=True).add_to(mv)
        st_folium(mv, height=420, use_container_width=True, returned_objects=[], key=f"nav_{nav.vessel_id}")
    with c2:
        st.markdown("<div class='section'>Chronologie</div>", unsafe_allow_html=True)
        chrono = pd.concat([
            hv.merge(ports[["gfw_port_id", "port_name"]], on="gfw_port_id").assign(
                evenement=lambda d: "Escale — " + d["port_name"])[["debut", "fin", "duree_h", "evenement"]],
            ha.assign(evenement=lambda d: "⚠️ " + d["type_libelle"])[["debut", "fin", "duree_h", "evenement"]],
        ]).sort_values("debut", ascending=False)
        st.dataframe(chrono, hide_index=True, use_container_width=True, height=420, column_config={
            "_index": None,
            "debut": st.column_config.DatetimeColumn("Début", format="DD/MM/YYYY HH:mm"),
            "fin": st.column_config.DatetimeColumn("Fin", format="DD/MM/YYYY HH:mm"),
            "duree_h": st.column_config.NumberColumn("Durée (h)", format="%.1f"),
            "evenement": "Événement"})

st.markdown("---")
st.markdown("<span class='note'>Données : © Global Fishing Watch (globalfishingwatch.org) — événements AIS "
            "« apparents » issus d'algorithmes ; IMF PortWatch. Fonds de carte : Esri, CARTO, OpenStreetMap, "
            "OpenSeaMap. Projet étudiant non commercial — gabon-data-platform.</span>", unsafe_allow_html=True)
