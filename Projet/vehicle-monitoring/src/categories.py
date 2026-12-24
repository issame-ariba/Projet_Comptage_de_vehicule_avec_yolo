"""Catégorie d'un véhicule suivi, commune à tout le système (membre 4, 24/12/2026).

Constat sur les vidéos réelles (voir RAPPORT_FINAL_PROJET.md, § 12) : la
classe de best.pt change souvent d'une image à l'autre pour un même ID
(A40 : 14 IDs sur 77 ; San Francisco : 54 sur 125). Avant cette correction,
la vidéo affichait la classe de l'image courante (étiquette qui scintille,
p. ex. « car » puis « truck » sur le même camion), les alertes enregistraient
la classe de l'image de l'alerte, alors que le tableau, la base et les exports
gardaient la catégorie du comptage : un même véhicule pouvait apparaître sous
deux catégories.

Règle unique, appliquée à l'affichage, aux alertes, à la base, aux exports et
au RAG :
- véhicule COMPTÉ : classe de best.pt à l'image du franchissement de la ligne,
  c'est-à-dire exactement la catégorie ajoutée aux comptages par le tracker du
  membre 2 (inchangé) ; elle est figée ;
- véhicule pas encore compté : classe la plus fréquente sur les images déjà vues
  (décision sur plusieurs images, sans scintillement) ;
- mode optionnel « vélos comptés à part » (``two_wheeler_check.
  count_bicycles_separately``) : une catégorie « motorbike » dont l'avis du
  modèle EXTERNE est « vélo probable » devient ``bicycle``. C'est le même ID,
  compté une seule fois : il passe de « motorbike » à « bicycle », il n'est
  jamais ajouté une seconde fois.

La classe brute de chaque image reste enregistrée dans ``tracks.csv``
(colonne ``class``) pour la traçabilité.

Un vote pondéré sur toutes les images a été évalué pour la catégorie COMPTÉE
(étiquetage manuel des 135 véhicules comptés de 6 vidéos) : aucune erreur corrigée, une
erreur ajoutée (trolleybus « bus » devenu « car »). Il n'est donc pas utilisé
pour les comptages.
"""
from collections import Counter

BICYCLE_CATEGORY = "bicycle"
MOTORBIKE = "motorbike"
BICYCLE_VERDICT = "velo probable"        # valeur de src.two_wheelers.BICYCLE
CATEGORY_LABELS_FR = {"bus": "bus", "car": "voiture", "motorbike": "moto",
                      "truck": "camion", BICYCLE_CATEGORY: "vélo (modèle externe)"}


def resolve_category(base_category, two_wheeler_verdict=None, bicycle_mode=False):
    """Catégorie finale d'un ID à partir de sa catégorie de base (comptage ou
    majorité) et, en mode vélo, de l'avis du modèle externe."""
    if bicycle_mode and base_category == MOTORBIKE and two_wheeler_verdict == BICYCLE_VERDICT:
        return BICYCLE_CATEGORY
    return base_category


def counted_by_class(tracker_by_class, counted_categories):
    """Comptage par catégorie après le mode vélo.

    ``tracker_by_class`` : comptage du membre 2 (référence, inchangée).
    ``counted_categories`` : {id compté: catégorie finale}. Seuls les passages
    motorbike -> bicycle sont appliqués ; le total ne change jamais."""
    out = Counter(tracker_by_class)
    moved = sum(1 for c in counted_categories.values() if c == BICYCLE_CATEGORY)
    if moved:
        moved = min(moved, out.get(MOTORBIKE, 0))
        out[MOTORBIKE] -= moved
        out[BICYCLE_CATEGORY] += moved
        if out[MOTORBIKE] == 0:
            del out[MOTORBIKE]
    return dict(out)
