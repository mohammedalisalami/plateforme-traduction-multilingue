"""Interface Streamlit : streamlit run app.py (l'API doit tourner)."""
import os

import pandas as pd
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://127.0.0.1:8000") + "/api/v1"
LANGUES = {"fr": "Français", "en": "Anglais", "ar": "Arabe", "es": "Espagnol"}

# Messages d'exemple pour la démonstration (4 langues, priorités élevée, moyenne et faible).
EXEMPLES = [
    "Ma carte a été débitée deux fois, je veux un remboursement immédiatement. C'est inadmissible !",
    "Je souhaite annuler ma commande, merci de me confirmer.",
    "Merci beaucoup, le conseiller a été très aimable et efficace.",
    "My account is blocked and I was charged twice. This is unacceptable, fix it immediately!",
    "I would like to cancel my subscription, please.",
    "Thank you so much, the support team was fantastic.",
    "تم خصم المبلغ مرتين وأطلب استرداد أموالي فورا. هذا غير مقبول!",
    "أريد إلغاء طلبي من فضلكم.",
    "شكرا جزيلا، الخدمة ممتازة وسريعة.",
    "¡Mi pedido llegó roto y nadie responde! Exijo un reembolso inmediatamente.",
    "Quiero cancelar mi suscripción, por favor.",
    "¿Cuáles son los horarios de apertura de la tienda?",
]


def choisir_exemple():
    """Copie la bulle cliquée dans la zone de texte, puis la désélectionne."""
    if st.session_state.bulle:
        st.session_state.saisie = st.session_state.bulle
    st.session_state.bulle = None

st.set_page_config(page_title="Traduction et analyse multilingue", layout="wide")


def appel(methode, chemin, brut=False, **kwargs):
    jeton = st.session_state.get("jeton")
    try:
        r = requests.request(methode, API + chemin, timeout=300,
                             headers={"Authorization": f"Bearer {jeton}"} if jeton else {}, **kwargs)
    except requests.RequestException:
        st.error("API injoignable. Lancez : uvicorn api:app")
        st.stop()
    if brut and r.ok:
        return r.content
    corps = r.json()
    if corps.get("success"):
        return corps["data"]
    if r.status_code == 401 and jeton:
        st.session_state.clear()
    st.error(f"{r.status_code} · {corps['error']['message']}")
    st.stop()


def montrer(r):
    c1, c2, c3 = st.columns(3)
    c1.metric("Langue détectée", LANGUES.get(r["langue"], r["langue"] or "?"),
              f"score {r['score_langue']:.0%}", delta_color="off")
    c2.metric("Sentiment", r["sentiment"] or "indisponible",
              f"score {r['score_sentiment']:.0%}" if r["score_sentiment"] is not None else None,
              delta_color="off")
    c3.metric("Priorité", r["priorite"])
    g, d = st.columns(2)
    g.text_area("Texte original", r["texte"], disabled=True, key=f"o{r['id']}")
    d.text_area(f"Traduction ({LANGUES.get(r['langue_cible'], '-')})", r["traduction"] or "Non disponible",
                disabled=True, key=f"t{r['id']}")
    for motif in r["motifs"]:
        st.info(motif)
    for a in r["avertissements"]:
        st.warning(a)
    st.caption("Résultats produits par des modèles : un score n'est pas une certitude.")


if "jeton" not in st.session_state:
    st.title("Connexion")
    with st.form("connexion"):
        nom = st.text_input("Nom d'utilisateur")
        mdp = st.text_input("Mot de passe", type="password")
        if st.form_submit_button("Se connecter") and nom and mdp:
            d = appel("POST", "/auth/login", json={"nom": nom, "mot_de_passe": mdp})
            st.session_state.update(jeton=d["jeton"], role=d["role"], nom=nom, cible=d["langue_cible"])
            st.rerun()
    st.stop()

role = st.session_state.role
pages = ["Analyser un message", "Analyse en lot", "Historique"]
if role in ("responsable", "admin"):
    pages.append("Statistiques")
if role == "admin":
    pages.append("Administration")
st.sidebar.write(f"**{st.session_state.nom}** ({role})")
page = st.sidebar.radio("Navigation", pages)
if st.sidebar.button("Se déconnecter"):
    st.session_state.clear()
    st.rerun()

st.title(page)
codes = list(LANGUES)
if page == "Analyser un message":
    cible = st.selectbox("Langue cible", codes, index=codes.index(st.session_state.cible), format_func=LANGUES.get)
    st.pills("Exemples", EXEMPLES, key="bulle", on_change=choisir_exemple, label_visibility="collapsed")
    texte = st.text_area("Message reçu", max_chars=2000, height=150, key="saisie")
    if st.button("Analyser", type="primary"):
        if not texte.strip():
            st.warning("Saisissez un texte.")
        else:
            with st.spinner("Analyse en cours..."):
                st.session_state.dernier = appel("POST", "/analyse-complete",
                                                 json={"texte": texte, "langue_cible": cible})
    if "dernier" in st.session_state:
        r = st.session_state.dernier
        montrer(r)
        if r["traduction"] and r["langue"] != r["langue_cible"] and st.checkbox("Comparer le sentiment"):
            s = appel("POST", "/sentiment", json={"texte": r["traduction"][:2000]})
            st.table(pd.DataFrame([["Original", r["sentiment"], r["score_sentiment"]],
                                   ["Traduction", s["sentiment"], s["score"]]],
                                  columns=["Version", "Sentiment", "Score"]))

elif page == "Analyse en lot":
    cible = st.selectbox("Langue cible", codes, index=codes.index(st.session_state.cible), format_func=LANGUES.get)
    fichier = st.file_uploader("Fichier CSV avec une colonne « texte » (100 lignes au plus)", type="csv")
    if fichier and st.button("Lancer l'analyse", type="primary"):
        with st.spinner("Traitement du lot..."):
            d = appel("POST", "/analyse-lot/fichier", params={"langue_cible": cible},
                      files={"fichier": (fichier.name, fichier.getvalue(), "text/csv")})
        st.success(f"{d['traitees']} lignes traitées, {d['rejetees']} rejetées.")
        if d["resultats"]:
            st.dataframe(pd.DataFrame(d["resultats"])[["ligne", "texte", "langue", "traduction",
                                                       "sentiment", "priorite"]], hide_index=True)
        if d["erreurs"]:
            st.subheader("Erreurs par ligne")
            st.dataframe(pd.DataFrame(d["erreurs"]), hide_index=True)

elif page == "Historique":
    c1, c2, c3 = st.columns(3)
    filtres = {
        "langue": c1.selectbox("Langue", [None] + codes, format_func=lambda x: LANGUES.get(x, "Toutes")),
        "sentiment": c2.selectbox("Sentiment", [None, "positif", "neutre", "negatif"],
                                  format_func=lambda x: x or "Tous"),
        "priorite": c3.selectbox("Priorité", [None, "élevée", "moyenne", "faible"],
                                 format_func=lambda x: x or "Toutes"),
    }
    d = appel("GET", "/analyses", params={k: v for k, v in filtres.items() if v} | {"limite": 200})
    st.write(f"{d['total']} analyse(s)")
    if d["elements"]:
        st.dataframe(pd.DataFrame(d["elements"]).drop(columns=["utilisateur_id"]), hide_index=True)
        st.download_button("Exporter en CSV", appel("GET", "/analyses/export", brut=True), "analyses.csv")

elif page == "Statistiques":
    s = appel("GET", "/statistiques")
    st.metric("Messages analysés", s["total"])
    for colonne, (cle, titre) in zip(st.columns(3), [("par_langue", "Par langue"),
                                                      ("par_sentiment", "Par sentiment"),
                                                      ("par_priorite", "Par priorité")]):
        colonne.subheader(titre)
        if s[cle]:
            colonne.bar_chart(pd.Series(s[cle], name="messages"))
    st.subheader("Volume par jour")
    if s["par_jour"]:
        st.bar_chart(pd.Series(s["par_jour"], name="messages"))

elif page == "Administration":
    st.dataframe(pd.DataFrame(appel("GET", "/utilisateurs")), hide_index=True)
    with st.form("nouveau", clear_on_submit=True):
        st.subheader("Créer un compte")
        nom = st.text_input("Nom")
        mdp = st.text_input("Mot de passe (10 caractères minimum)", type="password")
        r = st.selectbox("Rôle", ["agent", "responsable", "admin"])
        lc = st.selectbox("Langue cible", codes, format_func=LANGUES.get)
        if st.form_submit_button("Créer"):
            appel("POST", "/utilisateurs", json={"nom": nom, "mot_de_passe": mdp, "role": r, "langue_cible": lc})
            st.success("Compte créé.")
    with st.form("modifier"):
        st.subheader("Activer ou désactiver un compte")
        identifiant = st.number_input("Identifiant", min_value=1, step=1)
        actif = st.checkbox("Compte actif", value=True)
        if st.form_submit_button("Enregistrer"):
            appel("PATCH", f"/utilisateurs/{int(identifiant)}", json={"actif": actif})
            st.success("Compte modifié.")
