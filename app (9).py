import streamlit as st
import requests
from streamlit google import genai
from google.genai import types
from google.genai.errors import APIError
import time
import math
import re
import os
import asyncio
import sympy as sp
import chromadb
from pypdf import PdfReader
from docx import Document
from sources import ScientificOrchestrator
from io import BytesIO
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

# Configuration de la page
st.set_page_config(
    page_title="ChemIA+",
    page_icon="🧪",
    layout="wide",
    initial_sidebar_state="expanded"
)

# CSS Personnalisé Néon / Glassmorphism de ChemIA+ Premium
st.markdown("""
<style>
    :root {
        --bg-dark: #0a0e1a;
        --primary-blue: #1e3a8a;
        --neon-cyan: #06b6d4;
        --neon-purple: #8b5cf6;
        --glass-bg: rgba(15, 23, 42, 0.6);
        --glass-border: rgba(6, 182, 212, 0.15);
    }
    .stApp {
        background: radial-gradient(circle at 50% 50%, #0d1527 0%, #050811 100%);
        color: #f1f5f9;
    }
    section[data-testid="stSidebar"] {
        background-color: #060913 !important;
        border-right: 1px solid rgba(6, 182, 212, 0.15) !important;
    }
    .glass-card {
        background: rgba(15, 23, 42, 0.7);
        border: 1px solid rgba(6, 182, 212, 0.15);
        border-radius: 16px;
        padding: 24px;
        box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37);
        backdrop-filter: blur(8px);
        -webkit-backdrop-filter: blur(8px);
        margin-bottom: 20px;
        transition: all 0.3s ease;
    }
    .glass-card:hover {
        border-color: rgba(139, 92, 246, 0.4);
        box-shadow: 0 0 15px rgba(6, 182, 212, 0.2);
    }
    .neon-text {
        color: #ffffff;
        text-shadow: 0 0 8px rgba(6, 182, 212, 0.6), 0 0 20px rgba(139, 92, 246, 0.4);
        font-weight: 800;
    }
    div.stButton > button {
        background: linear-gradient(135deg, #06b6d4 0%, #8b5cf6 100%) !important;
        color: white !important;
        border: none !important;
        border-radius: 8px !important;
        padding: 10px 24px !important;
        font-weight: bold !important;
        box-shadow: 0 4px 14px rgba(6, 182, 212, 0.4) !important;
        transition: all 0.3s ease !important;
    }
    div.stButton > button:hover {
        transform: translateY(-2px) !important;
        box-shadow: 0 6px 20px rgba(139, 92, 246, 0.6) !important;
    }
    .status-badge {
        background: rgba(16, 185, 129, 0.1);
        border: 1px solid #10b981;
        color: #10b981;
        padding: 4px 12px;
        border-radius: 20px;
        font-size: 12px;
        display: inline-block;
        margin-bottom: 15px;
    }
</style>
""", unsafe_allow_html=True)

# Configuration de la base de données vectorielle ChromaDB
KB_ROOT = "/content/chem_kb"
CHROMA_PATH = "/content/chroma_db"
chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
collection = chroma_client.get_or_create_collection(name="chemia_kb")

# Clé API Globale Définitive (gemini-3.1-flash-lite)
api_key = "AQ.Ab8RN6K4-Vz3-_Bs1XGU8Xni0EQbJfz_R2EzjxlKt6813HDn2w"

# Liste des options de navigation
menu_options = [
    "🏠 Accueil & Présentation",
    "💬 Assistant IA & Discussion",
    "📝 Atelier d'Exercices Guidés",
    "📚 Base de Connaissances RAG",
    "⚖️ Équilibreur de Réactions",
    "🧮 Calculateur Déterministe",
    "🔬 Module de Recherche PubChem"
]

if "nav_selection" not in st.session_state:
    st.session_state.nav_selection = menu_options[0]

# --- MENU DE LA BARRE LATÉRALE GAUCHE ---
with st.sidebar:
    st.markdown("<h1 class='neon-text' style='text-align: center; margin-bottom: 0px;'>🧪 ChemIA+</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center; color: #06b6d4; font-size: 13px; margin-bottom: 25px;'>Votre Assistant Chimie de Marque</p>", unsafe_allow_html=True)
    st.markdown("<div class='status-badge'>🟢 IA en ligne | Prête à vous aider</div>", unsafe_allow_html=True)

    default_idx = menu_options.index(st.session_state.nav_selection) if st.session_state.nav_selection in menu_options else 0
    menu_selection = st.radio(
        "Navigation principale :",
        menu_options,
        index=default_idx,
        key="sidebar_nav_key"
    )
    st.session_state.nav_selection = menu_selection

    st.markdown("--- ")
    st.markdown("### ChemIA+ Premium")
    st.markdown("Accédez à des explications poussées et aux molécules 3D complexes.")
    if st.button("🌟 Débloquer la version Pro"):
        st.balloons()

# --- UTILS CHIMIQUES EXISTANTS ---
def extraire_texte(file):
    ext = file.name.split(".")[-1].lower()
    texte = ""
    try:
        if ext == "pdf":
            reader = PdfReader(file)
            for page in reader.pages:
                t = page.extract_text()
                if t: texte += t + "\n"
        elif ext == "docx":
            doc = Document(file)
            for p in doc.paragraphs:
                texte += p.text + "\n"
        elif ext == "txt":
            texte = file.read().decode("utf-8", errors="ignore")
    except Exception as e:
        st.error(f"Erreur lors de la lecture du fichier : {e}")
    return texte

def decouper_segments(texte, taille=800, overlap=150):
    words = texte.split()
    chunks = []
    for i in range(0, len(words), taille - overlap):
        chunk = " ".join(words[i:i + taille])
        if chunk.strip():
            chunks.append(chunk)
    return chunks

def parser_espece(formule):
    etat_match = re.search(r'\((s|l|g|aq)\)', formule)
    etat = etat_match.group(0) if etat_match else ""
    formule_sans_etat = re.sub(r'\((s|l|g|aq)\)', '', formule).strip()
    charge = 0
    charge_match = re.search(r'\^(\d*)([+-])', formule_sans_etat)
    if charge_match:
        val = charge_match.group(1)
        val = int(val) if val else 1
        signe = 1 if charge_match.group(2) == '+' else -1
        charge = val * signe
        formule_sans_etat = re.sub(r'\^\d*[+-]', '', formule_sans_etat)
    atomes = {}
    for el, count in re.findall(r'([A-Z][a-z]*)(\d*)', formule_sans_etat):
        atomes[el] = atomes.get(el, 0) + (int(count) if count else 1)
    return {"atomes": atomes, "charge": charge, "etat": etat, "original": formule}

def equilibrer_reaction(equation):
    try:
        equation = equation.replace(" ", "")
        if "->" in equation: gauche, droite = equation.split("->")
        elif "=" in equation: gauche, droite = equation.split("=")
        else: return "L'équation doit contenir '->' ou '='."
        reactifs = [parser_espece(r) for r in gauche.split("+")]
        produits = [parser_espece(p) for p in droite.split("+")]
        toutes = reactifs + produits
        elements = set()
        for esp in toutes: elements.update(esp["atomes"].keys())
        coeffs = sp.symbols(f'a0:{len(toutes)}')
        eqs = []
        for el in elements:
            expr = 0
            for i, esp in enumerate(reactifs): expr += coeffs[i] * esp["atomes"].get(el, 0)
            for i, esp in enumerate(produits): expr -= coeffs[len(reactifs) + i] * esp["atomes"].get(el, 0)
            eqs.append(expr)
        expr_charge = 0
        for i, esp in enumerate(reactifs): expr_charge += coeffs[i] * esp["charge"]
        for i, esp in enumerate(produits): expr_charge -= coeffs[len(reactifs) + i] * esp["charge"]
        eqs.append(expr_charge)
        sol = sp.solve(eqs, coeffs)
        if not sol: return "Impossible d'équilibrer."
        valeurs = {}
        for c in coeffs: valeurs[c] = sol[c] if c in sol else 1
        valeurs_resolues = []
        for c in coeffs:
            val = valeurs[c]
            if isinstance(val, sp.Expr):
                for free_sym in val.free_symbols: val = val.subs(free_sym, 1)
            valeurs_resolues.append(val)
        denoms = [sp.Rational(v).q for v in valeurs_resolues]
        lcm_val = sp.lcm(denoms)
        coeffs_entiers = [int(v * lcm_val) for v in valeurs_resolues]
        pgcd = sp.gcd(coeffs_entiers)
        coeffs_entiers = [int(v / pgcd) for v in coeffs_entiers]
        gauche_eq = [f"{coeffs_entiers[i] if coeffs_entiers[i]>1 else ''} {esp['original']}" for i, esp in enumerate(reactifs)]
        droite_eq = [f"{coeffs_entiers[len(reactifs)+i] if coeffs_entiers[len(reactifs)+i]>1 else ''} {esp['original']}" for i, esp in enumerate(produits)]
        return {"eq": " + ".join(gauche_eq) + " ➔ " + " + ".join(droite_eq), "elements": list(elements)}
    except Exception as e:
        return f"Erreur : {e}"

def generer_pdf_exercice(titre_ex, niveau, theme, contenu_ex, correction=None):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=20, leading=24, spaceAfter=15)
    meta_style = ParagraphStyle('MetaStyle', parent=styles['Normal'], fontSize=11, leading=14, textColor='gray', spaceAfter=20)
    body_style = ParagraphStyle('BodyStyle', parent=styles['Normal'], fontSize=10, leading=15, spaceAfter=12)
    story = []
    story.append(Paragraph(f"<b>ChemIA+ - {titre_ex}</b>", title_style))
    story.append(Paragraph(f"Niveau : {niveau} | Thème : {theme}", meta_style))
    story.append(Spacer(1, 10))
    story.append(Paragraph("<b>Énoncé de l'exercice :</b>", styles['Heading3']))
    story.append(Spacer(1, 5))
    for para in contenu_ex.split('\n'):
        if para.strip(): story.append(Paragraph(para.strip(), body_style))
    if correction:
        story.append(Spacer(1, 15))
        story.append(Paragraph("<b>Correction détaillée de ChemIA+ (9 étapes) :</b>", styles['Heading3']))
        story.append(Spacer(1, 5))
        for para in correction.split('\n'):
            if para.strip(): story.append(Paragraph(para.strip(), body_style))
    doc.build(story)
    buffer.seek(0)
    return buffer

# --- RENDU DES SECTIONS ---
if st.session_state.nav_selection == "🏠 Accueil & Présentation":
    col_text, col_illu = st.columns([3, 2])
    with col_text:
        st.markdown("<h1 class='neon-text' style='font-size: 48px;'>ChemIA+</h1>", unsafe_allow_html=True)
        st.markdown("### Votre Professeur de Chimie à Intelligence Artificielle")
        st.markdown("""
        Posez vos questions complexes, générez des fiches d'exercices structurées avec modélisations moléculaires de pointe,
        visualisez vos molécules avec le module PubChem et profitez d'une base de connaissances robuste.
        """)
        st.write(" ")
        if st.button("💬 Commencer une discussion"):
            st.session_state.nav_selection = "💬 Assistant IA & Discussion"
            st.rerun()

    with col_illu:
        st.markdown("""
        <div style="background: linear-gradient(135deg, rgba(6, 182, 212, 0.1) 0%, rgba(139, 92, 246, 0.1) 100%);
                    border: 1px solid rgba(6, 182, 212, 0.3); border-radius: 20px; padding: 40px; text-align: center;">
            <div style="font-size: 70px;">⚗️</div>
            <div style="margin-top: 15px; font-weight: bold; color: #06b6d4; font-size: 18px;">Visualisation 2D & 3D Interactive</div>
            <p style="font-size: 12px; color: #94a3b8; margin-top: 8px;">Propulsé par la base sémantique locale ChromaDB et PubChem</p>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("### 🌟 Fonctionnalités phares de ChemIA+")
    col_a, col_b, col_c, col_d = st.columns(4)
    with col_a:
        st.markdown("<div class='glass-card'><h4>💬 Assistant IA</h4><p>Posez vos questions sur la chimie organique et générale.</p></div>", unsafe_allow_html=True)
    with col_b:
        st.markdown("<div class='glass-card'><h4>📝 Résolution d'exos</h4><p>Solutions étape par étape et fiches de révisions PDF.</p></div>", unsafe_allow_html=True)
    with col_c:
        st.markdown("<div class='glass-card'><h4>⚖️ Équilibreur</h4><p>Calculs exacts de stœchiométrie et d'oxydoréduction.</p></div>", unsafe_allow_html=True)
    with col_d:
        st.markdown("<div class='glass-card'><h4>🧮 Calculs</h4><p>Outils d'analyses mathématiques fiables (pH, dilutions, gaz parfaits).</p></div>", unsafe_allow_html=True)

elif st.session_state.nav_selection == "💬 Assistant IA & Discussion":
    st.markdown("<h2 class='neon-text'>💬 Discussion Scientifique & Recherche Fédérée</h2>", unsafe_allow_html=True)
    st.write("Profitez d'un tuteur connecté aux sources open-access en temps réel.")

    if "messages" not in st.session_state:
        st.session_state.messages = []

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    question = st.chat_input("Posez votre question à ChemIA+...")
    if question:
        st.session_state.messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            placeholder = st.empty()
            texte_streamed = ""
            try:
                client = genai.Client(api_key=api_key)
                orchestrator = ScientificOrchestrator()
                routing_prompt = f"Analyse la requête suivante : '{question}'. Réponds par SEARCH ou NATIVE."
                route_decision = client.models.generate_content(model="gemini-3.1-flash-lite", contents=routing_prompt).text.strip().upper()

                external_sources_context = ""
                if "SEARCH" in route_decision:
                    with st.spinner("Interrogation des bases scientifiques..."):
                        loop = asyncio.new_event_loop()
                        asyncio.set_event_loop(loop)
                        sources_results = loop.run_until_complete(orchestrator.query_all(question))
                        loop.close()
                        for src_res in sources_results:
                            name = src_res["source"]
                            if src_res["status"] == "success" and src_res["results"]:
                                external_sources_context += f"\n\n[Source : {name}]\n"
                                for doc in src_res["results"][:3]:
                                    external_sources_context += f"- {doc}\n"

                rag_context = ""
                recherche_doc = collection.query(query_texts=[question], n_results=2)
                if recherche_doc and recherche_doc["documents"] and len(recherche_doc["documents"]) > 0 and recherche_doc["documents"][0]:
                    rag_context = "\n\nCONTEXTE INTERNE :\n" + "\n".join(recherche_doc["documents"][0])

                instructions = f"Tu es ChemIA+, un système expert d'apprentissage de chimie de niveau supérieur. Reste rigoureux et pédagogue. {rag_context} {external_sources_context}"

                # Construction propre de l'historique sans rupture de f-string
                historique = ""
                for m in st.session_state.messages[-8:]:
                    historique += f"\n{m['role']}: {m['content']}"

                reponse_stream = client.models.generate_content_stream(model="gemini-3.1-flash-lite", contents=instructions + historique)
                for chunk in reponse_stream:
                    if chunk.text:
                        texte_streamed += chunk.text
                        placeholder.markdown(texte_streamed + "▌")
                placeholder.markdown(texte_streamed)
                st.session_state.messages.append({"role": "assistant", "content": texte_streamed})
            except Exception as e:
                st.error(f"Erreur : {e}")

elif st.session_state.nav_selection == "📝 Atelier d'Exercices Guidés":
    st.markdown("<h2 class='neon-text'>📝 Atelier d'Exercices Guidés par l'IA</h2>", unsafe_allow_html=True)
    st.write("Générez un exercice sur-mesure et exportez l'exercice au format PDF !")

    col_niv, col_theme = st.columns(2)
    with col_niv:
        niveau_ex = st.selectbox("Sélectionnez votre niveau :", [
            "6ème - 5ème (Bases des mélanges, états de la matière)",
            "4ème - 3ème (Atomes, molécules, combustions, pH)",
            "Seconde (Mole, solutions, configurations électroniques)",
            "Première (Oxydoréduction, dosages, chimie organique fonctionnelle)",
            "Terminale (Cinétique, équilibres, acides-bases, estérification)",
            "Université / Supérieur (Thermodynamique, orbitales, spectroscopie RMN/IR)"
        ])

    with col_theme:
        themes_disponibles = {
            "6ème - 5ème (Bases des mélanges, états de la matière)": ["Mélanges homogènes et hétérogènes", "Changements d'états physiques"],
            "4ème - 3ème (Atomes, molécules, combustions, pH)": ["Combustion du carbone et du méthane", "Formules chimiques des molécules simples"],
            "Seconde (Mole, solutions, configurations électroniques)": ["La mole et la constante d'Avogadro", "Préparation de solutions (dilution/dissolution)"],
            "Première (Oxydoréduction, dosages, chimie organique fonctionnelle)": ["Couples d'oxydoréduction et demi-équations", "Groupes caractéristiques & Nomenclature"],
            "Terminale (Cinétique, équilibres, acides-bases, estérification)": ["Facteurs cinétiques et temps de demi-réaction", "Réaction d'estérification & hydrolyse"],
            "Université / Supérieur (Thermodynamique, orbitales, spectroscopie RMN/IR)": ["Enthalpie de Gibbs", "Spectrométrie RMN", "Mécanismes (SN1/SN2)"]
        }
        theme_ex = st.selectbox("Thème :", themes_disponibles.get(niveau_ex, ["Général"]))

    if "exercice_genere" not in st.session_state: st.session_state.exercice_genere = None
    if "correction_generee" not in st.session_state: st.session_state.correction_generee = None
    if "correction_demandee" not in st.session_state: st.session_state.correction_demandee = False
    if "mol_visuelles" not in st.session_state: st.session_state.mol_visuelles = []

    if st.button("🎯 Générer l'exercice ChemIA+"):
        st.session_state.correction_demandee = False
        st.session_state.correction_generee = None
        st.session_state.mol_visuelles = []
        with st.spinner("Génération de l'exercice par le tuteur... "):
            try:
                client = genai.Client(api_key=api_key)
                prompt_ex = f"Génère un exercice de chimie de niveau '{niveau_ex}' sur le thème '{theme_ex}'. Ajoute obligatoirement à la fin de ta réponse une ligne sous la forme 'MOLECULES: Aspirin, Water'."
                response = client.models.generate_content(model="gemini-3.1-flash-lite", contents=prompt_ex)
                texte_total = response.text

                lignes = texte_total.split("\n")
                exercice_propre = []
                for l in lignes:
                    if l.startswith("MOLECULES:"):
                        mols = [m.strip() for m in l.replace("MOLECULES:", "").split(",") if m.strip()]
                        st.session_state.mol_visuelles = mols
                    else:
                        exercice_propre.append(l)
                st.session_state.exercice_genere = "\n".join(exercice_propre)
            except Exception as e:
                st.error(f"Erreur : {e}")

    if st.session_state.exercice_genere:
        st.info("📖 ÉNONCÉ DE L'EXERCICE CHIMIQUE :")
        st.markdown(st.session_state.exercice_genere)

        if st.session_state.mol_visuelles:
            st.markdown("##### 🔬 Structures moléculaires 2D extraites pour vous aider :")
            cols = st.columns(len(st.session_state.mol_visuelles))
            for idx, mol in enumerate(st.session_state.mol_visuelles):
                with cols[idx]:
                    img_url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{requests.utils.quote(mol)}/PNG"
                    st.image(img_url, caption=f"Composé : {mol}", use_container_width=True)

        st.subheader("💬 Soumettre votre réponse")
        reponse_utilisateur = st.text_area("Rédigez vos étapes de calcul ici :", key="user_answer_area")

        col_eval, col_indice = st.columns(2)
        with col_eval:
            if st.button("🔬 Évaluer ma réponse", use_container_width=True):
                if not reponse_utilisateur.strip():
                    st.warning("Veuillez formuler une réponse d'abord.")
                else:
                    with st.spinner("Analyse en cours..."):
                        try:
                            client = genai.Client(api_key=api_key)
                            prompt_eval = f"Tuteur bienveillant. Évalue la réponse de l'étudiant pour cet exercice :\n{st.session_state.exercice_genere}\n\nRéponse de l'étudiant : {reponse_utilisateur}. Ne donne pas directement le résultat, guide-le."
                            eval_resp = client.models.generate_content(model="gemini-3.1-flash-lite", contents=prompt_eval)
                            st.success("🔬 RETOUR DU TUTEUR :")
                            st.markdown(eval_resp.text)
                        except Exception as e:
                            st.error(f"Erreur : {e}")
        with col_indice:
            if st.button("🗝️ Obtenir la Correction", use_container_width=True):
                st.session_state.correction_demandee = True

        if st.session_state.correction_demandee and not st.session_state.correction_generee:
            with st.spinner("Rédaction de la correction..."):
                try:
                    client = genai.Client(api_key=api_key)
                    prompt_corr = f"Donne la correction détaillée selon la méthodologie des 9 étapes pour cet exercice :\n{st.session_state.exercice_genere}"
                    corr_resp = client.models.generate_content(model="gemini-3.1-flash-lite", contents=prompt_corr)
                    st.session_state.correction_generee = corr_resp.text
                except Exception as e:
                    st.error(f"Erreur : {e}")

        if st.session_state.correction_generee:
            st.warning("📋 CORRECTION COMPLÈTE :")
            st.markdown(st.session_state.correction_generee)

        pdf_data = generer_pdf_exercice("Exercice de Chimie", niveau_ex, theme_ex, st.session_state.exercice_genere, st.session_state.correction_generee)
        st.download_button(
            label="📥 Télécharger l'exercice en PDF",
            data=pdf_data,
            file_name="exercice_chemia_plus.pdf",
            mime="application/pdf",
            use_container_width=True
        )

elif st.session_state.nav_selection == "📚 Base de Connaissances RAG":
    st.markdown("<h2 class='neon-text'>📚 Base de Connaissances Sémantique</h2>", unsafe_allow_html=True)
    st.write("Indexation directe de vos supports de cours pour le RAG.")

    col1, col2 = st.columns(2)
    with col1:
        domaine = st.selectbox("Domaine", ["Chimie_Generale", "Chimie_Organique", "Chimie_Analytique", "Chimie_des_Solutions"], key="kb_domaine")
        niveau = st.selectbox("Niveau d'étude", ["6ème-3ème", "Seconde-Terminale C/D", "Licence_1", "Licence_2", "Licence_3", "Master"], key="kb_niveau")
    with col2:
        chapitre = st.text_input("Chapitre / Thème", "Structure_Atomique", key="kb_chapitre")
        fichiers_charges = st.file_uploader("Uploader des documents de référence", type=["pdf", "docx", "txt"], accept_multiple_files=True, key="kb_files")

    if st.button("Indexation sémantique des documents", key="btn_kb_index"):
        if fichiers_charges:
            for file in fichiers_charges:
                texte = extraire_texte(file)
                if texte:
                    chunks = decouper_segments(texte)
                    for idx, chunk in enumerate(chunks):
                        doc_id = f"{file.name}_chunk_{idx}"
                        collection.upsert(
                            documents=[chunk],
                            metadatas=[{
                                "source": file.name,
                                "domaine": domaine,
                                "niveau": niveau,
                                "chapitre": chapitre
                            }],
                            ids=[doc_id]
                        )
            st.success("✅ Documents intégrés avec succès dans la base vectorielle !")
        else:
            st.warning("Veuillez d'abord déposer des fichiers.")

elif st.session_state.nav_selection == "⚖️ Équilibreur de Réactions":
    st.markdown("<h2 class='neon-text'>⚖️ Analyseur et Équilibreur Chimique</h2>", unsafe_allow_html=True)
    eq_input = st.text_input("Saisissez l'équation à équilibrer :", "Cu + Ag^+ -> Cu^2+ + Ag")
    if st.button("Analyser & Équilibrer"):
        res = equilibrer_reaction(eq_input)
        if isinstance(res, dict):
            st.success(f"**Équation équilibrée :** `{res['eq']}`")
        else:
            st.error(res)

elif st.session_state.nav_selection == "🧮 Calculateur Déterministe":
    st.markdown("<h2 class='neon-text'>🧮 Outil de Calcul Déterministe</h2>", unsafe_allow_html=True)
    type_calcul = st.selectbox("Grandeur à évaluer :", ["Dilution", "Gaz Parfaits", "pH d'une solution"])
    if type_calcul == "pH d'une solution":
        C_ph = st.number_input("Concentration (mol/L)", min_value=1e-8, value=1e-2, format="%.8f")
        if st.button("Calculer le pH"):
            st.success(f"pH de la solution = {-math.log10(C_ph):.3f}")
    elif type_calcul == "Dilution":
        C_m = st.number_input("Concentration mère (mol/L)", min_value=0.0, value=1.0, format="%.4f")
        V_f = st.number_input("Volume fille (L)", min_value=0.0, value=0.1, format="%.4f")
        C_f = st.number_input("Concentration fille (mol/L)", min_value=0.0, value=0.1, format="%.4f")
        if st.button("Calculer le volume mère à prélever"):
            if C_m > 0:
                v_m = (C_f * V_f) / C_m
                st.success(f"Volume mère à prélever : {v_m*1000:.4f} mL")

elif st.session_state.nav_selection == "🔬 Module de Recherche PubChem":
    st.markdown("<h2 class='neon-text'>🔬 Recherche Moléculaire PubChem</h2>", unsafe_allow_html=True)
    nom_mol = st.text_input("Saisissez le nom exact de la molécule :", "Aspirin")
    if st.button("Rechercher dans la base internationale"):
        url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{requests.utils.quote(nom_mol.strip())}/property/MolecularFormula,MolecularWeight,IUPACName/JSON"
        try:
            res = requests.get(url, timeout=8).json()
            st.json(res["PropertyTable"]["Properties"][0])
        except Exception as e:
            st.error(f"Molécule non identifiée ou indisponible : {e}")
