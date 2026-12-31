"""Interface web (Streamlit) : client de l'API (TP3) et analyse locale.

Onglets : Prédiction (vidéo analysée par l'API, ou dans ce processus), Données (historique,
alertes et leur explication, lus par l'API), Assistant (question sur les documents),
Signalement (message libre rendu en incident structuré par le LLM local).

Lancer : python -m streamlit run ui/app.py     (ou : docker compose up --build)
L'API : python -m uvicorn api.main:app  — adresse et clé : VEHICULES_API_URL, VEHICULES_API_KEY.
"""
import os
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import load_config, resolve_path  # noqa: E402
from src.scenes import load_scenes  # noqa: E402
from src.video_loader import video_info  # noqa: E402
from ui.client import URL_DEFAUT, ApiClient, ApiError  # noqa: E402

UPLOADS = ROOT / "results" / "uploads"
PREVIEW_EVERY = 5   # une image affichée sur 5 : le navigateur suit sans ralentir l'analyse
TYPES_FR = {"wrong_way": "contresens", "red_light": "feu rouge", "speeding": "excès de vitesse",
            "speeding_indicative": "vitesse indicative", "congestion": "congestion"}

st.set_page_config(page_title="Comptage de véhicules", layout="wide")
st.title("Comptage de véhicules avec YOLO")

with st.sidebar:
    st.header("API")
    url = st.text_input("Adresse de l'API", os.environ.get("VEHICULES_API_URL", URL_DEFAUT))
    cle = st.text_input("Clé API (X-API-Key)", type="password",
                        help="Variable VEHICULES_API_KEY par défaut ; jamais enregistrée.")
    client = ApiClient(url, cle or None, timeout=5)
    try:
        sante = client.sante()
        st.success(f"API joignable — modèle {'chargé' if sante['model_loaded'] else 'absent'}")
    except ApiError as exc:
        sante = None
        st.warning(str(exc), title="API indisponible")
        st.caption("L'onglet Prédiction reste utilisable en mode « Local ».")


def afficher_resultat(resultat):
    st.subheader(f"Résultat de l'analyse n° {resultat['analysis_id']}")
    with st.container(horizontal=True):
        st.metric("Total", resultat["total"], border=True)
        for nom, n in resultat["by_class"].items():
            st.metric(nom, n, border=True)


def analyse_locale():
    """L'analyse dans ce processus (sans API) : même code que l'interface de bureau."""
    source = st.radio("Source", ["Scène du projet", "Ma vidéo"], horizontal=True)
    video, cfg = None, None
    if source == "Scène du projet":
        scenes = [s for s in load_scenes() if s.video_exists and s.config_exists]
        if scenes:
            scene = st.selectbox("Scène", scenes, format_func=lambda s: s.title)
            video, cfg = scene.video, load_config(scene.config)
            st.caption(scene.usage)
        else:
            st.warning("Aucune vidéo dans videos/input/ : choisissez « Ma vidéo ».")
    else:
        upload = st.file_uploader("Vidéo", type=["mp4", "avi", "mov", "webm"], key="video_locale")
        position = st.slider("Ligne de comptage (% de la hauteur)", 10, 90, 50, key="ligne_locale")
        if upload:
            UPLOADS.mkdir(parents=True, exist_ok=True)
            video = UPLOADS / Path(upload.name).name
            video.write_bytes(upload.getbuffer())
            try:
                height = video_info(video)["height"]
            except (FileNotFoundError, ValueError) as exc:
                st.error(str(exc))
                video = None
            else:
                cfg = load_config()
                cfg["line_y"] = int(height * position / 100)
    models = sorted((ROOT / "models").glob("*.pt"))
    model = st.selectbox("Modèle", models, format_func=lambda p: p.name,
                         index=next((i for i, p in enumerate(models) if p.name == "best.pt"), 0))
    max_frames = st.number_input("Images à analyser (0 = toute la vidéo)", 0, step=100, value=300)
    if not st.button("Lancer l'analyse", type="primary", disabled=video is None or model is None):
        return
    from src.main import AnalysisSession   # YOLO n'est importé qu'au lancement
    cfg["model_path"] = str(resolve_path(model))
    bar, image, live, events = st.progress(0.0), st.empty(), st.empty(), []

    def on_frame(frame, state):
        events.extend(state["new_events"])
        total = min(filter(None, (state["frame_count"], max_frames)), default=None)
        if total:
            bar.progress(min(1.0, (state["frame"] + 1) / total))
        if state["frame"] % PREVIEW_EVERY == 0:
            image.image(frame, channels="BGR")
            live.metric("Véhicules comptés", state["total"])

    try:
        resultat = AnalysisSession(video, cfg).run(on_frame=on_frame, max_frames=max_frames or None)
    except Exception as exc:  # noqa: BLE001 - message lisible dans la page
        st.error(f"Analyse impossible : {exc}")
        return
    bar.progress(1.0)
    st.session_state["result"] = resultat
    st.session_state["events"] = events


def analyse_par_api():
    with st.form("analyse_api"):
        upload = st.file_uploader("Vidéo", type=["mp4", "avi", "mov", "webm"])
        ligne = st.slider("Ligne de comptage (% de la hauteur)", 10, 90, 50)
        max_frames = st.number_input("Images à analyser", 1, 5000, 300, step=100)
        envoyer = st.form_submit_button("Analyser par l'API", type="primary")
    if envoyer:
        if upload is None:
            st.warning("Choisissez d'abord une vidéo.")
            return
        with st.spinner("Analyse YOLO côté API…"):
            try:
                st.session_state["result"] = client.analyser(upload.name, upload.getvalue(),
                                                             ligne, int(max_frames))
                st.session_state["events"] = None
            except ApiError as exc:
                st.error(str(exc))


onglets = st.tabs(["Prédiction", "Données", "Assistant", "Signalement"])

with onglets[0]:
    mode = st.segmented_control("Exécution", ["Par l'API", "Locale"], default="Par l'API",
                                required=True)
    if mode == "Locale":
        analyse_locale()
    else:
        analyse_par_api()
    resultat = st.session_state.get("result")
    if resultat:
        afficher_resultat(resultat)
        events = st.session_state.get("events")
        if events:
            st.write("Alertes potentielles (à vérifier par un humain)")
            st.dataframe([{"type": e["event_type"], "temps (s)": round(e["timestamp"], 2),
                           "véhicule": e["track_id"], "classe": e["vehicle_class"]} for e in events])
        for label, path in (("Vidéo annotée", resultat.get("output_video")),
                            ("Suivi image par image (CSV)", resultat.get("tracks_csv"))):
            if path and Path(path).is_file():
                st.download_button(label, Path(path).read_bytes(), file_name=Path(path).name)

with onglets[1]:
    st.caption("Historique enregistré par l'application, lu par l'API (GET /v1/analyses).")
    if sante is None:
        st.info("Démarrez l'API pour voir l'historique.")
    else:
        try:
            analyses = client.analyses()
        except ApiError as exc:
            analyses = None
            st.error(str(exc))
        if analyses == []:
            st.info("Aucune analyse enregistrée.")
        elif analyses:
            st.dataframe(analyses, hide_index=True)
            choix = st.selectbox("Analyse", [a["id"] for a in analyses],
                                 format_func=lambda i: f"Analyse n° {i}")
            try:
                alertes = client.evenements(choix)
            except ApiError as exc:
                alertes = []
                st.error(str(exc))
            st.write(f"{len(alertes)} alerte(s) potentielle(s), à vérifier par un humain")
            if alertes:
                st.dataframe([{**a, "event_type": TYPES_FR.get(a["event_type"], a["event_type"])}
                              for a in alertes], hide_index=True)
                ev = st.selectbox("Expliquer l'alerte", [a["id"] for a in alertes],
                                  format_func=lambda i: f"Alerte n° {i}")
                try:
                    e = client.explication(choix, ev)
                except ApiError as exc:
                    st.error(str(exc))
                else:
                    with st.container(border=True):
                        st.subheader(e["title"])
                        st.table({i["label"]: f"{i['value']}  ({i['kind']})" for i in e["items"]})
                        if e["rule"]:
                            st.markdown(f"**Règle déclenchée** : {e['rule']}")
                        st.markdown(f"**Conclusion** : {e['conclusion']}")
                        for limite in e["limits"]:
                            st.caption(f"Limite : {limite}")

with onglets[2]:
    with st.form("question"):
        texte = st.text_area("Question sur le projet", placeholder="Comment un véhicule est-il compté ?")
        poser = st.form_submit_button("Poser la question")
    if poser:
        try:
            r = client.question(texte)
        except ApiError as exc:
            st.error(str(exc))
        else:
            st.markdown(r["reponse"])
            st.caption(f"Mode : {r['mode']}")
            for s in r["sources"]:
                st.caption(f"Source : {s}")
            for a in r["avertissements"]:
                st.warning(a)

with onglets[3]:
    st.caption("Le message est transformé par le LLM local (Ollama) en incident vérifié (JSON).")
    with st.form("signalement"):
        message = st.text_area("Message de l'opérateur", placeholder="Un camion roule à contresens…")
        signaler = st.form_submit_button("Envoyer le signalement")
    if signaler:
        try:
            st.json(client.incident(message))
        except ApiError as exc:
            st.error(str(exc))
