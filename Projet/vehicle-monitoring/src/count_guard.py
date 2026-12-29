"""Garde anti-double comptage (membre 4), au-dessus du compteur du membre 2.

``VehicleTrackerCounter`` (src/tracking_count.py, membre 2, non modifié) compte
chaque identifiant qui franchit la ligne. Deux causes de double comptage ont
été DÉMONTRÉES sur les vidéos réelles (docs/verification_categories/
etiquettes_manuelles.json, 24/12/2026) :

R1  boîte géante éphémère : une piste toute neuve (< YOUNG_FRAMES images)
    dont la boîte englobe presque entièrement (>= NEST_IOS) une piste déjà
    établie (>= ESTABLISHED_FRAMES images). Cas Lysaker #463 : boîte de 3
    images sur le bus #436 et des voitures voisines.
R2  même véhicule suivi sous deux identifiants : la piste qui franchit
    recouvre (IoU >= CURRENT_IOU) une piste DÉJÀ comptée, vue il y a au plus
    RECENT_FRAMES images, et les deux boîtes se sont déjà recouvertes
    (IoU >= PAIR_IOU) pendant au moins PAIR_FRAMES images. Cas A40 #173/#174
    (boîte du camion entier + boîte partielle) et San Francisco #4/#26
    (boîtes « car » et « truck » sur le même camion).

R3  boîte partielle d'un véhicule déjà compté (ajout du 25/12/2026) : la piste
    qui franchit recouvre (IoU >= CURRENT_IOU) une piste comptée AVANT
    l'apparition de cette nouvelle piste, et sa boîte a déjà été contenue
    (>= NEST_IOS de son aire) dans celle de ce véhicule pendant au moins
    PAIR_FRAMES images. Cas San Francisco #351 : une boîte du haut du SUV #250
    (déjà compté), masqué par un cycliste, contenue dans #250 pendant 7 images,
    puis reprise en grande boîte qui passe la ligne.

Un véhicule réel proche n'est pas retiré :
- R2 et R3 exigent un recouvrement d'au moins 50 % (IoU) avec un véhicule DÉJÀ
  compté au moment du franchissement : une petite voiture devant ou derrière un
  camion a une IoU faible avec lui ;
- R2 exige en plus un recouvrement préalable sur plusieurs images ; R3 exige
  que la nouvelle boîte ait été entièrement contenue dans le véhicule compté,
  apparu et compté avant elle.
Vérification : rejeu de toutes les analyses enregistrées (deux modèles) et
contrôle à l'image de chaque franchissement écarté
(tools/diagnostic_comptage.py rejouer, docs/verification_comptage/).

Les franchissements écartés ne sont pas comptés mais restent tracés
(``suppressed``, quality.json) avec leur raison.

E1  entrée tardive (ajout du 25/12/2026, la seule règle qui AJOUTE un comptage) :
    le compteur du membre 2 ne compte que le passage prev_y -> curr_y ; un
    véhicule détecté pour la première fois alors que son centroïde vient juste
    de passer la ligne (au plus ENTRY_MAX_PAST de la hauteur de sa boîte, la
    boîte chevauchant encore la ligne) n'était jamais compté. E1 le compte s'il
    s'éloigne ensuite de la ligne (ENTRY_MIN_MOVE de sa hauteur en ENTRY_FRAMES
    images) et s'il ne reprend pas un véhicule déjà compté (IoU >= SWITCH_IOU
    avec un véhicule compté visible, ou disparu depuis <= SWITCH_FRAMES images) ;
    R1-R3 s'appliquent aussi à ce franchissement. Cas Tampere #146 (validation).
    Les ajouts sont tracés (``late_entries``, quality.json).
"""
from .tracking_count import VehicleTrackerCounter
from .violations import box_iou

YOUNG_FRAMES = 5
ESTABLISHED_FRAMES = 10
NEST_IOS = 0.9
CURRENT_IOU = 0.5
PAIR_IOU = 0.6
PAIR_FRAMES = 3
RECENT_FRAMES = 5
# E1 (entrée tardive), réglée sur les vidéos de VALIDATION uniquement (parking, Tampere,
# Jiangsu ; grille 0,1/0,25/0,5 x 0,05/0,1/0,2 x 3/5/8 images) : réglage retenu = celui
# qui ajoute un véhicule manqué sans ajouter de double ni de faux positif (§ 14 du rapport).
ENTRY_MAX_PAST = 0.25   # centroïde au plus à 25 % de la hauteur de boîte après la ligne
ENTRY_FRAMES = 3        # observation avant décision
ENTRY_MIN_MOVE = 0.20   # éloignement minimal de la ligne (fraction de la hauteur de boîte)
SWITCH_IOU = 0.2        # recouvrement avec un véhicule compté => reprise d'ID, pas d'ajout
SWITCH_FRAMES = 30      # « disparu récemment » (= max_missed du compteur du membre 2)


def box_ios(a, b):
    """Part de la boîte ``a`` couverte par ``b``."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1])
    return ix * iy / area if area > 0 else 0.0


class DuplicateCountGuard:
    """Mémoire image par image des boîtes suivies ; décide si un franchissement
    est le double d'un véhicule déjà compté."""

    # R1-R3 écartent des doubles ; E1 (appliquée par GuardedTrackerCounter) ajoute
    # les entrées tardives. Un sous-ensemble sert aux comparaisons avant/après.
    ALL_RULES = ("R1", "R2", "R3", "E1")
    DEFAULT_RULES = ALL_RULES

    def __init__(self, rules=DEFAULT_RULES):
        self.rules = frozenset(rules)   # règles actives (toutes par défaut ; sous-ensemble = comparaison avant/après)
        self.frame = -1
        self.first_seen = {}
        self.last_seen = {}          # id -> (image, boîte)
        self.pair_frames = {}        # (id, id) -> images avec IoU >= PAIR_IOU
        self.nest_frames = {}        # (petite, grande) -> images où petite est contenue dans grande
        self.counted_at = {}         # id -> image du comptage
        self.current = {}
        self.suppressed = {}         # id -> {"frame", "rule", "duplicate_of", ...}

    def observe(self, boxes):
        """``boxes`` : {id: [x1, y1, x2, y2]} des véhicules de l'image courante."""
        self.frame += 1
        for tid, box in self.current.items():
            self.last_seen[tid] = (self.frame - 1, box)
        self.current = {tid: list(map(float, box)) for tid, box in boxes.items()}
        ids = list(self.current)
        for tid in ids:
            self.first_seen.setdefault(tid, self.frame)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if box_iou(self.current[a], self.current[b]) >= PAIR_IOU:
                    key = (a, b) if str(a) < str(b) else (b, a)
                    self.pair_frames[key] = self.pair_frames.get(key, 0) + 1
                for small, big in ((a, b), (b, a)):
                    if box_ios(self.current[small], self.current[big]) >= NEST_IOS:
                        self.nest_frames[(small, big)] = self.nest_frames.get((small, big), 0) + 1

    def _age(self, tid):
        return self.frame - self.first_seen.get(tid, self.frame)

    def _recent_box(self, tid):
        if tid in self.current:
            return self.current[tid]
        seen = self.last_seen.get(tid)
        if seen and self.frame - seen[0] <= RECENT_FRAMES:
            return seen[1]
        return None

    def check(self, tid, counted_ids):
        """Raison du refus (dict) si le franchissement de ``tid`` est un double, sinon None."""
        box = self.current.get(tid)
        if box is None:
            return None
        if "R1" in self.rules and self._age(tid) < YOUNG_FRAMES:
            for other, obox in self.current.items():
                if (other != tid and self._age(other) >= ESTABLISHED_FRAMES
                        and box_ios(obox, box) >= NEST_IOS):
                    return {"rule": "R1 boîte géante éphémère", "duplicate_of": other,
                            "age_frames": self._age(tid), "covered": round(box_ios(obox, box), 3)}
        for other in counted_ids:
            if other == tid:
                continue
            obox = self._recent_box(other)
            if obox is None:
                continue
            overlap = box_iou(box, obox)
            key = (tid, other) if str(tid) < str(other) else (other, tid)
            together = self.pair_frames.get(key, 0)
            if "R2" in self.rules and overlap >= CURRENT_IOU and together >= PAIR_FRAMES:
                return {"rule": "R2 même véhicule sous deux identifiants", "duplicate_of": other,
                        "iou": round(overlap, 3), "overlap_frames": together}
            nested = self.nest_frames.get((tid, other), 0)
            counted_before = self.counted_at.get(other, self.frame) < self.first_seen.get(tid, -1)
            if "R3" in self.rules and overlap >= CURRENT_IOU and nested >= PAIR_FRAMES and counted_before:
                return {"rule": "R3 boîte partielle d'un véhicule déjà compté", "duplicate_of": other,
                        "iou": round(overlap, 3), "nested_frames": nested}
        return None

    def mark_counted(self, tid):
        self.counted_at.setdefault(tid, self.frame)

    def reject(self, tid, counted_ids):
        if tid in self.suppressed:
            return True
        reason = self.check(tid, counted_ids)
        if reason:
            self.suppressed[tid] = {"frame": self.frame, **reason}
            return True
        return False

    def report(self):
        return {str(k): v for k, v in sorted(self.suppressed.items(), key=lambda kv: kv[1]["frame"])}


class GuardedTrackerCounter(VehicleTrackerCounter):
    """Compteur du membre 2 + garde anti-double comptage + règle E1 (entrée tardive)."""

    def __init__(self, *args, guard=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.guard = guard or DuplicateCountGuard()
        self._entries = {}       # id -> (image, cy, boîte, côté) : apparus juste après la ligne
        self.late_entries = {}   # id -> détail des franchissements comptés par E1
        self.late_entries_refused = {}  # id -> raison (traçabilité)

    def update(self, detections):
        visible = super().update(detections)
        if "E1" in self.guard.rules:
            self._check_late_entries(visible)
        return visible

    def _check_late_entries(self, visible):
        """E1 : un véhicule détecté pour la première fois alors que son centroïde
        vient juste de passer la ligne (sa boîte chevauche encore la ligne) ne
        peut pas être compté par le franchissement prev_y -> curr_y. On le compte
        s'il s'éloigne ensuite de la ligne (même côté, ENTRY_MIN_MOVE de la
        hauteur de sa boîte en ENTRY_FRAMES images) et si ce n'est pas la reprise
        d'un véhicule déjà compté (changement d'ID après la ligne)."""
        f = self.guard.frame
        for v in visible:
            tid = v["id"]
            if tid in self.counted_ids:
                self._entries.pop(tid, None)
                continue
            x1, y1, x2, y2 = map(float, v["bbox"])
            cy = v["centroid"][1]
            if self.guard.first_seen.get(tid) == f:
                past = cy - self.line_y
                h = max(1.0, y2 - y1)
                if past != 0 and y1 < self.line_y < y2 and abs(past) <= ENTRY_MAX_PAST * h:
                    self._entries[tid] = (f, cy, [x1, y1, x2, y2], 1 if past > 0 else -1)
                continue
            entry = self._entries.get(tid)
            if entry is None or f - entry[0] < ENTRY_FRAMES:
                continue
            del self._entries[tid]
            f0, y0, box0, side = entry
            moved = (cy - y0) * side
            if moved < ENTRY_MIN_MOVE * (box0[3] - box0[1]) or (cy - self.line_y) * side <= 0:
                continue      # immobile, revenu vers la ligne ou mouvement latéral : pas une entrée
            reason = self._resumed_counted(tid, box0, f0)
            if reason:
                self.late_entries_refused[tid] = {"frame": f, **reason}
                continue
            direction = "down" if side > 0 else "up"
            self._check_line_crossing(tid, v["class"], self.line_y - side * 0.5, cy, direction)
            if tid in self.counted_ids:
                self.late_entries[tid] = {"frame": f, "rule": "E1 entrée tardive juste après la ligne",
                                          "first_frame": f0, "first_offset_px": round(abs(y0 - self.line_y), 1),
                                          "moved_px": round(moved, 1)}

    def _resumed_counted(self, tid, box0, f0):
        """Le nouvel ID reprend-il un véhicule déjà compté ? (refus E1)"""
        for other in self.counted_ids:
            if other == tid:
                continue
            if other in self.guard.current and box_iou(self.guard.current[other], box0) >= SWITCH_IOU:
                return {"reason": "chevauche un véhicule compté visible", "other": other}
            seen = self.guard.last_seen.get(other)
            if (seen and other not in self.guard.current and 0 <= f0 - seen[0] <= SWITCH_FRAMES
                    and box_iou(seen[1], box0) >= SWITCH_IOU):
                return {"reason": "reprise d'un véhicule compté disparu", "other": other}
        return None

    def _match(self, detections, centroids):
        ids = super()._match(detections, centroids)
        self.guard.observe({ids[i]: d["bbox"] for i, d in enumerate(detections)})
        return ids

    def _check_line_crossing(self, track_id, vehicle_class, prev_y, curr_y, direction):
        if track_id in self.counted_ids:
            return
        crossed = prev_y < self.line_y <= curr_y or prev_y > self.line_y >= curr_y
        if crossed and self.guard.reject(track_id, self.counted_ids):
            return
        super()._check_line_crossing(track_id, vehicle_class, prev_y, curr_y, direction)
        if track_id in self.counted_ids:
            self.guard.mark_counted(track_id)
