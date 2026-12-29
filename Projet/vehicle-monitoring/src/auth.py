"""Authentification et rôles (membre 4, ajouté le 29/12/2026).

- Comptes stockés dans une base SQLite séparée de l'historique des analyses
  (``results/auth.db``, non versionnée) ; mots de passe hachés en **Argon2id**
  (``argon2-cffi``), jamais en clair.
- Deux rôles : ``admin`` (accès complet, comptes et paramètres) et ``operator``
  (analyses, résultats, alertes, explicabilité, RAG, historique, rapports).
- Une ``Session`` n'est valide que si elle a été ouverte par ``AuthService.login``
  (jeton aléatoire connu du service) : un objet fabriqué à la main est refusé.
  Chaque contrôle (``require``) relit le compte en base : un compte désactivé ou
  dont le rôle a changé perd ses droits immédiatement.
- Les comptes de démonstration reçoivent des mots de passe ALÉATOIRES au premier
  lancement ; ils sont écrits dans ``results/COMPTES_DEMO.txt`` (non versionné).
  Aucun mot de passe n'est écrit dans le code source.

Module sans Tk : testable seul (tests/test_auth.py).
"""
import re
import secrets
import unicodedata
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "results" / "auth.db"
DEMO_CREDENTIALS_PATH = PROJECT_ROOT / "results" / "COMPTES_DEMO.txt"

ADMIN, OPERATOR = "admin", "operator"
ROLE_LABELS = {ADMIN: "Administrateur", OPERATOR: "Opérateur"}

# ---------------------------------------------------------------- permissions
ANALYSIS_RUN = "analysis.run"          # lancer / arrêter / revoir une analyse vidéo
RESULTS_VIEW = "results.view"          # tableau de bord, comptages, vitesses
ALERTS_VIEW = "alerts.view"            # page Infractions et événements
ALERTS_REVIEW = "alerts.review"        # marquer un événement confirmé / rejeté / à vérifier
EXPLAIN_VIEW = "explain.view"          # page Explicabilité
RAG_ASK = "rag.ask"                    # poser une question à l'assistant RAG
HISTORY_VIEW = "history.view"          # page Historique
REPORTS_EXPORT = "reports.export"      # exports CSV et rapport PDF
SETTINGS_EDIT = "settings.edit"        # page Paramètres : affichage, modèle, scènes, calibration
CONFIG_CHOOSE = "config.choose"        # charger un fichier de configuration quelconque
RAG_REBUILD = "rag.rebuild"            # reconstruire l'index documentaire
USERS_MANAGE = "users.manage"          # créer / modifier / désactiver des comptes

OPERATOR_PERMISSIONS = frozenset({ANALYSIS_RUN, RESULTS_VIEW, ALERTS_VIEW, ALERTS_REVIEW,
                                  EXPLAIN_VIEW, RAG_ASK, HISTORY_VIEW, REPORTS_EXPORT})
ADMIN_PERMISSIONS = OPERATOR_PERMISSIONS | {SETTINGS_EDIT, CONFIG_CHOOSE, RAG_REBUILD, USERS_MANAGE}
ROLE_PERMISSIONS = {ADMIN: ADMIN_PERMISSIONS, OPERATOR: OPERATOR_PERMISSIONS}
PERMISSION_LABELS = {
    ANALYSIS_RUN: "lancer et revoir des analyses vidéo",
    RESULTS_VIEW: "consulter les résultats",
    ALERTS_VIEW: "consulter les alertes",
    ALERTS_REVIEW: "qualifier les alertes (confirmé / rejeté / à vérifier)",
    EXPLAIN_VIEW: "consulter l'explicabilité",
    RAG_ASK: "interroger l'assistant RAG",
    HISTORY_VIEW: "consulter l'historique",
    REPORTS_EXPORT: "exporter CSV et rapports PDF",
    SETTINGS_EDIT: "modifier les paramètres (affichage, modèle, scènes, calibration)",
    CONFIG_CHOOSE: "charger un fichier de configuration",
    RAG_REBUILD: "reconstruire l'index documentaire",
    USERS_MANAGE: "gérer les comptes utilisateurs",
}

# ---------------------------------------------------------------- règles
USERNAME_RE = re.compile(r"^[a-z][a-z0-9._-]{2,31}$")
PASSWORD_MIN_LENGTH = 10
FULL_NAME_MAX_LENGTH = 80
MAX_FAILED_ATTEMPTS = 5            # échecs consécutifs avant verrouillage temporaire
LOCK_SECONDS = 5 * 60
SESSION_TIMEOUT_S = 30 * 60        # inactivité avant expiration de la session

GENERIC_LOGIN_ERROR = "Identifiant ou mot de passe incorrect."

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL CHECK (role IN ('admin', 'operator')),
    password_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_login_at TEXT,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until REAL
);
CREATE TABLE IF NOT EXISTS auth_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    username TEXT,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""


class AuthError(Exception):
    """Échec de connexion (message destiné à l'utilisateur)."""


class PermissionDenied(Exception):
    """Action interdite pour le rôle de la session."""


class SessionExpired(Exception):
    """Session fermée, expirée, ou compte désactivé / supprimé."""


class AccountError(ValueError):
    """Création ou modification de compte refusée (message destiné à l'utilisateur)."""


def _now():
    return datetime.now().isoformat(timespec="seconds")


def check_username(username):
    username = (username or "").strip().lower()
    if not USERNAME_RE.match(username):
        raise AccountError("Identifiant invalide : 3 à 32 caractères, commençant par une lettre "
                           "(lettres minuscules, chiffres, « . », « _ », « - »).")
    return username


def check_password(password, username=""):
    """Politique minimale : 10 caractères, au moins une lettre et un chiffre,
    différent de l'identifiant."""
    password = password or ""
    if len(password) < PASSWORD_MIN_LENGTH:
        raise AccountError(f"Mot de passe trop court : au moins {PASSWORD_MIN_LENGTH} caractères.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise AccountError("Le mot de passe doit contenir au moins une lettre et un chiffre.")
    if username and username.lower() in password.lower():
        raise AccountError("Le mot de passe ne doit pas contenir l'identifiant.")
    return password


def check_full_name(full_name, required=False):
    """Nom affiché : espaces superflus retirés, au plus 80 caractères, sans caractère
    de contrôle. Vide accepté sauf si ``required`` (compatibilité : les anciens appels
    et les tests créent des comptes sans nom)."""
    name = " ".join(str(full_name or "").split())
    if required and not name:
        raise AccountError("Le nom complet est obligatoire.")
    if len(name) > FULL_NAME_MAX_LENGTH:
        raise AccountError(f"Le nom complet est limité à {FULL_NAME_MAX_LENGTH} caractères.")
    if any(unicodedata.category(c).startswith("C") for c in name):
        raise AccountError("Le nom complet contient un caractère non autorisé.")
    return name


def check_role(role):
    if role not in ROLE_PERMISSIONS:
        raise AccountError(f"Rôle inconnu : {role!r} (attendu : admin ou operator).")
    return role


def generate_password():
    """Mot de passe aléatoire lisible (ex. « K7mq-x4Tr-9wPe »), conforme à la politique."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
        pwd = "-".join(groups)
        if re.search(r"\d", pwd) and re.search(r"[A-Za-z]", pwd):
            return pwd


# ====================================================================== stockage
class AuthStore:
    """Comptes et journal d'authentification (SQLite)."""

    def __init__(self, path=DEFAULT_DB_PATH, hasher=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.hasher = hasher or PasswordHasher()        # Argon2id, paramètres par défaut
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        # hash factice : une vérification a lieu même pour un identifiant inconnu
        self._dummy_hash = self.hasher.hash(secrets.token_hex(16))

    def close(self):
        self.conn.close()

    # -------------------------------------------------------------- lecture
    def get(self, user_id):
        row = self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    def by_username(self, username):
        row = self.conn.execute("SELECT * FROM users WHERE username = ?",
                                ((username or "").strip().lower(),)).fetchone()
        return dict(row) if row else None

    def list_users(self):
        """Comptes SANS le hash du mot de passe."""
        rows = self.conn.execute(
            "SELECT id, username, full_name, role, active, created_at, updated_at, last_login_at, "
            "failed_attempts, locked_until FROM users ORDER BY username").fetchall()
        return [dict(r) for r in rows]

    def count(self):
        return self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def active_admins(self):
        return self.conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1"
                                 ).fetchone()[0]

    def log(self, username, action, detail=""):
        self.conn.execute("INSERT INTO auth_log (at, username, action, detail) VALUES (?, ?, ?, ?)",
                          (_now(), username, action, detail))
        self.conn.commit()

    def recent_log(self, limit=50):
        rows = self.conn.execute("SELECT * FROM auth_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # -------------------------------------------------------------- écriture
    def insert(self, username, full_name, role, password):
        username = check_username(username)
        full_name = check_full_name(full_name)
        check_role(role)
        check_password(password, username)
        if self.by_username(username):
            raise AccountError(f"L'identifiant « {username} » existe déjà.")
        now = _now()
        cur = self.conn.execute(
            "INSERT INTO users (username, full_name, role, password_hash, active, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 1, ?, ?)",
            (username, full_name, role, self.hasher.hash(password), now, now))
        self.conn.commit()
        return cur.lastrowid

    def update(self, user_id, **fields):
        allowed = {"full_name", "role", "active", "password_hash", "last_login_at",
                   "failed_attempts", "locked_until"}
        assert set(fields) <= allowed, set(fields) - allowed
        sets = ", ".join(f"{k} = ?" for k in fields) + ", updated_at = ?"
        self.conn.execute(f"UPDATE users SET {sets} WHERE id = ?", (*fields.values(), _now(), user_id))
        self.conn.commit()

    def verify(self, user, password):
        """True si le mot de passe correspond au hash (temps constant d'Argon2)."""
        try:
            self.hasher.verify(user["password_hash"], password or "")
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
        if self.hasher.check_needs_rehash(user["password_hash"]):
            self.update(user["id"], password_hash=self.hasher.hash(password))
        return True

    def burn_time(self, password):
        """Vérification factice (identifiant inconnu) : même durée qu'un vrai essai."""
        try:
            self.hasher.verify(self._dummy_hash, password or "")
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            pass


# ====================================================================== sessions
@dataclass
class Session:
    user_id: int
    username: str
    full_name: str
    role: str
    token: str = field(repr=False)
    started_at: float = field(default_factory=time.monotonic)
    last_activity: float = field(default_factory=time.monotonic)
    closed: bool = False
    closed_reason: str = ""

    @property
    def role_label(self):
        return ROLE_LABELS.get(self.role, self.role)

    @property
    def display_name(self):
        return self.full_name or self.username

    def can(self, permission):
        """Vérification locale (affichage) ; la vérification qui fait foi est ``AuthService.require``."""
        return not self.closed and permission in ROLE_PERMISSIONS.get(self.role, ())


class AuthService:
    """Connexion, déconnexion, sessions, contrôle des permissions et gestion des comptes."""

    def __init__(self, store, timeout_s=SESSION_TIMEOUT_S, clock=time.monotonic, wall=time.time):
        self.store = store
        self.timeout_s = timeout_s
        self.clock, self.wall = clock, wall
        self._sessions = {}

    # -------------------------------------------------------------- connexion
    def login(self, username, password):
        """Ouvre une session ou lève ``AuthError`` (message affichable)."""
        name = (username or "").strip().lower()
        if not name or not password:
            raise AuthError("Saisissez l'identifiant et le mot de passe.")
        user = self.store.by_username(name)
        if user is None:
            self.store.burn_time(password)
            self.store.log(name, "login_failed", "identifiant inconnu")
            raise AuthError(GENERIC_LOGIN_ERROR)
        now = self.wall()
        if user["locked_until"] and user["locked_until"] > now:
            minutes = max(1, round((user["locked_until"] - now) / 60))
            self.store.log(name, "login_refused", "compte verrouillé")
            raise AuthError(f"Trop d'échecs de connexion : compte verrouillé pendant encore "
                            f"{minutes} min environ.")
        if not self.store.verify(user, password):
            failed = user["failed_attempts"] + 1
            locked = now + LOCK_SECONDS if failed >= MAX_FAILED_ATTEMPTS else None
            self.store.update(user["id"], failed_attempts=0 if locked else failed, locked_until=locked)
            self.store.log(name, "login_failed", "mot de passe incorrect"
                           + (" ; compte verrouillé 5 min" if locked else ""))
            if locked:
                raise AuthError(f"{GENERIC_LOGIN_ERROR} Trop d'échecs : compte verrouillé "
                                f"{LOCK_SECONDS // 60} minutes.")
            raise AuthError(GENERIC_LOGIN_ERROR)
        # mot de passe correct : on peut dire que le compte est désactivé
        if not user["active"]:
            self.store.log(name, "login_refused", "compte désactivé")
            raise AuthError("Ce compte est désactivé. Contactez un administrateur.")
        self.store.update(user["id"], failed_attempts=0, locked_until=None, last_login_at=_now())
        session = Session(user["id"], user["username"], user["full_name"], user["role"],
                          secrets.token_urlsafe(32), self.clock(), self.clock())
        self._sessions[session.token] = session
        self.store.log(name, "login", ROLE_LABELS[user["role"]])
        return session

    def logout(self, session, reason="déconnexion"):
        if session is None or session.closed:
            return
        session.closed = True
        session.closed_reason = reason
        self._sessions.pop(session.token, None)
        self.store.log(session.username, "logout", reason)

    def touch(self, session):
        """Activité de l'utilisateur : repousse l'expiration."""
        if session is not None and not session.closed:
            session.last_activity = self.clock()

    def is_expired(self, session):
        return self.clock() - session.last_activity > self.timeout_s

    def validate(self, session):
        """Session encore valable ? Relit le compte en base. Lève ``SessionExpired``."""
        if session is None or session.closed or self._sessions.get(session.token) is not session:
            why = f" ({session.closed_reason})" if session is not None and session.closed_reason else ""
            raise SessionExpired(f"Session fermée{why} : reconnectez-vous.")
        if self.is_expired(session):
            self.logout(session, "expiration (inactivité)")
            raise SessionExpired(f"Session expirée après {self.timeout_s // 60} min d'inactivité : "
                                 "reconnectez-vous.")
        user = self.store.get(session.user_id)
        if user is None or not user["active"]:
            self.logout(session, "compte désactivé pendant la session")
            raise SessionExpired("Ce compte a été désactivé : session fermée.")
        if user["role"] != session.role:          # rôle modifié : les droits suivent la base
            session.role = user["role"]
        return session

    def require(self, session, permission):
        """Contrôle d'accès : lève ``SessionExpired`` ou ``PermissionDenied``."""
        self.validate(session)
        if permission not in ROLE_PERMISSIONS[session.role]:
            self.store.log(session.username, "access_denied", permission)
            raise PermissionDenied(f"Accès refusé : le rôle {session.role_label} ne permet pas de "
                                   f"{PERMISSION_LABELS.get(permission, permission)}.")
        self.touch(session)
        return session

    # -------------------------------------------------------------- comptes (admin)
    def create_user(self, actor, username, full_name, role, password, require_full_name=False):
        """Crée un compte. ``require_full_name=True`` (page User Management) refuse un nom
        vide ; la valeur par défaut garde le comportement des anciens appels."""
        self.require(actor, USERS_MANAGE)
        full_name = check_full_name(full_name, required=require_full_name)
        uid = self.store.insert(username, full_name, role, password)
        self.store.log(actor.username, "user_created", f"{username.strip().lower()} ({role})")
        return uid

    def update_user(self, actor, user_id, full_name=None, role=None, require_full_name=False):
        """``full_name=None`` : nom inchangé. ``require_full_name=True`` refuse un nom vide."""
        self.require(actor, USERS_MANAGE)
        user = self._existing(user_id)
        fields = {}
        if full_name is not None:
            fields["full_name"] = check_full_name(full_name, required=require_full_name)
        if role is not None and role != user["role"]:
            check_role(role)
            if user_id == actor.user_id:
                raise AccountError("Vous ne pouvez pas modifier votre propre rôle.")
            if user["role"] == ADMIN and user["active"] and self.store.active_admins() <= 1:
                raise AccountError("Impossible : ce compte est le dernier administrateur actif.")
            fields["role"] = role
        if fields:
            self.store.update(user_id, **fields)
            self.store.log(actor.username, "user_updated", f"{user['username']} : {', '.join(fields)}")
        return self.store.get(user_id)

    def set_active(self, actor, user_id, active):
        self.require(actor, USERS_MANAGE)
        user = self._existing(user_id)
        if not active:
            if user_id == actor.user_id:
                raise AccountError("Vous ne pouvez pas désactiver votre propre compte.")
            if user["role"] == ADMIN and user["active"] and self.store.active_admins() <= 1:
                raise AccountError("Impossible : ce compte est le dernier administrateur actif.")
        self.store.update(user_id, active=int(bool(active)), failed_attempts=0, locked_until=None)
        self.store.log(actor.username, "user_enabled" if active else "user_disabled", user["username"])
        if not active:                       # ferme les sessions ouvertes de ce compte
            for s in [s for s in self._sessions.values() if s.user_id == user_id]:
                self.logout(s, "compte désactivé par un administrateur")

    def reset_password(self, actor, user_id, new_password):
        self.require(actor, USERS_MANAGE)
        user = self._existing(user_id)
        check_password(new_password, user["username"])
        self.store.update(user_id, password_hash=self.store.hasher.hash(new_password),
                          failed_attempts=0, locked_until=None)
        self.store.log(actor.username, "password_reset", user["username"])

    def _existing(self, user_id):
        user = self.store.get(user_id)
        if user is None:
            raise AccountError("Compte introuvable.")
        return user


# ====================================================================== démonstration
DEMO_ACCOUNTS = (("admin", "Administrateur (démonstration)", ADMIN),
                 ("operateur", "Opérateur (démonstration)", OPERATOR))


def write_demo_credentials(path, accounts):
    """Fichier destiné à la démonstration (dans results/, non versionné)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["COMPTES DE DÉMONSTRATION — Surveillance intelligente du trafic routier",
             f"Générés le {_now()} par src/auth.py (mots de passe aléatoires).",
             "",
             "Ce fichier est le SEUL endroit où ces mots de passe sont écrits en clair :",
             "la base results/auth.db ne contient que leur hash Argon2id.",
             "Il est dans results/, ignoré par Git : ne pas le versionner ni le diffuser.",
             "Pour régénérer : .venv\\Scripts\\python.exe tools\\comptes_demo.py --reinitialiser",
             ""]
    for username, full_name, role, password in accounts:
        lines += [f"Rôle        : {ROLE_LABELS[role]}",
                  f"Identifiant : {username}",
                  f"Mot de passe: {password}",
                  ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def ensure_demo_accounts(store, credentials_path=DEMO_CREDENTIALS_PATH):
    """Base vide : crée les deux comptes de démonstration (mots de passe aléatoires)
    et écrit le fichier d'identifiants. Base non vide : ne fait rien. Retourne la
    liste des comptes créés (vide si rien n'a été créé)."""
    if store.count():
        return []
    created = []
    for username, full_name, role in DEMO_ACCOUNTS:
        password = generate_password()
        store.insert(username, full_name, role, password)
        created.append((username, full_name, role, password))
    store.log(None, "demo_accounts_created", ", ".join(c[0] for c in created))
    write_demo_credentials(credentials_path, created)
    return created


def reset_demo_accounts(store, credentials_path=DEMO_CREDENTIALS_PATH):
    """Recrée ou réinitialise les deux comptes de démonstration (nouveaux mots de
    passe aléatoires, comptes réactivés, rôle d'origine). Les autres comptes ne
    sont pas modifiés."""
    out = []
    for username, full_name, role in DEMO_ACCOUNTS:
        password = generate_password()
        user = store.by_username(username)
        if user is None:
            store.insert(username, full_name, role, password)
        else:
            store.update(user["id"], password_hash=store.hasher.hash(password), active=1, role=role,
                         failed_attempts=0, locked_until=None)
        out.append((username, full_name, role, password))
    store.log(None, "demo_accounts_reset", ", ".join(c[0] for c in out))
    write_demo_credentials(credentials_path, out)
    return out
