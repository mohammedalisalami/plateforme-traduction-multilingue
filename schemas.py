"""Validation des entrées."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

import config

Langue = Literal["fr", "en", "ar", "es"]


class Connexion(BaseModel):
    nom: str = Field(min_length=1, max_length=50)
    mot_de_passe: str = Field(min_length=1, max_length=128)


class Texte(BaseModel):
    texte: str = Field(max_length=config.TAILLE_MAX_TEXTE)

    @field_validator("texte")
    @classmethod
    def non_vide(cls, v):
        if not v.strip():
            raise ValueError("Le texte est vide")
        return v.strip()


class Traduction(Texte):
    langue_cible: Langue
    langue_source: Optional[Langue] = None


class AnalyseComplete(Texte):
    langue_cible: Optional[Langue] = None      # par défaut : celle du profil


class Lot(BaseModel):
    textes: list[str] = Field(min_length=1, max_length=config.TAILLE_MAX_LOT)
    langue_cible: Optional[Langue] = None


class NouvelUtilisateur(BaseModel):
    nom: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,30}$")
    mot_de_passe: str = Field(min_length=10, max_length=128)
    role: Literal["agent", "responsable", "admin"]
    langue_cible: Langue = "fr"


class ModifUtilisateur(BaseModel):
    role: Optional[Literal["agent", "responsable", "admin"]] = None
    langue_cible: Optional[Langue] = None
    actif: Optional[bool] = None
