"""Tests : pytest -q. Les modèles lourds sont remplacés par des doublures."""
import secrets

import pytest
from fastapi.testclient import TestClient

import api
import db
import ia
import securite

MDP = secrets.token_urlsafe(12)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(ia, "sentiment",
                        lambda t: ("negatif", 0.9) if "inadmissible" in t else ("neutre", 0.8))
    monkeypatch.setattr(ia, "_traduire_direct", lambda t, s, c: f"[{s}>{c}] {t}")
    securite.limiteur.appels.clear()
    with TestClient(api.app) as c:
        for nom, role in (("agent1", "agent"), ("agent2", "agent"), ("chef", "responsable"), ("root", "admin")):
            db.creer_utilisateur(nom, MDP, role)
        yield c


def entete(client, nom):
    r = client.post("/api/v1/auth/login", json={"nom": nom, "mot_de_passe": MDP})
    return {"Authorization": "Bearer " + r.json()["data"]["jeton"]}


PLAINTE = "Ma commande n'est pas arrivée, c'est inadmissible, répondez en urgence."


def test_sante(client):
    assert client.get("/api/v1/health").status_code == 200


def test_connexion_refusee(client):
    r = client.post("/api/v1/auth/login", json={"nom": "agent1", "mot_de_passe": "faux"})
    assert r.status_code == 401 and r.json()["success"] is False


@pytest.mark.parametrize("entetes", [{}, {"Authorization": "Bearer nimportequoi"}])
def test_sans_jeton_valide(client, entetes):
    assert client.post("/api/v1/sentiment", json={"texte": "bonjour"}, headers=entetes).status_code == 401


def test_roles(client):
    assert client.get("/api/v1/statistiques", headers=entete(client, "agent1")).status_code == 403
    assert client.get("/api/v1/statistiques", headers=entete(client, "chef")).status_code == 200
    assert client.get("/api/v1/utilisateurs", headers=entete(client, "chef")).status_code == 403


@pytest.mark.parametrize("texte", ["", "   ", "a" * 2001])
def test_texte_invalide(client, texte):
    r = client.post("/api/v1/analyse-complete", json={"texte": texte}, headers=entete(client, "agent1"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_json_mal_forme(client):
    h = entete(client, "agent1") | {"Content-Type": "application/json"}
    assert client.post("/api/v1/sentiment", content="{oups", headers=h).status_code == 400


def test_langue_cible_invalide(client):
    r = client.post("/api/v1/traduction", json={"texte": "bonjour", "langue_cible": "xx"},
                    headers=entete(client, "agent1"))
    assert r.status_code == 422


def test_langue_non_prise_en_charge(client):
    r = client.post("/api/v1/traduction", headers=entete(client, "agent1"),
                    json={"texte": "Ich möchte meine Bestellung stornieren, bitte antworten Sie.", "langue_cible": "fr"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNSUPPORTED_LANGUAGE"


def test_analyse_complete(client):
    r = client.post("/api/v1/analyse-complete", json={"texte": PLAINTE, "langue_cible": "en"},
                    headers=entete(client, "agent1"))
    d = r.json()["data"]
    assert r.status_code == 201 and d["langue"] == "fr" and d["priorite"] == "élevée"
    assert d["traduction"].startswith("[fr>en]") and d["texte"] == PLAINTE


def test_pivot_anglais(monkeypatch):
    monkeypatch.setattr(ia, "_traduire_direct", lambda t, s, c: f"{t}>{c}")
    texte, notes = ia.traduire("x", "fr", "ar")
    assert texte == "x>en>ar" and notes


def test_arabe_court():
    assert ia.detecter("شكرا جزيلا")[0] == "ar"


def test_texte_sans_lettres():
    assert ia.detecter("123 !!!")[0] is None


@pytest.mark.parametrize("texte,emotion,attendu", [
    ("This is urgent", "negatif", "élevée"), ("This is urgent", "neutre", "moyenne"),
    ("Bad", "negatif", "moyenne"), ("Hello", "neutre", "faible")])
def test_priorite(texte, emotion, attendu):
    assert ia.prioriser(texte, "en", emotion, 0.9)[0] == attendu


def test_modele_indisponible(client, monkeypatch):
    def panne(*_):
        raise ia.ModeleIndisponible("x")

    monkeypatch.setattr(ia, "sentiment", panne)
    h = entete(client, "agent1")
    assert client.post("/api/v1/sentiment", json={"texte": "bonjour"}, headers=h).status_code == 503
    r = client.post("/api/v1/analyse-complete", json={"texte": PLAINTE}, headers=h)
    assert r.status_code == 201 and "Analyse de sentiment indisponible." in r.json()["data"]["avertissements"]


def test_lot_avec_ligne_erronee(client):
    r = client.post("/api/v1/analyse-lot", json={"textes": ["Hello there my friend", "  "]},
                    headers=entete(client, "agent1"))
    d = r.json()["data"]
    assert d["traitees"] == 1 and d["erreurs"][0]["ligne"] == 2


def test_fichier_csv(client):
    h = entete(client, "agent1")
    url = "/api/v1/analyse-lot/fichier"
    ok = client.post(url, headers=h, files={"fichier": ("a.csv", "texte\nBonjour à tous\n".encode())})
    assert ok.status_code == 201 and ok.json()["data"]["traitees"] == 1
    for fichier in (("a.txt", b"texte\nx\n"), ("a.csv", b"autre\nx\n"), ("a.csv", b"texte\n" + b"a" * 200_001)):
        assert client.post(url, headers=h, files={"fichier": fichier}).status_code == 422


def test_isolation_et_export(client):
    h1, h2, chef = (entete(client, n) for n in ("agent1", "agent2", "chef"))
    client.post("/api/v1/analyse-complete", json={"texte": "=1+1 bonjour"}, headers=h1)
    assert client.get("/api/v1/analyses", headers=h2).json()["data"]["total"] == 0
    assert client.get("/api/v1/analyses", headers=chef).json()["data"]["total"] == 1
    assert "'=1+1" in client.get("/api/v1/analyses/export", headers=h1).text


def test_comptes(client):
    h = entete(client, "root")
    nouveau = {"nom": "nouveau", "mot_de_passe": secrets.token_urlsafe(12), "role": "agent"}
    assert client.post("/api/v1/utilisateurs", json=nouveau, headers=h).status_code == 201
    assert client.post("/api/v1/utilisateurs", json=nouveau, headers=h).status_code == 409
    assert client.patch("/api/v1/utilisateurs/999", json={"actif": False}, headers=h).status_code == 404


def test_compte_desactive(client):
    h = entete(client, "agent1")
    client.patch("/api/v1/utilisateurs/1", json={"actif": False}, headers=entete(client, "root"))
    assert client.get("/api/v1/analyses", headers=h).status_code == 401


def test_quota_connexion(client):
    codes = [client.post("/api/v1/auth/login", json={"nom": "x", "mot_de_passe": "y"}).status_code
             for _ in range(11)]
    assert codes[-1] == 429


def test_masquage():
    assert securite.masquer("a@b.com 06 12 34 56 78") == "[email] [numéro]"


def test_temps_de_reponse(client):
    h = entete(client, "agent1")
    temps = sorted(client.post("/api/v1/langue/detecter", json={"texte": "Bonjour à tous"},
                               headers=h).elapsed.total_seconds() for _ in range(30))
    assert temps[int(0.95 * len(temps)) - 1] < 1.0
