"""La prochaine etape : une seule ligne, calculee sur l'etat reel.

Pourquoi un fichier dedie : sur un telephone, l'operateur ne doit rien retenir. Mais
une ligne ecrite en dur mentirait des que l'etat change (proposer /lancer siege alors
qu'un run tourne). Donc la ligne sort d'ICI, et `/parcours` comme chaque reponse
lisent la meme fonction — deux sources qui divergent, c'est la panne d'apres.

Regles :
  - la PREMIERE chose qui bloque dans l'ordre reel du parcours ;
  - les vraies valeurs (nom, token) pour que la commande soit copiable ;
  - quand un run tourne, on ne propose pas une commande : on propose d'attendre ;
  - on ne declenche jamais rien : le projet propose, l'operateur decide.
"""
from __future__ import annotations

import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RACINE / "FR_A_CERVEAU" / "SF_01_VIGILIA" / "CODEBASE"))
sys.path.insert(0, str(RACINE / "FR_A_CERVEAU" / "SF_09_NUNTIUS" / "CODEBASE"))

import campagnes  # noqa: E402
import verdicts  # noqa: E402
import watermark  # noqa: E402

CHAINE_NON_LIVE = ["siege", "look", "postprod", "rendu", "livraison"]
CHAINE_LIVE = ["siege", "vive", "livraison"]

# ce qui se lance, par fregate
LANCEMENT = {
    "siege": "/lancer siege <url de la VOD>",
    "look": "/lancer look",
    "postprod": "/lancer postprod",
    "rendu": "/rendu",
    "vive": "/vive A01,A02,A03",
    "livraison": "/lancer livraison",
}


def _nom_et_token(active):
    for nom, c in campagnes.charger()["campagnes"].items():
        if c.get("token") == active.get("token"):
            return nom, c.get("token")
    return None, None


# La SORTIE de chaque fregate. Sans elle, la fregate n'a pas tourne : on propose de
# la lancer, pas de signer. Avec elle, elle attend un verdict. Confondre les deux
# envoyait signer une revue qui n'avait jamais ete produite (defaut vu au t90).
SORTIES = {
    "siege": "REVIEW/pack_stage.json",
    "look": "REVIEW/codex_render.json",
    "postprod": "REVIEW/codex_postprod.json",
    "rendu": "REVIEW/render/render_report.json",
    "vive": "REVIEW/render/render_report.json",
    "livraison": "REVIEW/submissions.json",
}


def _pack_present():
    return (RACINE / "REVIEW" / "pack_stage.json").exists()


def sortie_presente(fregate):
    chemin = SORTIES.get(fregate)
    return bool(chemin) and (RACINE / chemin).exists()


def calculer(mode="non-live", runs=None):
    """Rend {"commande", "raison", "cle"} — `cle` sert a ne pas radoter."""
    # 1. une campagne active
    active = campagnes.actif()
    if active is None:
        connues = campagnes.charger()["campagnes"]
        if connues:
            nom, c = sorted(connues.items())[0]
            return {"cle": "campagne_inactive",
                    "commande": "/campagne %s %s go" % (nom, c.get("token")),
                    "raison": "aucune campagne active"}
        return {"cle": "aucune_campagne",
                "commande": "/campagne nouvelle <NOM_CAMPAGNE> <STAR> [dir]",
                "raison": "aucune campagne declaree"}

    nom, token = _nom_et_token(active)

    # 2. sa directive
    if not active.get("directive_prete", True):
        return {"cle": "directive_manquante",
                "commande": "colle ton bloc de directive (plateformes, taux, budget...)",
                "raison": "la campagne %s n'a pas encore de directive" % nom}

    # 3. son watermark
    if watermark.chemin_declare() is None:
        return {"cle": "watermark_manquant",
                "commande": "envoie l'image avec la legende /watermark",
                "raison": "aucun watermark declare pour %s" % nom}

    # 4. ce qui tourne deja : on ne propose pas de doubler
    if runs:
        actifs = runs()
        if actifs:
            return {"cle": "run_en_cours",
                    "commande": "/parcours",
                    "raison": "%d run(s) en cours (%s)" % (
                        len(actifs), ", ".join(a.get("fregate", "?") for a in actifs[:3]))}

    # 5. la chaine des verdicts, dans l'ordre
    chaine = CHAINE_LIVE if mode == "live" else CHAINE_NON_LIVE
    for rang, fregate in enumerate(chaine):
        v = verdicts.dernier(nom, fregate)
        if v and v.get("verdict") == "valide":
            continue
        if v and v.get("verdict") == "refuse":
            return {"cle": "refus_%s" % fregate,
                    "commande": LANCEMENT[fregate].replace("<url de la VOD>", "<url>"),
                    "raison": "%s a ete REFUSE (%s) : corrige puis relance"
                               % (fregate, v.get("motif") or "sans motif")}
        if not sortie_presente(fregate):
            return {"cle": "lancer_%s" % fregate,
                    "commande": LANCEMENT[fregate],
                    "raison": "%s n'a pas encore tourne (%s absent)" % (fregate, SORTIES[fregate])}
        return {"cle": "verdict_%s" % fregate,
                "commande": "/verdict %s valide" % fregate,
                "raison": "la sortie de %s est la : elle attend ton verdict" % fregate}

    return {"cle": "chaine_complete",
            "commande": "/publier VALIDER PUBLICATION %s A01" % nom,
            "raison": "chaine complete : reste la publication"}


def ligne(mode="non-live", runs=None):
    """La ligne a coller en fin de message : courte, copiable, vraie."""
    d = calculer(mode, runs)
    return "-> ensuite : %s  (%s)" % (d["commande"], d["raison"]), d["cle"]
