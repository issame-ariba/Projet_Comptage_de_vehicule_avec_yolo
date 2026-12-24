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

Un véhicule réel proche n'est pas retiré : il faudrait qu'il soit à la fois
recouvert à plus de 50 % par un véhicule déjà compté au moment du franchissement
ET recouvert à plus de 60 % pendant plusieurs images avant. Rejoué sur les 28
analyses enregistrées : 3 doubles évités sur 4, aucune autre suppression. Le
4e (San Francisco #351, changement d'ID derrière un cycliste, aucun recouvrement
préalable) n'est PAS corrigé.

Les franchissements écartés ne sont pas comptés mais restent tracés
(``suppressed``, quality.json) avec leur raison.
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


def box_ios(a, b):
    """Part de la boîte ``a`` couverte par ``b``."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1])
    return ix * iy / area if area > 0 else 0.0


class DuplicateCountGuard:
    """Mémoire image par image des boîtes suivies ; décide si un franchissement
    est le double d'un véhicule déjà compté."""

    def __init__(self):
        self.frame = -1
        self.first_seen = {}
        self.last_seen = {}          # id -> (image, boîte)
        self.pair_frames = {}        # (id, id) -> images avec IoU >= PAIR_IOU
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
        if self._age(tid) < YOUNG_FRAMES:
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
            if overlap >= CURRENT_IOU and together >= PAIR_FRAMES:
                return {"rule": "R2 même véhicule sous deux identifiants", "duplicate_of": other,
                        "iou": round(overlap, 3), "overlap_frames": together}
        return None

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
    """Compteur du membre 2 + garde anti-double comptage (aucune autre différence)."""

    def __init__(self, *args, guard=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.guard = guard or DuplicateCountGuard()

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
