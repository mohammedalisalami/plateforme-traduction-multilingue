"""Configuration lue dans les variables d'environnement (fichier .env non versionné)."""
import os
from pathlib import Path

BASE = Path(__file__).parent


def charger_env(chemin=BASE / ".env"):
    if not Path(chemin).exists():
        return
    for ligne in Path(chemin).read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#") and "=" in ligne:
            cle, valeur = ligne.split("=", 1)
            os.environ.setdefault(cle.strip(), valeur.strip())


charger_env()


def secret_jwt():
    valeur = os.environ.get("JWT_SECRET", "")
    if len(valeur) < 32:
        raise RuntimeError("JWT_SECRET absent ou trop court : lancez d'abord python init.py")
    return valeur


def base_de_donnees():
    return os.environ.get("DB_PATH") or str(BASE / "plateforme.db")


JETON_MINUTES = 60
TAILLE_MAX_TEXTE = 2000
TAILLE_MAX_LOT = 100
TAILLE_MAX_FICHIER = 200_000          # octets
LANGUES = {"fr": "français", "en": "anglais", "ar": "arabe", "es": "espagnol"}
SEUIL_LANGUE = 0.80                   # en dessous : langue jugée incertaine
SEUIL_SENTIMENT = 0.55                # en dessous : sentiment à vérifier
