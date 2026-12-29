"""Télécharge les modèles une fois pour toutes, puis fait un essai réel."""
import ia


def main():
    for modele in ia.MODELES_TRADUCTION.values():
        print("Traduction :", modele)
        ia._pipeline("translation", modele)
    print("Sentiment :", ia.MODELE_SENTIMENT)
    ia._pipeline("text-classification", ia.MODELE_SENTIMENT)
    essai = ia.analyser("Ma commande est en retard, c'est inadmissible. Répondez en urgence.", "en")
    for cle, valeur in essai.items():
        print(f"  {cle}: {valeur}")
    if essai["traduction"] and essai["sentiment"]:
        print("Tout fonctionne.")
    else:
        raise SystemExit("Un modèle ne répond pas : voir les avertissements ci-dessus.")


if __name__ == "__main__":
    main()
