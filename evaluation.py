"""Mesures sur le corpus annoté (60 messages, 4 langues) : python evaluation.py"""
import csv
import time

import config
import ia


def main():
    lignes = list(csv.DictReader(open(config.BASE / "corpus_test.csv", encoding="utf-8")))
    print("Détection de langue")
    total = 0
    for langue in config.LANGUES:
        groupe = [x for x in lignes if x["langue"] == langue]
        justes = 0
        for x in groupe:
            trouve = ia.detecter(x["texte"])[0]
            justes += trouve == langue
            if trouve != langue:
                print(f"   erreur ({langue} -> {trouve}) : {x['texte']}")
        total += justes
        print(f"  {langue} : {justes}/{len(groupe)}")
    print(f"  total : {total}/{len(lignes)}")

    try:
        ia.sentiment("test")
    except ia.ModeleIndisponible:
        print("\nSentiment et traduction : modèles absents (python telecharger_modeles.py).")
        return
    print("\nSentiment")
    confusion, debut = {}, time.perf_counter()
    for x in lignes:
        trouve = ia.sentiment(x["texte"])[0]
        confusion[(x["langue"], x["sentiment"], trouve)] = confusion.get((x["langue"], x["sentiment"], trouve), 0) + 1
    duree = (time.perf_counter() - debut) / len(lignes)
    for langue in config.LANGUES:
        justes = sum(n for (l, vrai, p), n in confusion.items() if l == langue and vrai == p)
        print(f"  {langue} : {justes}/15")
    print(f"  total : {sum(n for (_, v, p), n in confusion.items() if v == p)}/{len(lignes)}"
          f", {1000 * duree:.0f} ms par message")
    classes = ["positif", "neutre", "negatif"]
    print("  confusion (ligne = vrai) :", classes)
    for vrai in classes:
        print(f"    {vrai:8}", [sum(n for (_, v, p), n in confusion.items() if v == vrai and p == q) for q in classes])

    print("\nTraduction (à juger à la main : notez chaque ligne de 1 à 5)")
    with open(config.BASE / "traductions_a_noter.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["source", "cible", "texte", "traduction", "note_1_a_5"])
        for langue in config.LANGUES:
            cible = "en" if langue == "fr" else "fr"
            for x in [y for y in lignes if y["langue"] == langue][::5]:
                w.writerow([langue, cible, x["texte"], ia.traduire(x["texte"], langue, cible)[0], ""])
    print("  écrit dans traductions_a_noter.csv")


if __name__ == "__main__":
    main()
