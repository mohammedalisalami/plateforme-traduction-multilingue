# Plateforme de traduction et d'analyse multilingue

![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Hugging Face](https://img.shields.io/badge/Mod%C3%A8les-Hugging%20Face-FFD21E?logo=huggingface&logoColor=black)
![Licence](https://img.shields.io/badge/licence-MIT-green)

Une plateforme qui aide un service client à traiter des messages en **français, anglais, arabe et espagnol** :
elle détecte la langue, traduit, mesure le sentiment et calcule une **priorité explicable** pour chaque message.
Les modèles tournent en local : aucun message n'est envoyé à un service externe.

| Résultat | Valeur |
|---|---|
| Détection de langue | 60 / 60 messages du corpus de test |
| Sentiment | 34 / 60 (57 %), 20 ms par message |
| Traduction | 4,0 / 5 en moyenne sur 12 traductions notées |
| Tests automatisés | 28 / 28 |

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Architecture](#architecture)
- [Démarrage rapide](#démarrage-rapide)
- [Utilisation de l'API](#utilisation-de-lapi)
- [Sécurité](#sécurité)
- [Tests et évaluation](#tests-et-évaluation)
- [Structure du projet](#structure-du-projet)
- [Limites et pistes](#limites-et-pistes)

## Fonctionnalités

- **Détection de langue** : langdetect, avec une règle dédiée à l'alphabet arabe pour les messages très courts.
- **Traduction** : modèles Helsinki-NLP OPUS-MT ; passage par l'anglais entre deux langues non anglaises, signalé à l'utilisateur.
- **Analyse de sentiment** : DistilBERT multilingue, positif / neutre / négatif ; sous un score de 0,55, une validation humaine est demandée.
- **Priorité** : mots d'urgence propres à chaque langue croisés avec le sentiment, avec les motifs affichés.

  | | Sentiment négatif sûr | Sinon |
  |---|---|---|
  | **Mot d'urgence** | Élevée | Moyenne |
  | **Aucun** | Moyenne | Faible |

- **Analyse en lot** : jusqu'à 100 messages, en JSON ou par fichier CSV ; une ligne invalide n'arrête pas les autres.
- **Historique, export CSV, statistiques et gestion des comptes**, selon le rôle : agent, responsable, administrateur.
- **Dégradation contrôlée** : si un modèle est indisponible, son étape est sautée avec un avertissement et le reste fonctionne.

## Architecture

```mermaid
flowchart TD
    UI["Interface Streamlit<br/>app.py"] -->|HTTP + jeton JWT| API["API FastAPI<br/>api.py · /api/v1"]
    API --> SEC["securite.py<br/>JWT, rôles, quotas"]
    API --> IA["ia.py<br/>langue, traduction, sentiment, priorité"]
    API --> DB["db.py<br/>comptes, analyses"]
    SEC --> ENV[(".env<br/>secret JWT")]
    IA --> HF[("Modèles Hugging Face<br/>6 × OPUS-MT, DistilBERT")]
    DB --> SQL[("SQLite")]
```

L'interface ne contient aucune logique métier : tout passe par l'API, qui peut donc être utilisée seule par un autre outil, avec les mêmes contrôles.

## Démarrage rapide

Prérequis : Python 3.10 à 3.13 et environ 2,4 Go d'espace disque pour les modèles.

```bash
git clone <url-du-depot>
cd <dossier-du-depot>
python -m venv .venv
# Windows : .venv\Scripts\activate    ·    Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt
python telecharger_modeles.py   # une seule fois : télécharge et teste les modèles
python init.py                  # crée .env et trois comptes de démonstration (notez les mots de passe)
```

Lancement, dans deux terminaux :

```bash
python -m uvicorn api:app             # API sur http://127.0.0.1:8000 (documentation : /docs)
python -m streamlit run app.py        # interface sur http://localhost:8501
```

La première analyse charge les modèles (20 à 60 s sur processeur) ; les suivantes prennent environ 0,2 s.
Une fois les modèles téléchargés, ajoutez `MODELES_HORS_LIGNE=1` au fichier `.env` pour fonctionner sans Internet.

## Utilisation de l'API

Toutes les routes sont sous `/api/v1` et documentées sur http://127.0.0.1:8000/docs.

| Route | Accès |
|---|---|
| `POST /auth/login` | Public, 10 essais par minute et par IP |
| `POST /langue/detecter`, `/traduction`, `/sentiment` | Connecté |
| `POST /analyse-complete`, `/analyse-lot`, `/analyse-lot/fichier` | Connecté |
| `GET /analyses`, `/analyses/export` | Connecté (un agent ne voit que ses analyses) |
| `GET /statistiques` | Responsable, administrateur |
| `GET`, `POST /utilisateurs` · `PATCH /utilisateurs/{id}` | Administrateur |

Exemple :

```bash
curl -X POST http://127.0.0.1:8000/api/v1/auth/login \
     -H "Content-Type: application/json" \
     -d '{"nom": "agent", "mot_de_passe": "<mot de passe>"}'

curl -X POST http://127.0.0.1:8000/api/v1/analyse-complete \
     -H "Authorization: Bearer <jeton>" -H "Content-Type: application/json" \
     -d '{"texte": "Ma carte est bloquée, débloquez-la immédiatement !", "langue_cible": "en"}'
```

Toutes les réponses ont la même forme : `{"success": true, "data": ..., "message": "OK"}`, ou en cas d'erreur
`{"success": false, "error": {"code": "...", "message": "...", "details": [...]}}`.

## Sécurité

- Jetons **JWT** (HS256, 60 minutes) ; le secret vit dans `.env`, jamais versionné, et l'API refuse de démarrer sans lui.
- Mots de passe hachés avec **scrypt** et un sel aléatoire.
- **Rôles** vérifiés sur chaque route ; un administrateur ne peut pas se retirer ses propres droits.
- **Limitation de débit** : 10 connexions par minute et par IP, 60 requêtes par minute et par utilisateur.
- **Validation** des entrées (Pydantic) : 2 000 caractères par texte, 100 messages par lot, CSV de 200 Ko au plus.
- **Journal** sans contenu de message ni jeton ; requêtes SQL paramétrées.

## Tests et évaluation

```bash
python -m pytest -q      # 28 tests ; les modèles sont remplacés par des doublures (aucun téléchargement)
python evaluation.py     # mesure les vrais modèles sur corpus_test.csv
```

Le corpus de test compte 60 messages fictifs, 15 par langue, répartis entre positif, neutre et négatif.
L'évaluation montre que le modèle de sentiment ne prédit jamais « neutre » (13 messages neutres classés positifs, 7 négatifs) :
c'est la raison du seuil de confiance et de l'avertissement « validation humaine requise ».

## Structure du projet

```
├── api.py                    # routes REST, gestion des erreurs, journal
├── ia.py                     # détection, traduction, sentiment, priorité
├── securite.py               # JWT, rôles, limitation de débit, masquage
├── db.py                     # SQLite, hachage des mots de passe
├── schemas.py, config.py     # validation des entrées, paramètres
├── app.py                    # interface Streamlit
├── init.py                   # création du .env et des comptes
├── telecharger_modeles.py    # téléchargement et test des modèles
├── test_api.py               # tests automatisés
├── evaluation.py             # mesures sur le corpus
└── corpus_test.csv, exemple_lot.csv   # données fictives
```

## Limites et pistes

| Limite | Piste |
|---|---|
| Classe « neutre » jamais prédite, arabe à 33 % pour le sentiment | Affiner un modèle sur des messages clients annotés |
| Traduction via l'anglais entre deux langues non anglaises | Modèle multilingue direct (NLLB, M2M100) |
| Corpus de test de 60 messages | Plusieurs centaines de messages réels anonymisés |
| Quota gardé en mémoire (un seul processus) | Compteurs partagés dans Redis |
| HTTP local et SQLite | HTTPS derrière un proxy inverse, PostgreSQL |

## Contexte

Projet académique (mini-projet 16, 5IIR IADATA1), réalisé en binôme avec Mohamed Taha Khemlichi.

## Licence

Distribué sous licence MIT : voir [LICENSE](LICENSE).
