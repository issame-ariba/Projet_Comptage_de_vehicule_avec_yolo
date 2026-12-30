"""Comptes de démonstration (authentification, src/auth.py).

    .venv\\Scripts\\python.exe tools\\comptes_demo.py              # crée les 2 comptes si la base est vide
    .venv\\Scripts\\python.exe tools\\comptes_demo.py --liste      # liste les comptes (sans mot de passe)
    .venv\\Scripts\\python.exe tools\\comptes_demo.py --reinitialiser
        # nouveaux mots de passe aléatoires pour « admin » et « operateur »
        # (comptes réactivés, rôle d'origine) ; les autres comptes ne changent pas

Les mots de passe sont écrits UNIQUEMENT dans results/COMPTES_DEMO.txt (non
versionné) ; la base results/auth.db ne contient que leur hash Argon2id.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import auth  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", default=str(auth.DEFAULT_DB_PATH), help="base des comptes (SQLite)")
    p.add_argument("--fichier", default=str(auth.DEMO_CREDENTIALS_PATH),
                   help="fichier des identifiants de démonstration")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--reinitialiser", action="store_true")
    g.add_argument("--liste", action="store_true")
    args = p.parse_args(argv)
    store = auth.AuthStore(args.base)
    try:
        if args.liste:
            for u in store.list_users():
                print(f"{u['username']:<16} {auth.ROLE_LABELS[u['role']]:<15} "
                      f"{'actif' if u['active'] else 'désactivé':<10} {u['full_name']}")
            return 0
        if args.reinitialiser:
            done = auth.reset_demo_accounts(store, args.fichier)
        else:
            done = auth.ensure_demo_accounts(store, args.fichier)
        if done:
            print(f"Comptes : {', '.join(d[0] for d in done)}. Identifiants écrits dans {args.fichier}")
        else:
            print("La base contient déjà des comptes : rien n'a été créé "
                  "(--reinitialiser pour régénérer les mots de passe de démonstration).")
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
