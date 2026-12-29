"""Service intelligent : détection de langue, traduction, sentiment, priorité."""
import os
import re
from functools import lru_cache

from langdetect import DetectorFactory, detect_langs
from langdetect.lang_detect_exception import LangDetectException

import config

DetectorFactory.seed = 0     # résultats reproductibles

MODELE_SENTIMENT = "lxyuan/distilbert-base-multilingual-cased-sentiments-student"
# Traduction OPUS-MT ; l'anglais sert de pivot entre deux autres langues.
MODELES_TRADUCTION = {
    (s, c): f"Helsinki-NLP/opus-mt-{s}-{c}"
    for s, c in [("fr", "en"), ("en", "fr"), ("ar", "en"), ("en", "ar"), ("es", "en"), ("en", "es")]
}

MOTS_URGENTS = {
    "fr": ["urgen", "immédiatement", "au plus vite", "bloqué", "panne", "débité", "annuler", "remboursement"],
    "en": ["urgent", "immediately", "asap", "blocked", "broken", "charged", "cancel", "refund"],
    "ar": ["عاجل", "فورا", "فوراً", "محظور", "معطل", "خصم", "إلغاء", "استرداد"],
    "es": ["urgen", "inmediatamente", "lo antes posible", "bloqueado", "avería", "cobrado", "cancelar", "reembolso"],
}


class ModeleIndisponible(Exception):
    pass


def detecter(texte):
    """Retourne (code de langue ou None, score, liste des candidats)."""
    # L'alphabet suffit à reconnaître l'arabe, même sur un texte très court.
    lettres = [c for c in texte if c.isalpha()]
    if not lettres:
        return None, 0.0, []
    part_arabe = sum("\u0600" <= c <= "\u06ff" for c in lettres) / len(lettres)
    if part_arabe > 0.8 and not re.search("[پچژگۀیٹڈڑ]", texte):     # lettres du persan et de l'ourdou
        return "ar", round(part_arabe, 3), [{"langue": "ar", "score": round(part_arabe, 3)}]
    try:
        candidats = detect_langs(texte)
    except LangDetectException:
        return None, 0.0, []
    liste = [{"langue": c.lang, "score": round(c.prob, 3)} for c in candidats[:3]]
    return liste[0]["langue"], liste[0]["score"], liste


@lru_cache(maxsize=None)
def _pipeline(tache, modele):
    try:
        from transformers import pipeline

        hors_ligne = os.environ.get("MODELES_HORS_LIGNE") == "1"
        # Passé via model_kwargs : sinon transformers le transmet aussi au tokenizer à chaque appel.
        return pipeline(tache, model=modele, model_kwargs={"local_files_only": hors_ligne})
    except Exception as erreur:          # bibliothèque absente, modèle non téléchargé...
        raise ModeleIndisponible(f"Modèle indisponible : {modele}") from erreur


def _traduire_direct(texte, source, cible):
    modele = _pipeline("translation", MODELES_TRADUCTION[(source, cible)])
    return modele(texte, max_length=512, truncation=True)[0]["translation_text"]


def traduire(texte, source, cible):
    """Retourne (traduction, avertissements)."""
    if source not in config.LANGUES or cible not in config.LANGUES:
        raise ValueError("Langue non prise en charge")
    if source == cible:
        return texte, ["Le texte est déjà dans la langue cible."]
    if (source, cible) in MODELES_TRADUCTION:
        return _traduire_direct(texte, source, cible), []
    anglais = _traduire_direct(texte, source, "en")
    return _traduire_direct(anglais, "en", cible), ["Traduction en deux étapes via l'anglais : qualité réduite."]


def sentiment(texte):
    """Retourne (positif | neutre | negatif, score)."""
    modele = _pipeline("text-classification", MODELE_SENTIMENT)
    r = modele(texte, truncation=True, max_length=512)[0]
    noms = {"positive": "positif", "neutral": "neutre", "negative": "negatif"}
    return noms[r["label"].lower()], round(float(r["score"]), 3)


def prioriser(texte, langue, emotion, score):
    """Règles documentées : élevée = urgent ET négatif ; moyenne = l'un des deux."""
    bas = texte.lower()
    listes = [MOTS_URGENTS[langue]] if langue in MOTS_URGENTS else MOTS_URGENTS.values()
    trouves = sorted({mot for liste in listes for mot in liste
                      if re.search(r"(?<!\w)" + re.escape(mot), bas)})
    negatif = emotion == "negatif" and (score or 0) >= config.SEUIL_SENTIMENT
    motifs = []
    if trouves:
        motifs.append("Mots d'urgence : " + ", ".join(trouves))
    if negatif:
        motifs.append(f"Sentiment négatif ({score:.2f})")
    priorite = "élevée" if trouves and negatif else "moyenne" if trouves or negatif else "faible"
    return priorite, motifs


def analyser(texte, langue_cible=None):
    """Chaîne complète. Une brique indisponible n'arrête pas les autres."""
    avertissements = []
    langue, score_langue, _ = detecter(texte)
    if langue is None:
        avertissements.append("Langue non identifiable.")
    elif langue not in config.LANGUES:
        avertissements.append(f"Langue « {langue} » non prise en charge.")
    elif score_langue < config.SEUIL_LANGUE:
        avertissements.append("Détection de langue incertaine.")

    emotion = score = None
    try:
        emotion, score = sentiment(texte)
        if score < config.SEUIL_SENTIMENT:
            avertissements.append("Sentiment incertain : validation humaine requise.")
    except ModeleIndisponible:
        avertissements.append("Analyse de sentiment indisponible.")

    traduction = None
    if langue_cible and langue in config.LANGUES:
        try:
            traduction, notes = traduire(texte, langue, langue_cible)
            avertissements += notes
        except ModeleIndisponible:
            avertissements.append("Traduction indisponible.")

    priorite, motifs = prioriser(texte, langue, emotion, score)
    return {"texte": texte, "langue": langue, "score_langue": score_langue,
            "langue_cible": langue_cible, "traduction": traduction,
            "sentiment": emotion, "score_sentiment": score,
            "priorite": priorite, "motifs": motifs, "avertissements": avertissements}
