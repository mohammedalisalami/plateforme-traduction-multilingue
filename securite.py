"""Authentification JWT, rôles, limitation de débit et journalisation."""
import logging
import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config
import db

journal = logging.getLogger("plateforme")
porteur = HTTPBearer(auto_error=False)


class ErreurAPI(Exception):
    def __init__(self, statut, code, message, details=None):
        self.statut, self.code, self.message, self.details = statut, code, message, details or []


def masquer(texte):
    """Masque les adresses e-mail et les longues suites de chiffres."""
    texte = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", texte)
    return re.sub(r"\+?\d[\d .-]{6,}\d", "[numéro]", texte)


class Limiteur:
    """Fenêtre glissante d'une minute, en mémoire (un seul processus)."""

    def __init__(self):
        self.appels = defaultdict(deque)
        self.verrou = threading.Lock()

    def verifier(self, cle, maximum, fenetre=60):
        maintenant = time.monotonic()
        with self.verrou:
            file = self.appels[cle]
            while file and maintenant - file[0] > fenetre:
                file.popleft()
            if len(file) >= maximum:
                raise ErreurAPI(429, "RATE_LIMITED", "Trop de requêtes, réessayez dans une minute.")
            file.append(maintenant)


limiteur = Limiteur()


def creer_jeton(u):
    expiration = datetime.now(timezone.utc) + timedelta(minutes=config.JETON_MINUTES)
    return jwt.encode({"sub": u["nom"], "exp": expiration}, config.secret_jwt(), algorithm="HS256")


def utilisateur_courant(request: Request, identite: HTTPAuthorizationCredentials = Depends(porteur)):
    if identite is None:
        raise ErreurAPI(401, "UNAUTHORIZED", "Jeton d'accès manquant.")
    try:
        contenu = jwt.decode(identite.credentials, config.secret_jwt(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise ErreurAPI(401, "UNAUTHORIZED", "Jeton invalide ou expiré.")
    u = db.utilisateur(contenu.get("sub"))
    if u is None or not u["actif"]:
        raise ErreurAPI(401, "UNAUTHORIZED", "Compte inconnu ou désactivé.")
    request.state.utilisateur = u["nom"]
    limiteur.verifier(("api", u["nom"]), 60)
    return u


def role_requis(*roles):
    def controle(u=Depends(utilisateur_courant)):
        if u["role"] not in roles:
            raise ErreurAPI(403, "FORBIDDEN", "Droits insuffisants.")
        return u

    return controle
