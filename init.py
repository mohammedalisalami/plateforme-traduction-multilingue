"""Première installation : crée .env (secret aléatoire) et trois comptes de démonstration."""
import secrets

import config
import db


def main():
    env = config.BASE / ".env"
    if not env.exists():
        env.write_text(f"JWT_SECRET={secrets.token_hex(32)}\n", encoding="utf-8")
        print("Fichier .env créé.")
    db.initialiser()
    comptes = []
    for nom, role in (("agent", "agent"), ("responsable", "responsable"), ("admin", "admin")):
        if db.utilisateur(nom) is None:
            mot_de_passe = secrets.token_urlsafe(9)
            db.creer_utilisateur(nom, mot_de_passe, role)
            comptes.append(f"  {nom:12} {mot_de_passe}")
    if comptes:
        print("Comptes créés (notez les mots de passe, ils ne seront plus affichés) :")
        print("\n".join(comptes))
    else:
        print("Les comptes existent déjà. Pour repartir de zéro, supprimez plateforme.db.")


if __name__ == "__main__":
    main()
