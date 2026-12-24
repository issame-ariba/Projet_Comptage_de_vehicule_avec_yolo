"""Lecteur vidéo de l'interface (membre 4) : relecture de la vidéo annotée
d'une analyse ou d'une séquence d'événement (lecture, pause, arrêt, position).

Tout se passe dans le thread Tk avec ``after`` : la lecture suit l'horloge
murale (des images sont sautées si l'affichage prend du retard), sans thread.
"""
import time

import cv2


class VideoPlayer:
    """Pilote une source vidéo ; ``show(frame)`` affiche une image BGR et
    ``on_update(position_s, duree_s, en_lecture)`` met à jour les contrôles."""

    MAX_SKIP = 8

    def __init__(self, tk_root, show, on_update=None):
        self.root, self.show, self.on_update = tk_root, show, on_update or (lambda *a: None)
        self.cap = None
        self.path = None
        self.fps = 25.0
        self.frame_count = 0
        self.index = 0                       # prochaine image à lire
        self.playing = False
        self._job = None
        self._t0 = self._i0 = 0

    # ------------------------------------------------------------ état
    @property
    def is_open(self):
        return self.cap is not None

    @property
    def duration_s(self):
        return self.frame_count / self.fps if self.frame_count else 0.0

    @property
    def position_s(self):
        return max(0, self.index - 1) / self.fps

    # ------------------------------------------------------------ commandes
    def open(self, path, start_s=0.0, autoplay=True):
        """Ouvre ``path`` ; retourne False si la vidéo est illisible."""
        self.close()
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            cap.release()
            return False
        self.cap, self.path = cap, str(path)
        self.fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        if not 1 <= self.fps <= 240:
            self.fps = 25.0
        self.frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        self.seek(start_s)
        if autoplay:
            self.play()
        return True

    def seek(self, seconds):
        if not self.cap:
            return
        target = max(0, int(round(float(seconds) * self.fps)))
        if self.frame_count:
            target = min(target, self.frame_count - 1)
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, target)
        self.index = target
        self._show_next()
        self._t0, self._i0 = time.perf_counter(), self.index

    def play(self):
        if not self.cap or self.playing:
            return
        if self.frame_count and self.index >= self.frame_count:
            self.seek(0)
        self.playing = True
        self._t0, self._i0 = time.perf_counter(), self.index
        self._schedule(1)
        self._notify()

    def pause(self):
        self.playing = False
        self._cancel()
        self._notify()

    def toggle(self):
        (self.pause if self.playing else self.play)()

    def stop(self):
        """Arrêt : retour au début, en pause."""
        if not self.cap:
            return
        self.pause()
        self.seek(0)
        self._notify()

    def close(self):
        self.playing = False
        self._cancel()
        if self.cap is not None:
            self.cap.release()
        self.cap, self.path, self.frame_count, self.index = None, None, 0, 0

    # ------------------------------------------------------------ boucle
    def _cancel(self):
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except Exception:          # fenêtre déjà détruite
                pass
            self._job = None

    def _schedule(self, ms):
        self._job = self.root.after(max(1, int(ms)), self._tick)

    def _show_next(self):
        ok, frame = self.cap.read()
        if not ok:
            return False
        self.index += 1
        self.show(frame)
        return True

    def _tick(self):
        self._job = None
        if not self.playing or not self.cap:
            return
        due = self._i0 + int((time.perf_counter() - self._t0) * self.fps)
        skipped = 0
        while due > self.index and skipped < self.MAX_SKIP:      # rattrape le retard
            if not self.cap.grab():
                break
            self.index += 1
            skipped += 1
        if not self._show_next():
            self.playing = False
            self._notify()
            return
        self._notify()
        ahead = (self.index - self._i0) / self.fps - (time.perf_counter() - self._t0)
        self._schedule(max(1, ahead * 1000))

    def _notify(self):
        self.on_update(self.position_s, self.duration_s, self.playing)
