"""Génération de messages de prospection humains sans LLM pour A.B SOLUTIONS."""

import json
import random
from typing import Any, Optional

from backend.config import (
    COMPANY_CITY,
    COMPANY_EMAIL,
    COMPANY_NAME,
    COMPANY_PHONE,
    COMPANY_SIREN,
    COMPANY_TAGLINE,
    COMPANY_WEBSITE,
    COMPANY_ZONE,
)

_sig_lines = [
    COMPANY_NAME,
    COMPANY_TAGLINE,
    f"Site : {COMPANY_WEBSITE} | Email : {COMPANY_EMAIL}",
    f"Zone : {COMPANY_ZONE}",
]
if COMPANY_PHONE:
    _sig_lines.append(f"Tél : {COMPANY_PHONE}")
if COMPANY_SIREN:
    _sig_lines.append(f"SIREN : {COMPANY_SIREN}")
SIGNATURE = "\n".join(_sig_lines)

B2B_FOOTER = (
    "Message adressé dans le cadre de votre activité professionnelle "
    "(coordonnées issues des registres publics SIRENE / OpenStreetMap). "
    "Répondez STOP pour ne plus être contacté."
)

CORE_SEO_GEO = (
    "Aujourd'hui, un site ne suffit plus : vos clients vous cherchent sur Google, Google Maps, ChatGPT, Gemini et Siri. "
    "Le référencement passe avant tout : nous concevons des sites rapides, structurés SEO + GEO et 100 % à vous."
)

OFFRE_LANCEMENT = (
    "Dans le cadre de notre offre de lancement locale, nous appliquons 30 % de remise, "
    "avec une réduction supplémentaire si vous recommandez un autre professionnel du secteur."
)

TEMPLATES: dict[str, list[str]] = {
    "SANS_SITE_VERIFIE": [
        "{salut},\nNous accompagnons les professionnels autour de {base_city} et avons vu que {nom} à {ville} n'avait pas encore de site dédié.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} s'occupe de tout de A à Z (création, mise en ligne, référencement SEO + GEO).\n"
        f"{OFFRE_LANCEMENT}\nOn en parle 5 minutes ?",
        "{salut},\nEn regardant les pros de {ville}, nous avons constaté que {nom} n'avait pas encore de vitrine web.\n"
        f"{CORE_SEO_GEO}\n"
        "Nous gérons l'ensemble de A à Z pour vous laisser vous concentrer sur votre métier.\n"
        f"{OFFRE_LANCEMENT}\nDispo pour un court échange ?",
        "{salut},\nBasés à {base_city}, nous aidons les artisans et commerces de {ville} à capter les recherches locales.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} prend tout en charge de A à Z, sans jargon ni contrainte technique.\n"
        f"{OFFRE_LANCEMENT}\nEst-ce que {{vous_tu_avez}} 5 minutes cette semaine ?",
        "{salut},\nPour {nom} à {ville}, avoir une présence claire est devenu essentiel face aux concurrents du secteur.\n"
        f"{CORE_SEO_GEO}\n"
        "Nous créons votre site clé en main de A à Z.\n"
        f"{OFFRE_LANCEMENT}\nOn se cale un rapide appel ?",
    ],
    "SANS_SITE_PROBABLE": [
        "{salut},\nNous sommes basés à {base_city} et n'avons pas trouvé de site web au nom de {nom} à {ville} (nous avons peut-être mal cherché).\n"
        f"{CORE_SEO_GEO}\n"
        "Si {vous_tu_avez} besoin d'une création complète, {company} s'occupe de tout de A à Z.\n"
        f"{OFFRE_LANCEMENT}\nOn en parle 5 minutes ?",
        "{salut},\nEn cherchant {nom} à {ville}, aucun site officiel ne ressort clairement.\n"
        f"{CORE_SEO_GEO}\n"
        "Si {vous_tu_voulez} lancer ou structurer votre visibilité, nous gérons tout de A à Z.\n"
        f"{OFFRE_LANCEMENT}\nDispo pour un rapide échange ?",
        "{salut},\nNous accompagnons les entreprises locales autour de {base_city}.\n"
        "Nous ne sommes pas tombés sur un site dédié pour {nom} à {ville}.\n"
        f"{CORE_SEO_GEO}\n"
        f"{OFFRE_LANCEMENT}\nSi le sujet {{vous_tu_t}}intéresse, échangeons 5 minutes.",
        "{salut},\nBravo pour l'activité de {nom} à {ville}. En faisant une recherche locale, nous n'avons pas vu de site à votre nom.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} s'occupe de tout de A à Z si {vous_tu_voulez} passer un cap.\n"
        f"{OFFRE_LANCEMENT}",
    ],
    "SITE_A_AMELIORER": [
        "{salut},\nEn consultant le site de {nom} à {ville}, nous avons relevé un point bloquant : {defaut}.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} peut améliorer l'existant (refonte, vitesse, structure SEO + GEO) selon vos besoins, sans pression.\n"
        f"{OFFRE_LANCEMENT}\nOn en parle 5 minutes ?",
        "{salut},\nVotre site pour {nom} existe déjà, mais un détail freine vos demandes : {defaut}.\n"
        f"{CORE_SEO_GEO}\n"
        "Nous intervenons de manière souple pour optimiser la vitesse, la structure et le référencement.\n"
        f"{OFFRE_LANCEMENT}\nDispo pour un bref appel ?",
        "{salut},\nBasés à {base_city}, nous avons testé le site de {nom} à {ville} : {defaut}.\n"
        f"{CORE_SEO_GEO}\n"
        "Nous pouvons reprendre ou améliorer l'existant selon vos objectifs.\n"
        f"{OFFRE_LANCEMENT}\nEst-ce que {{vous_tu_avez}} 5 minutes cette semaine ?",
        "{salut},\nPour {nom} à {ville}, votre site actuel perd en efficacité à cause de ceci : {defaut}.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} vous accompagne sur la refonte ou l'optimisation SEO + GEO à votre rythme.\n"
        f"{OFFRE_LANCEMENT}",
    ],
    "SITE_INJOIGNABLE": [
        "{salut},\nEn voulant consulter le site de {nom} à {ville}, l'adresse semble actuellement inaccessible ou expirée.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} peut remettre votre site en ligne ou le moderniser (vitesse, structure SEO + GEO) selon vos besoins.\n"
        f"{OFFRE_LANCEMENT}\nOn en parle 5 minutes ?",
        "{salut},\nPetit signalement utile : le site indiqué pour {nom} à {ville} ne répond plus actuellement.\n"
        f"{CORE_SEO_GEO}\n"
        "Nous pouvons vous aider de manière souple à rétablir et optimiser votre présence.\n"
        f"{OFFRE_LANCEMENT}\nDispo pour un court échange ?",
        "{salut},\nEn cherchant {nom} à {ville}, le lien de votre site renvoie une erreur.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} intervient localement pour remettre au propre votre vitrine et votre référencement.\n"
        f"{OFFRE_LANCEMENT}",
        "{salut},\nVotre site pour {nom} semble hors ligne.\n"
        f"{CORE_SEO_GEO}\n"
        "Nous sommes basés à {base_city} et pouvons vous dépanner ou refondre l'existant sans pression.\n"
        f"{OFFRE_LANCEMENT}",
    ],
    "SITE_CORRECT_SEO": [
        "{salut},\nLe site de {nom} à {ville} est déjà bien en place techniquement.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} peut vous aider à aller plus loin sur la vitesse, la structure et le référencement SEO + GEO selon vos besoins.\n"
        f"{OFFRE_LANCEMENT}\nOn en parle 5 minutes ?",
        "{salut},\nBravo pour le site de {nom} à {ville}, la base est propre.\n"
        f"{CORE_SEO_GEO}\n"
        "Nous accompagnons les pros du secteur pour capter encore plus de demandes locales sur Google et les IA.\n"
        f"{OFFRE_LANCEMENT}\nDispo pour un rapide échange ?",
        "{salut},\nBasés à {base_city}, nous avons vu que {nom} avait déjà un site fonctionnel.\n"
        f"{CORE_SEO_GEO}\n"
        "Si {vous_tu_voulez} renforcer votre visibilité SEO + GEO sans tout refaire, nous intervenons de manière souple.\n"
        f"{OFFRE_LANCEMENT}",
        "{salut},\nVotre vitrine pour {nom} tient la route.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} peut optimiser votre référencement local et votre visibilité sur les moteurs IA.\n"
        f"{OFFRE_LANCEMENT}\nEst-ce que {{vous_tu_avez}} 5 minutes cette semaine ?",
    ],
    "NOUVELLE_CREATION": [
        "{salut},\nFélicitations pour le lancement de {nom} à {ville}.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} s'occupe de tout de A à Z pour démarrer avec une vraie visibilité locale.\n"
        f"{OFFRE_LANCEMENT}\nOn en parle 5 minutes ?",
        "{salut},\nBienvenue dans le tissu local avec la création de {nom} à {ville}.\n"
        f"{CORE_SEO_GEO}\n"
        "Nous accompagnons les jeunes entreprises de A à Z sur leur site et leur référencement.\n"
        f"{OFFRE_LANCEMENT}\nDispo pour un court échange ?",
        "{salut},\nBravo pour l'ouverture de {nom}.\n"
        f"{CORE_SEO_GEO}\n"
        "Basés à {base_city}, nous proposons une prise en charge complète et souple dès le lancement.\n"
        f"{OFFRE_LANCEMENT}",
        "{salut},\nToutes nos félicitations pour {nom} à {ville}.\n"
        f"{CORE_SEO_GEO}\n"
        "{company} vous aide à être trouvé dès les premiers mois.\n"
        f"{OFFRE_LANCEMENT}\nEst-ce que {{vous_tu_avez}} 5 minutes cette semaine ?",
    ],
}


def generate_outreach(prospect: dict[str, Any], variant_idx: Optional[int] = None, custom_template: Optional[dict[str, str]] = None) -> dict[str, Any]:
    """Génère email, SMS/WhatsApp et script d'appel 30s sans LLM pour A.B SOLUTIONS."""
    raw_tags = prospect.get("tags") or "[]"
    tags = json.loads(raw_tags) if isinstance(raw_tags, str) else raw_tags
    tutoiement = bool(prospect.get("tutoiement"))
    nom = prospect.get("nom") or "votre entreprise"
    ville = prospect.get("ville") or "votre secteur"
    raw_defauts = prospect.get("audit_defauts") or "[]"
    defauts = json.loads(raw_defauts) if isinstance(raw_defauts, str) else raw_defauts
    defaut_txt = defauts[0].lower() if defauts else "il gagnerait à être optimisé"

    audit_score = prospect.get("audit_score")
    audit_statut = prospect.get("audit_statut")
    if audit_statut == "SITE_INJOIGNABLE":
        primary_tag = "SITE_INJOIGNABLE"
    elif prospect.get("site_web") and audit_score is not None and audit_score >= 60:
        primary_tag = "SITE_CORRECT_SEO"
    else:
        primary_tag = "SANS_SITE_PROBABLE"

    for t in ("SITE_A_AMELIORER", "SANS_SITE_VERIFIE", "NOUVELLE_CREATION", "SANS_SITE_PROBABLE"):
        if t in tags:
            primary_tag = t
            break

    pool = TEMPLATES[primary_tag]
    idx = variant_idx % len(pool) if variant_idx is not None else random.randrange(len(pool))
    tpl = pool[idx]

    salut = "Bonjour" if not tutoiement else "Salut"
    vous_tu_avez = "vous avez" if not tutoiement else "tu as"
    vous_tu_voulez = "vous voulez" if not tutoiement else "tu veux"
    vous_tu_t = "vous " if not tutoiement else "t'"

    body = tpl.format(
        salut=salut,
        nom=nom,
        ville=ville,
        base_city=COMPANY_CITY,
        company=COMPANY_NAME,
        defaut=defaut_txt,
        vous_tu_avez=vous_tu_avez,
        vous_tu_voulez=vous_tu_voulez,
        vous_tu_t=vous_tu_t,
    )

    email_body = (
        f"{body}\n\n"
        "Vous trouverez en pièce jointe un premier aperçu visuel de ce à quoi pourrait ressembler votre futur site.\n\n"
        f"{SIGNATURE}\n\n---\n{B2B_FOOTER}"
    )
    sms_body = f"{body}\n\n{SIGNATURE}"
    subject = f"{nom} — Visibilité locale SEO + GEO ({ville})"

    if custom_template and (custom_template.get("body") or "").strip():
        # Modèle éditable dans l'interface : seuls les marqueurs connus sont remplacés.
        placeholders = {
            "{nom}": nom, "{ville}": ville, "{company}": COMPANY_NAME,
            "{base_city}": COMPANY_CITY, "{salut}": salut,
            "{signature}": SIGNATURE, "{footer}": B2B_FOOTER,
        }

        def _fill(text: str) -> str:
            for key, value in placeholders.items():
                text = text.replace(key, value)
            return text

        email_body = _fill(custom_template["body"])
        if "{signature}" not in custom_template["body"]:
            email_body += f"\n\n{SIGNATURE}\n\n---\n{B2B_FOOTER}"
        if (custom_template.get("subject") or "").strip():
            subject = _fill(custom_template["subject"])
        primary_tag = "MODELE_PERSO"

    phone_script = {
        "accroche": (
            f"Bonjour, ici {COMPANY_NAME} à {COMPANY_CITY}. "
            f"Nous appelons rapidement au sujet de {nom} à {ville} : "
            "aujourd'hui vos clients cherchent sur Google, Maps, ChatGPT et Gemini, "
            "et nous proposons une offre de lancement à -30 % sur nos sites structurés SEO + GEO."
        ),
        "objections": [
            {
                "objection": "Nous travaillons déjà par bouche-à-oreille / pas le temps.",
                "reponse": "Justement, le bouche-à-oreille reste la base, mais les clients vérifient ensuite sur Google et les IA. On peut faire un point de 5 minutes quand ça vous arrange, sans engagement.",
            },
            {
                "objection": "Nous avons déjà un site ou un prestataire.",
                "reponse": "Très bien, nous pouvons aussi intervenir de manière souple uniquement sur l'optimisation vitesse et référencement SEO + GEO, avec notre offre de lancement à -30 %.",
            },
        ],
    }

    return {
        "tag_utilise": primary_tag,
        "variant_idx": idx,
        "email_subject": subject,
        "email_body": email_body,
        "sms_body": sms_body,
        "phone_script": phone_script,
    }
