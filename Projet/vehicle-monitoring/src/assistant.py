"""Assistant : lien entre le RAG et l'explicabilité (membre 4).

Pour une question qui vise un véhicule ou un événement (« Pourquoi le véhicule
ID 7 a-t-il reçu une alerte ? ») :
1. les FAITS viennent uniquement des données du système (SQLite + tracks.csv),
   mis en forme par ``src.explainability`` — jamais par un modèle de langage ;
2. les RÈGLES et procédures sont recherchées dans les documents indexés (RAG),
   avec citations ; elles expliquent la règle, pas les circonstances.
Sans référence à un véhicule ou un événement, la question part au RAG seul.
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

    def render(self):
        parts = []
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
    ``index`` : ``RagIndex`` (ou None si l'index n'est pas construit)."""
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
                summary = xai.track_summary(tracks.get(refs["vehicle"], []), xai.speed_mode_of(analysis))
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
