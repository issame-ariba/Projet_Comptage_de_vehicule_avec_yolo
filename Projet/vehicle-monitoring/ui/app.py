"""Interface web (Streamlit) : la même analyse que l'interface de bureau.

Lancer : python -m streamlit run ui/app.py     (ou : docker compose up --build)
"""
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import load_config, resolve_path  # noqa: E402
from src.main import AnalysisSession  # noqa: E402
from src.scenes import load_scenes  # noqa: E402
from src.video_loader import video_info  # noqa: E402

UPLOADS = ROOT / "results" / "uploads"
PREVIEW_EVERY = 5   # une image affichée sur 5 : le navigateur suit sans ralentir l'analyse

st.set_page_config(page_title="Comptage de véhicules", layout="wide")
st.title("Comptage de véhicules avec YOLO")

with st.sidebar:
    st.header("Analyse")
    source = st.radio("Source", ["Scène du projet", "Ma vidéo"])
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
        upload = st.file_uploader("Vidéo", type=["mp4", "avi", "mov", "webm"])
        position = st.slider("Ligne de comptage (% de la hauteur)", 10, 90, 50)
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
    start = st.button("Lancer l'analyse", type="primary",
                      disabled=video is None or model is None)

if start:
    cfg["model_path"] = str(resolve_path(model))
    bar = st.progress(0.0)
    image = st.empty()
    live = st.empty()
    events = []

    def on_frame(frame, state):
        events.extend(state["new_events"])
        total = min(filter(None, (state["frame_count"], max_frames)), default=None)
        if total:
            bar.progress(min(1.0, (state["frame"] + 1) / total))
        if state["frame"] % PREVIEW_EVERY == 0:
            image.image(frame, channels="BGR")
            live.metric("Véhicules comptés", state["total"])

    try:
        result = AnalysisSession(video, cfg).run(on_frame=on_frame,
                                                 max_frames=max_frames or None)
    except Exception as exc:  # noqa: BLE001 - message lisible dans la page
        st.error(f"Analyse impossible : {exc}")
        st.stop()
    bar.progress(1.0)
    st.session_state["result"] = result
    st.session_state["events"] = events

result = st.session_state.get("result")
if result:
    st.subheader(f"Résultat de l'analyse n° {result['analysis_id']}")
    columns = st.columns(1 + len(result["by_class"]))
    columns[0].metric("Total", result["total"])
    for column, (name, count) in zip(columns[1:], result["by_class"].items()):
        column.metric(name, count)
    events = st.session_state.get("events")
    if events:
        st.write("Alertes potentielles (à vérifier par un humain)")
        st.dataframe([{"type": e["event_type"], "temps (s)": round(e["timestamp"], 2),
                       "véhicule": e["track_id"], "classe": e["vehicle_class"]} for e in events])
    for label, path in (("Vidéo annotée", result["output_video"]),
                        ("Suivi image par image (CSV)", result["tracks_csv"])):
        if path and Path(path).is_file():
            st.download_button(label, Path(path).read_bytes(), file_name=Path(path).name)
