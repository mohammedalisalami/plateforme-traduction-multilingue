"""Accès aux données (SQLite)."""
import hashlib
import hmac
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS utilisateurs (
  id INTEGER PRIMARY KEY,
  nom TEXT UNIQUE NOT NULL,
  empreinte TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('agent','responsable','admin')),
  langue_cible TEXT NOT NULL DEFAULT 'fr',
  actif INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS analyses (
  id INTEGER PRIMARY KEY,
  utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id),
  date TEXT NOT NULL,
  texte TEXT NOT NULL,
  langue TEXT, score_langue REAL,
  langue_cible TEXT, traduction TEXT,
  sentiment TEXT, score_sentiment REAL,
  priorite TEXT NOT NULL,
  motifs TEXT, avertissements TEXT
);
"""


@contextmanager
def connexion():
    con = sqlite3.connect(config.base_de_donnees())
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def initialiser():
    with connexion() as con:
        con.executescript(SCHEMA)


def hacher(mot_de_passe, sel=None):
    sel = sel or os.urandom(16)
    cle = hashlib.scrypt(mot_de_passe.encode(), salt=sel, n=2**14, r=8, p=1)
    return sel.hex() + ":" + cle.hex()


def verifier(mot_de_passe, empreinte):
    sel = bytes.fromhex(empreinte.split(":")[0])
    return hmac.compare_digest(hacher(mot_de_passe, sel), empreinte)


def creer_utilisateur(nom, mot_de_passe, role, langue_cible="fr"):
    with connexion() as con:
        return con.execute(
            "INSERT INTO utilisateurs (nom, empreinte, role, langue_cible) VALUES (?,?,?,?)",
            (nom, hacher(mot_de_passe), role, langue_cible),
        ).lastrowid


def utilisateur(nom):
    with connexion() as con:
        return con.execute("SELECT * FROM utilisateurs WHERE nom = ?", (nom,)).fetchone()


def utilisateurs():
    with connexion() as con:
        lignes = con.execute("SELECT id, nom, role, langue_cible, actif FROM utilisateurs ORDER BY id")
        return [dict(x) for x in lignes]


def modifier_utilisateur(identifiant, champs):
    if not champs:
        return 0
    autorises = {"role", "langue_cible", "actif"}
    cles = [c for c in champs if c in autorises]
    with connexion() as con:
        requete = "UPDATE utilisateurs SET " + ", ".join(f"{c} = ?" for c in cles) + " WHERE id = ?"
        return con.execute(requete, [champs[c] for c in cles] + [identifiant]).rowcount


def enregistrer(utilisateur_id, r):
    colonnes = ["texte", "langue", "score_langue", "langue_cible", "traduction",
                "sentiment", "score_sentiment", "priorite", "motifs", "avertissements"]
    valeurs = [r.get(c) for c in colonnes]
    valeurs[-2:] = [" | ".join(r.get("motifs") or []), " | ".join(r.get("avertissements") or [])]
    date = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connexion() as con:
        return con.execute(
            f"INSERT INTO analyses (utilisateur_id, date, {', '.join(colonnes)}) "
            f"VALUES ({', '.join('?' * (len(colonnes) + 2))})",
            [utilisateur_id, date] + valeurs,
        ).lastrowid


def historique(utilisateur_id=None, langue=None, sentiment=None, priorite=None, limite=50, decalage=0):
    """utilisateur_id=None : toutes les analyses (responsable, admin)."""
    conditions, args = [], []
    for colonne, valeur in (("utilisateur_id", utilisateur_id), ("langue", langue),
                            ("sentiment", sentiment), ("priorite", priorite)):
        if valeur is not None:
            conditions.append(f"{colonne} = ?")
            args.append(valeur)
    ou = " WHERE " + " AND ".join(conditions) if conditions else ""
    with connexion() as con:
        total = con.execute("SELECT COUNT(*) FROM analyses" + ou, args).fetchone()[0]
        lignes = con.execute("SELECT * FROM analyses" + ou + " ORDER BY id DESC LIMIT ? OFFSET ?",
                             args + [limite, decalage]).fetchall()
    return total, [dict(x) for x in lignes]


def statistiques():
    with connexion() as con:
        def groupe(colonne):
            lignes = con.execute(f"SELECT {colonne} c, COUNT(*) n FROM analyses GROUP BY {colonne}")
            return {x["c"] or "inconnue": x["n"] for x in lignes}

        return {
            "total": con.execute("SELECT COUNT(*) FROM analyses").fetchone()[0],
            "par_langue": groupe("langue"),
            "par_sentiment": groupe("sentiment"),
            "par_priorite": groupe("priorite"),
            "par_jour": groupe("substr(date, 1, 10)"),
        }
