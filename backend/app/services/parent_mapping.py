from __future__ import annotations

PARENT_MAPPING_ITEMS: tuple[tuple[str, str], ...] = (
    (
        "Compteur electrique chauffage armoire CVC.xlsx",
        "UO Centrale de mesure AGBT.xlsx",
    ),
    (
        "Compteur electrique ventilation armoire CVC.xlsx",
        "UO Centrale de mesure AGBT.xlsx",
    ),
    (
        "Compteur electrique ascenseur AGBT RDC.xlsx",
        "UO Centrale de mesure AGBT.xlsx",
    ),
    (
        "Compteur electrique CVC unite exterieure CTA AGBT RDC.xlsx",
        "UO Centrale de mesure AGBT.xlsx",
    ),
    (
        "Compteur electrique CVC unite exterieure VDI AGBT RDC.xlsx",
        "UO Centrale de mesure AGBT.xlsx",
    ),
    ("UO Compteur (fictif) RDC.xlsx", "UO Centrale de mesure AGBT.xlsx"),
    ("UO Centrale de mesure TD R+1.xlsx", "UO Centrale de mesure AGBT.xlsx"),
    ("UO Centrale de mesure TD R+2.xlsx", "UO Centrale de mesure AGBT.xlsx"),
    (
        "UO Compteur electrique photovoltaique AGBT RDC.xlsx",
        "UO Centrale de mesure AGBT.xlsx",
    ),
    (
        "Compteur electrique eclairage AGBT RDC.xlsx",
        "UO Compteur (fictif) RDC.xlsx",
    ),
    ("Compteur electrique PC AGBT RDC.xlsx", "UO Compteur (fictif) RDC.xlsx"),
    ("Compteur electrique CVC AGBT RDC.xlsx", "UO Compteur (fictif) RDC.xlsx"),
    (
        "Compteur electrique ballon ECS AGBT RDC.xlsx",
        "UO Compteur (fictif) RDC.xlsx",
    ),
    (
        "Compteur electrique ballon ECS TD R+1.xlsx",
        "UO Centrale de mesure TD R+1.xlsx",
    ),
    (
        "Compteur electrique eclairage TD R+1.xlsx",
        "UO Centrale de mesure TD R+1.xlsx",
    ),
    (
        "Compteur electrique PCFM TD R+1.xlsx",
        "UO Centrale de mesure TD R+1.xlsx",
    ),
    (
        "Compteur electrique CVC TD R+1.xlsx",
        "UO Centrale de mesure TD R+1.xlsx",
    ),
    (
        "Compteur electrique ballon ECS TD R+2.xlsx",
        "UO Centrale de mesure TD R+2.xlsx",
    ),
    (
        "Compteur electrique eclairage TD R+2.xlsx",
        "UO Centrale de mesure TD R+2.xlsx",
    ),
    (
        "Compteur electrique PCFM TD R+2.xlsx",
        "UO Centrale de mesure TD R+2.xlsx",
    ),
    (
        "Compteur electrique unite exterieure studio TD R+2.xlsx",
        "UO Centrale de mesure TD R+2.xlsx",
    ),
    (
        "Compteur electrique unite interieure studio TD R+2.xlsx",
        "UO Centrale de mesure TD R+2.xlsx",
    ),
    (
        "UO Compteur electrique CVC TD R+2.xlsx",
        "UO Centrale de mesure TD R+2.xlsx",
    ),
    (
        "Compteur energie thermique CTA double flux.xlsx",
        "UO Compteur energie thermique sous-station.xlsx",
    ),
)


def build_parent_mapping() -> dict[str, str]:
    """Return the known parent-child counter mapping."""
    return dict(PARENT_MAPPING_ITEMS)
