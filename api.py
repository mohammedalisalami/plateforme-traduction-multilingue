"""API REST versionnée : uvicorn api:app"""
import csv
import io
import logging
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, File, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

import config
import db
import ia
import schemas
from securite import (ErreurAPI, creer_jeton, journal, limiteur, masquer, role_requis,
                      utilisateur_courant)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


@asynccontextmanager
async def demarrage(_):
    config.secret_jwt()          # arrêt immédiat si la configuration manque
    db.initialiser()
    yield


app = FastAPI(title="Plateforme de traduction et d'analyse multilingue", version="1.0.0",
              lifespan=demarrage)


def reponse(data, message="OK", statut=200):
    return JSONResponse({"success": True, "data": data, "message": message}, status_code=statut)


def erreur(statut, code, message, details=None):
    return JSONResponse({"success": False,
                         "error": {"code": code, "message": message, "details": details or []}},
                        status_code=statut)


@app.exception_handler(ErreurAPI)
async def gerer_api(_, e):
    return erreur(e.statut, e.code, e.message, e.details)


@app.exception_handler(RequestValidationError)
async def gerer_validation(_, e):
    # On ne renvoie pas la valeur reçue : elle peut contenir un mot de passe.
    details = [{"champ": ".".join(str(p) for p in x["loc"][1:]), "message": x["msg"]} for x in e.errors()]
    if any(x["type"] == "json_invalid" for x in e.errors()):
        return erreur(400, "BAD_REQUEST", "JSON mal formé.")
    return erreur(422, "VALIDATION_ERROR", "Données non conformes.", details)


@app.exception_handler(HTTPException)
async def gerer_http(_, e):
    return erreur(e.status_code, "HTTP_ERROR", str(e.detail))


@app.exception_handler(ia.ModeleIndisponible)
async def gerer_modele(_, e):
    journal.error("%s", e)
    return erreur(503, "MODEL_UNAVAILABLE", "Le service IA est indisponible.")


@app.middleware("http")
async def journaliser(request: Request, suite):
    debut = time.perf_counter()
    try:
        r = await suite(request)
    except Exception:
        journal.exception("Erreur interne sur %s", request.url.path)
        r = erreur(500, "INTERNAL_ERROR", "Erreur interne.")
    # Jamais de corps de requête ni de jeton dans les journaux.
    journal.info("%s %s %s %s %.0fms", getattr(request.state, "utilisateur", "-"), request.method,
                 request.url.path, r.status_code, 1000 * (time.perf_counter() - debut))
    return r


@app.get("/api/v1/health")
def sante():
    return reponse({"etat": "ok"})


@app.post("/api/v1/auth/login")
def connexion(corps: schemas.Connexion, request: Request):
    limiteur.verifier(("login", request.client.host if request.client else "?"), 10)
    u = db.utilisateur(corps.nom)
    if u is None or not u["actif"] or not db.verifier(corps.mot_de_passe, u["empreinte"]):
        journal.warning("Échec de connexion pour %s", masquer(corps.nom))
        raise ErreurAPI(401, "UNAUTHORIZED", "Identifiants incorrects.")
    return reponse({"jeton": creer_jeton(u), "role": u["role"], "langue_cible": u["langue_cible"],
                    "expire_dans_minutes": config.JETON_MINUTES})


@app.post("/api/v1/langue/detecter")
def detecter(corps: schemas.Texte, u=Depends(utilisateur_courant)):
    langue, score, candidats = ia.detecter(corps.texte)
    return reponse({"langue": langue, "score": score, "candidats": candidats,
                    "prise_en_charge": langue in config.LANGUES,
                    "incertaine": score < config.SEUIL_LANGUE})


@app.post("/api/v1/traduction")
def traduction(corps: schemas.Traduction, u=Depends(utilisateur_courant)):
    source = corps.langue_source or ia.detecter(corps.texte)[0]
    if source not in config.LANGUES:
        raise ErreurAPI(422, "UNSUPPORTED_LANGUAGE", "Langue source non prise en charge ou non identifiée.")
    texte, notes = ia.traduire(corps.texte, source, corps.langue_cible)
    return reponse({"original": corps.texte, "langue_source": source, "langue_cible": corps.langue_cible,
                    "traduction": texte, "avertissements": notes})


@app.post("/api/v1/sentiment")
def analyse_sentiment(corps: schemas.Texte, u=Depends(utilisateur_courant)):
    emotion, score = ia.sentiment(corps.texte)
    return reponse({"sentiment": emotion, "score": score,
                    "validation_humaine_requise": score < config.SEUIL_SENTIMENT})


def traiter(texte, cible, u):
    r = ia.analyser(texte, cible or u["langue_cible"])
    r["id"] = db.enregistrer(u["id"], r)
    return r


@app.post("/api/v1/analyse-complete", status_code=201)
def analyse_complete(corps: schemas.AnalyseComplete, u=Depends(utilisateur_courant)):
    return reponse(traiter(corps.texte, corps.langue_cible, u), "Analyse réalisée", 201)


def traiter_lot(textes, cible, u):
    limiteur.verifier(("lot", u["nom"]), 5)
    resultats, erreurs = [], []
    for numero, texte in enumerate(textes, 1):
        texte = (texte or "").strip()
        if not texte or len(texte) > config.TAILLE_MAX_TEXTE:
            erreurs.append({"ligne": numero, "message": "Texte vide" if not texte else "Texte trop long"})
            continue
        try:
            resultats.append({"ligne": numero, **traiter(texte, cible, u)})
        except Exception:
            journal.exception("Échec de la ligne %s", numero)
            erreurs.append({"ligne": numero, "message": "Analyse impossible"})
    return reponse({"resultats": resultats, "erreurs": erreurs,
                    "traitees": len(resultats), "rejetees": len(erreurs)}, "Lot traité", 201)


@app.post("/api/v1/analyse-lot", status_code=201)
def analyse_lot(corps: schemas.Lot, u=Depends(utilisateur_courant)):
    return traiter_lot(corps.textes, corps.langue_cible, u)


@app.post("/api/v1/analyse-lot/fichier", status_code=201)
def analyse_fichier(fichier: UploadFile = File(...), langue_cible: Optional[schemas.Langue] = None,
                    u=Depends(utilisateur_courant)):
    if not (fichier.filename or "").lower().endswith(".csv"):
        raise ErreurAPI(422, "VALIDATION_ERROR", "Un fichier .csv est attendu.")
    contenu = fichier.file.read(config.TAILLE_MAX_FICHIER + 1)
    if len(contenu) > config.TAILLE_MAX_FICHIER:
        raise ErreurAPI(422, "VALIDATION_ERROR", "Fichier trop volumineux.")
    try:
        lecteur = csv.DictReader(io.StringIO(contenu.decode("utf-8-sig")))
        if "texte" not in (lecteur.fieldnames or []):
            raise ErreurAPI(422, "VALIDATION_ERROR", "Colonne « texte » absente.")
        textes = [ligne["texte"] for ligne in lecteur]
    except (UnicodeDecodeError, csv.Error):
        raise ErreurAPI(400, "BAD_REQUEST", "CSV illisible (encodage UTF-8 attendu).")
    if not 1 <= len(textes) <= config.TAILLE_MAX_LOT:
        raise ErreurAPI(422, "VALIDATION_ERROR", f"Le fichier doit contenir 1 à {config.TAILLE_MAX_LOT} lignes.")
    return traiter_lot(textes, langue_cible, u)


def portee(u):
    """Un agent ne voit que ses propres analyses."""
    return u["id"] if u["role"] == "agent" else None


@app.get("/api/v1/analyses")
def analyses(langue: Optional[str] = None, sentiment: Optional[str] = None, priorite: Optional[str] = None,
             limite: int = 50, decalage: int = 0, u=Depends(utilisateur_courant)):
    if not 1 <= limite <= 200 or decalage < 0:
        raise ErreurAPI(422, "VALIDATION_ERROR", "Pagination invalide.")
    total, lignes = db.historique(portee(u), langue, sentiment, priorite, limite, decalage)
    return reponse({"total": total, "elements": lignes})


@app.get("/api/v1/analyses/export")
def exporter(u=Depends(utilisateur_courant)):
    _, lignes = db.historique(portee(u), limite=10_000)
    sortie = io.StringIO()
    if lignes:
        w = csv.DictWriter(sortie, fieldnames=lignes[0].keys())
        w.writeheader()
        for ligne in lignes:
            # Neutralise les formules qu'un tableur exécuterait.
            w.writerow({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
                        for k, v in ligne.items()})
    return Response("\ufeff" + sortie.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=analyses.csv"})


@app.get("/api/v1/statistiques")
def statistiques(u=Depends(role_requis("responsable", "admin"))):
    return reponse(db.statistiques())


@app.get("/api/v1/utilisateurs")
def liste_utilisateurs(u=Depends(role_requis("admin"))):
    return reponse(db.utilisateurs())


@app.post("/api/v1/utilisateurs", status_code=201)
def ajouter_utilisateur(corps: schemas.NouvelUtilisateur, u=Depends(role_requis("admin"))):
    if db.utilisateur(corps.nom):
        raise ErreurAPI(409, "CONFLICT", "Ce nom existe déjà.")
    identifiant = db.creer_utilisateur(corps.nom, corps.mot_de_passe, corps.role, corps.langue_cible)
    journal.info("%s a créé le compte %s (%s)", u["nom"], corps.nom, corps.role)
    return reponse({"id": identifiant}, "Compte créé", 201)


@app.patch("/api/v1/utilisateurs/{identifiant}")
def modifier(identifiant: int, corps: schemas.ModifUtilisateur, u=Depends(role_requis("admin"))):
    champs = corps.model_dump(exclude_none=True)
    if not champs:
        raise ErreurAPI(422, "VALIDATION_ERROR", "Aucun champ à modifier.")
    if identifiant == u["id"] and (champs.get("actif") is False or champs.get("role", "admin") != "admin"):
        raise ErreurAPI(409, "CONFLICT", "Impossible de retirer vos propres droits.")
    if not db.modifier_utilisateur(identifiant, champs):
        raise ErreurAPI(404, "NOT_FOUND", "Utilisateur inconnu.")
    journal.info("%s a modifié le compte %s : %s", u["nom"], identifiant, champs)
    return reponse({"id": identifiant}, "Compte modifié")
