"""Assistant : lien entre le RAG et l'explicabilité (membre 4).

Pour une question qui vise un véhicule ou un événement (« Pourquoi le véhicule
ID 7 a-t-il reçu une alerte ? ») :
1. les FAITS viennent uniquement des données du système (SQLite + tracks.csv),
   mis en forme par ``src.explainability`` — jamais par un modèle de langage ;
2. les RÈGLES et procédures sont recherchées dans les documents indexés (RAG),
   avec citations ; elles expliquent la règle, pas les circonstances.
Pour une question sur les RÉSULTATS d'une analyse (« Combien de véhicules ont
été comptés ? », « Quelles catégories ? », « Quelles alertes ? ») : réponse
factuelle tirée de la base (``explainability.explain_analysis``), sans modèle
de langage ; les règles liées (alertes, vitesse) sont citées depuis le RAG.
Sinon, la question part au RAG seul.
"""
import re
from dataclasses import dataclass, field

from . import explainability as xai
from . import rag
from .violations import CONGESTION, RED_LIGHT, SPEEDING, SPEEDING_INDICATIVE, WRONG_WAY

RULE_QUERIES = {
    RED_LIGHT: "règle passage au feu rouge ligne d'arrêt franchissement point au sol confirmation",
    SPEEDING: "règle excès de vitesse limite marge mesures consécutives calibration",
    SPEEDING_INDICATIVE: "vitesse indicative calibration non vérifiée unverified_alerts limite marge",
    CONGESTION: "règle congestion densité vitesse lente durée minimale zone",
    WRONG_WAY: "règle contresens sens autorisé voie déplacement minimal observations consécutives",
}
_VEHICLE_RE = re.compile(r"(?:\bid|v[ée]hicule|voiture|camion|bus|moto|#)\s*(?:n\s*[°o]\s*|num[ée]ro\s*)?"
                         r"(?:id\s*)?#?\s*(\d+)", re.IGNORECASE)
_EVENT_RE = re.compile(r"[ée]v[ée]nement\s*(?:n\s*[°o]\s*|num[ée]ro\s*)?#?\s*(\d+)", re.IGNORECASE)
TOPIC_TERMS = {
    "comptage": ("combien", "nombre", "compt", "total"),
    "categories": ("categor", "classe", "type de vehicule", "types de vehicule", "quels vehicules",
                   "bus", "camion", "voiture", "moto", "velo"),
    "sens": (" sens", "direction"),
    "alertes": ("alerte", "infraction", "evenement", "exces", "contresens", "feu rouge", "violation"),
    "vitesse": ("vitesse", "km/h"),
    "calibration": ("calibr",),
}
SUMMARY_TERMS = ("resume", "bilan", "synthese")
DATA_MARKERS = ("combien", "nombre", "liste", "resume", "bilan", "synthese", "analyse",
                "scene", "video", "detect", "genere", "enregistr", "comptes", "comptee", "y a-t-il", "y a t il",
                "ya t il", "observ")
# « quel(le)s » ne désigne des données que si la question ne porte pas sur une règle
RULE_MARKERS = ("regle", "comment", "pourquoi", "definition", "signifie", "qu'est", "fonctionne",
                "seuil", "parametre", "principe")


# Attributs que le système n'enregistre PAS (aucun module ne les mesure) : une question
# qui les vise reçoit une mention explicite au lieu de faits génériques (audit du 25/12/2026).
UNRECORDED_TERMS = {
    "marque": "la marque", "couleur": "la couleur", "plaque": "la plaque d'immatriculation",
    "immatricul": "la plaque d'immatriculation", "conducteur": "le conducteur",
    "chauffeur": "le conducteur", "passager": "les passagers", "visage": "les visages",
}


def unrecorded_attributes(question):
    """Attributs non enregistrés que vise la question (liste sans doublon, dans l'ordre)."""
    q = rag.fold(question or "")
    found = []
    for term, label in UNRECORDED_TERMS.items():
        if term in q and label not in found:
            found.append(label)
    return found


def unrecorded_note(attributes):
    return ("Information non enregistrée : le système n'enregistre pas " + ", ".join(attributes)
            + ". Il conserve seulement, pour chaque véhicule suivi, son identifiant de suivi, sa "
            "catégorie (modèle YOLO), son sens, ses instants de passage, sa vitesse estimée et ses "
            "alertes. Aucune réponse n'est donnée sur ce point ; les faits ci-dessous ne la remplacent pas.")


def analysis_topics(question):
    """Thèmes d'une question sur les résultats d'une analyse ; () si la question
    ne porte pas sur des données (question de règle ou de fonctionnement)."""
    q = " " + rag.fold(question or "") + " "
    asks_rule = any(m in q for m in RULE_MARKERS)
    if not (any(m in q for m in DATA_MARKERS) or (" quel" in q and not asks_rule)):
        return ()
    if any(t in q for t in SUMMARY_TERMS):
        return xai.ANALYSIS_TOPICS
    return tuple(t for t, words in TOPIC_TERMS.items() if any(w in q for w in words))


_ANALYSIS_RE = re.compile(r"analyse\s*(?:n\s*[°o]\s*|num[ée]ro\s*)?#?\s*(\d+)", re.IGNORECASE)


def parse_references(question):
    """Références explicites : {"event": id|None, "vehicle": id|None, "analysis": id|None}."""
    q = question or ""
    event = _EVENT_RE.search(q)
    analysis = _ANALYSIS_RE.search(q)
    rest = _EVENT_RE.sub(" ", _ANALYSIS_RE.sub(" ", q))
    vehicle = _VEHICLE_RE.search(rest)
    return {"event": int(event.group(1)) if event else None,
            "vehicle": int(vehicle.group(1)) if vehicle else None,
            "analysis": int(analysis.group(1)) if analysis else None}


@dataclass
class AssistantReply:
    question: str
    facts: list = field(default_factory=list)          # Explanation
    facts_note: str = ""
    documents: object = None                           # rag.Answer | None
    documents_note: str = ""
    unrecorded_note: str = ""                          # attribut demandé mais non enregistré

    def render(self):
        parts = [self.unrecorded_note] if self.unrecorded_note else []
        if self.facts or self.facts_note:
            parts.append("1. FAITS — données enregistrées par le système (SQLite, tracks.csv)")
            if self.facts_note:
                parts.append(self.facts_note)
            parts += [e.render() for e in self.facts]
        if self.documents is not None or self.documents_note:
            title = ("2. RÈGLES — documentation indexée (RAG)" if self.facts or self.facts_note
                     else "Documentation indexée (RAG)")
            parts.append(title)
            if self.documents_note:
                parts.append(self.documents_note)
            if self.documents is not None:
                parts.append(self.documents.render())
        return "\n\n".join(parts)


def _tracks_for(analysis, cache):
    from config import resolve_path
    path = analysis.get("tracks_csv")
    if not path:
        return {}
    if path not in cache:
        cache[path] = xai.read_tracks(resolve_path(path))
    return cache[path]


def _find_events(db, refs, analysis_id):
    """(événements visés, analyse retenue, message si rien n'est trouvé)."""
    if refs["event"] is not None:
        ev = [e for e in db.list_events() if e["id"] == refs["event"]]
        if not ev:
            return [], None, f"Aucun événement n° {refs['event']} dans l'historique."
        return ev, db.get_analysis(ev[0]["analysis_id"]), ""
    aid = refs["analysis"] if refs["analysis"] is not None else analysis_id
    if aid is None:
        analyses = db.list_analyses()
        if not analyses:
            return [], None, "Aucune analyse n'est enregistrée : aucun fait à expliquer."
        aid = analyses[0]["id"]                                     # la plus récente
    analysis = db.get_analysis(aid)
    if analysis is None:
        return [], None, f"Aucune analyse n° {aid} dans l'historique."
    events = [e for e in db.list_events(analysis_id=aid) if e["track_id"] == refs["vehicle"]]
    return events, analysis, ""


def ask(question, db=None, index=None, generator=None, analysis_id=None):
    """Répond à une question. ``db`` : ``Database`` ouverte (ou None) ;
    ``index`` : ``RagIndex`` (ou None si l'index n'est pas construit).
    Une question sur un attribut non enregistré (marque, couleur, plaque…) reçoit
    en tête une mention explicite « Information non enregistrée »."""
    reply = _ask(question, db, index, generator, analysis_id)
    attributes = unrecorded_attributes(question)
    if attributes:
        reply.unrecorded_note = unrecorded_note(attributes)
    return reply


def _ask(question, db, index, generator, analysis_id):
    question = (question or "").strip()
    if not question:
        raise rag.RagError("Question vide.")
    refs = parse_references(question)
    reply = AssistantReply(question)
    event_types = set()
    if db is not None and (refs["event"] is not None or refs["vehicle"] is not None):
        events, analysis, missing = _find_events(db, refs, analysis_id)
        cache = {}
        if missing:
            reply.facts_note = missing
        elif not events:
            what = f"véhicule ID {refs['vehicle']}"
            vehicles = [v for v in db.list_vehicles(analysis["id"]) if v["track_id"] == refs["vehicle"]]
            tracks = _tracks_for(analysis, cache)
            if vehicles or refs["vehicle"] in tracks:
                reply.facts_note = (f"Le {what} a été suivi dans l'analyse n° {analysis['id']}, mais "
                                    "AUCUNE alerte ni aucun événement ne lui est associé.")
                summary = xai.track_summary(tracks.get(refs["vehicle"], []), xai.speed_mode_of(analysis),
                                           xai.analysis_config(analysis),
                                           xai.two_wheeler_info(analysis, refs["vehicle"]),
                                           xai.suppressed_count_info(analysis, refs["vehicle"]))
                if summary is not None:
                    reply.facts.append(summary)
            else:
                reply.facts_note = (f"Aucune donnée sur le {what} dans l'analyse n° {analysis['id']} "
                                    "(ni événement, ni suivi enregistré).")
        else:
            for e in events:
                a = analysis if analysis and analysis["id"] == e["analysis_id"] else db.get_analysis(e["analysis_id"])
                reply.facts.append(xai.explain_event(e, a, _tracks_for(a, cache)))
                event_types.add(e["event_type"])
    elif refs["event"] is not None or refs["vehicle"] is not None:
        reply.facts_note = "Historique indisponible : aucun fait ne peut être affiché."
    elif analysis_topics(question):
        return _ask_analysis(question, refs, reply, db, index, generator, analysis_id)

    targeted = refs["event"] is not None or refs["vehicle"] is not None
    if targeted and not event_types:
        reply.documents_note = ("Aucun événement n'est associé à cette question : aucune règle n'est "
                                "recherchée dans les documents (rien à justifier).")
        return reply
    if index is None:
        reply.documents_note = ("Index documentaire non construit : aucune règle documentaire "
                                "n'est citée (bouton « Construire l'index » ou python -m src.rag build).")
        return reply
    if event_types:
        # règles : une recherche par type d'événement, à partir de la requête de règle
        query = question + " " + " ".join(RULE_QUERIES[t] for t in sorted(event_types) if t in RULE_QUERIES)
    else:
        query = question
    reply.documents = rag.answer(query, index, generator)
    reply.documents.question = question
    return reply


def _ask_analysis(question, refs, reply, db, index, generator, analysis_id):
    """Question sur les résultats d'une analyse : faits de la base, puis règles liées."""
    topics = analysis_topics(question)
    if db is None:
        reply.facts_note = "Historique indisponible : aucun résultat d'analyse ne peut être donné."
        return reply
    aid = refs["analysis"] if refs["analysis"] is not None else analysis_id
    if aid is None:
        analyses = db.list_analyses()
        if not analyses:
            reply.facts_note = ("Aucune analyse n'est enregistrée dans l'historique : je ne peux pas "
                                "répondre (lancez d'abord une analyse).")
            return reply
        aid = analyses[0]["id"]
    analysis = db.get_analysis(aid)
    if analysis is None:
        reply.facts_note = f"Aucune analyse n° {aid} dans l'historique."
        return reply
    from .scenes import SceneCatalogError, load_scenes
    try:
        controlled = [sc.video for sc in load_scenes() if sc.controlled]
    except (SceneCatalogError, OSError, ValueError):   # catalogue illisible : aucune scène contrôlée
        controlled = []
    reply.facts.append(xai.explain_analysis(analysis, db.list_events(analysis_id=aid),
                                            db.list_vehicles(aid), topics, controlled))
    rules = [t for t in ("alertes", "vitesse", "calibration") if t in topics]
    if not rules:
        reply.documents_note = ("Réponse tirée des données réelles de l'analyse (aucun document "
                                "nécessaire).")
        return reply
    if index is None:
        reply.documents_note = ("Index documentaire non construit : les règles liées ne sont pas citées "
                                "(bouton « Construire l'index » ou python -m src.rag build).")
        return reply
    extra = {"alertes": "règles des alertes feu rouge excès de vitesse contresens congestion alerte potentielle",
             "vitesse": "estimation de la vitesse calibration zone de mesure km/h",
             "calibration": "calibration vérifiée non vérifiée homographie points image largeur longueur"}
    reply.documents = rag.answer(question + " " + " ".join(extra[t] for t in rules), index, generator)
    reply.documents.question = question
    return reply
