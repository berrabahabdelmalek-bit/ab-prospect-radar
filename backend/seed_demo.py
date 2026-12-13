"""Charge un jeu de données fictif de démonstration dans SQLite.

Usage :
    python -m backend.seed_demo
"""

from __future__ import annotations

from backend.database import get_connection, init_db, upsert_prospect

DEMO_PROSPECTS = [
    {
        "siret": "90000000000001",
        "source": "sirene",
        "nom": "Menuiserie du Rhône (Démo)",
        "nom_normalise": "menuiserie du rhone demo",
        "naf": "43.32A",
        "secteur": "Menuiserie bois/PVC",
        "adresse": "12 Rue de la République",
        "code_postal": "69002",
        "ville": "Lyon",
        "lat": 45.7640,
        "lon": 4.8357,
        "distance_km": 0.4,
        "statut_kanban": "A_CONTACTER",
    },
    {
        "siret": "90000000000002",
        "source": "les deux",
        "nom": "Boulangerie Bellecour (Démo)",
        "nom_normalise": "boulangerie bellecour demo",
        "naf": "56.10C",
        "secteur": "Restauration rapide",
        "adresse": "4 Place Bellecour",
        "code_postal": "69002",
        "ville": "Lyon",
        "lat": 45.7578,
        "lon": 4.8320,
        "distance_km": 0.8,
        "site_web": "https://exemple-boulangerie.invalid",
        "audit_score": 45,
        "audit_statut": "SITE_A_AMELIORER",
        "audit_defauts": ["Pas de balise viewport mobile", "Temps de réponse > 3s"],
        "statut_kanban": "CONTACTE",
    },
    {
        "siret": "90000000000003",
        "source": "osm",
        "nom": "Atelier Élec Confluences (Démo)",
        "nom_normalise": "atelier elec confluences demo",
        "naf": "43.21A",
        "secteur": "Électricité",
        "adresse": "28 Cours Charlemagne",
        "code_postal": "69002",
        "ville": "Lyon",
        "lat": 45.7460,
        "lon": 4.8195,
        "distance_km": 2.3,
        "statut_kanban": "RELANCE",
    },
    {
        "siret": "90000000000004",
        "source": "sirene",
        "nom": "Plomberie Croix-Rousse (Démo)",
        "nom_normalise": "plomberie croix rousse demo",
        "naf": "43.22A",
        "secteur": "Plomberie / Chauffage",
        "adresse": "15 Grande Rue de la Croix-Rousse",
        "code_postal": "69004",
        "ville": "Lyon",
        "lat": 45.7755,
        "lon": 4.8318,
        "distance_km": 1.3,
        "date_creation": "2026-12-01",
        "statut_kanban": "RDV",
    },
    {
        "siret": "90000000000005",
        "source": "les deux",
        "nom": "Salon L'Atelier Coiffure (Démo)",
        "nom_normalise": "salon l atelier coiffure demo",
        "naf": "96.02A",
        "secteur": "Coiffure",
        "adresse": "88 Cours Vitton",
        "code_postal": "69006",
        "ville": "Lyon",
        "lat": 45.7702,
        "lon": 4.8552,
        "distance_km": 1.7,
        "site_web": "https://exemple-coiffure.invalid",
        "audit_score": 90,
        "audit_statut": "SITE_CORRECT_SEO",
        "statut_kanban": "GAGNE",
    },
    {
        "siret": "90000000000006",
        "source": "osm",
        "nom": "Garage Part-Dieu Auto (Démo)",
        "nom_normalise": "garage part dieu auto demo",
        "naf": "45.20A",
        "secteur": "Entretien / Réparation auto",
        "adresse": "40 Rue Garibaldi",
        "code_postal": "69003",
        "ville": "Lyon",
        "lat": 45.7610,
        "lon": 4.8515,
        "distance_km": 1.3,
        "statut_kanban": "A_CONTACTER",
    },
]


def seed() -> int:
    init_db()
    conn = get_connection()
    for p in DEMO_PROSPECTS:
        pid = upsert_prospect(conn, p)
        if p.get("statut_kanban"):
            conn.execute(
                "UPDATE prospects SET statut_kanban = ? WHERE id = ?",
                (p["statut_kanban"], pid),
            )
    conn.commit()
    conn.close()
    return len(DEMO_PROSPECTS)


if __name__ == "__main__":
    count = seed()
    print(f"{count} fiches fictives de démonstration insérées.")
