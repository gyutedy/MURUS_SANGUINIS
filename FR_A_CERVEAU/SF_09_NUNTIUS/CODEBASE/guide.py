"""Le guide des commandes : chaque commande avec sa forme, son effet, un exemple.

Pourquoi ce fichier et pas `/aide` : `/aide` liste des noms. Un operateur qui se
deplace sans son PC a besoin de la **forme exacte** et d'un **exemple copiable**,
sinon il devine, et une commande devinee ne fait rien (ou fait autre chose).

`/guide` envoie l'index ; `/guide <section>` envoie la section en detail. Chaque
section tient sous la limite Telegram (4096 caracteres), sinon on la coupe en deux.
"""
from __future__ import annotations

SECTIONS = {
    "scenario": {
        "titre": "0. PARCOURS COMPLET — de zero au livrable, dans l'ordre",
        "lignes": [
            "MODE NON-LIVE (titre + glow + sous-titres)",
            "",
            "1. Creer et activer la campagne (une seule active a la fois) :",
            "   /campagne nouvelle PREME_202612 Preme dir",
            "   ('dir' = meme directive, seule la VOD change ; sans 'dir' = directive neuve)",
            "",
            "2. Verifier ce que la campagne exige :",
            "   /campagne PREME_202612 <token>",
            "   /directive        (ce qui est declare, ce qui manque)",
            "",
            "3. Poser le logo (une image avec sa legende) :",
            "   photo + legende /watermark",
            "",
            "4. Ouvrir le siege, en donnant la VOD :",
            "   /lancer siege https://www.twitch.tv/videos/...",
            "   /parcours         (attend la fin, puis donne ta prochaine commande)",
            "",
            "5. Lire le pack, puis ton acte :",
            "   /verdict siege valide",
            "",
            "6. Revue 1 — LOOK (blur, titre, watermark) :",
            "   /lancer look      puis   /verdict look valide",
            "",
            "7. Revue 2 — POSTPROD (glow, sous-titres, LUT, fade) :",
            "   /lancer postprod   puis   /verdict postprod valide",
            "",
            "8. Rendu des 9 clips :",
            "   /rendu            puis   /etat",
            "",
            "9. Verifier chaque clip avant de livrer :",
            "   /clips            /rapport A01      /rapport A02 ...",
            "",
            "10. Livraison + ton verdict final :",
            "    /lancer livraison   puis   /verdict livraison valide",
            "",
            "11. Publication (pas encore branchee) :",
            "    /publier VALIDER PUBLICATION PREME_202612 A01",
            "",
            "MODE LIVE (coupe moteur : ni titre, ni sous-titres, ni glow)",
            "",
            "1. /campagne nouvelle <nom> <star> dir",
            "2. photo + legende /watermark",
            "3. /lancer siege <url>        puis  /verdict siege valide",
            "4. /vive A01,A02,A03          puis  /etat",
            "5. /lancer livraison          puis  /verdict livraison valide",
            "",
            "A TOUT MOMENT",
            "  /parcours  ou j'en suis, et la prochaine commande",
            "  /stop      ce qui tourne (n'arrete rien)",
            "  /stop siege | /stop tout",
        ],
    },
    "campagne": {
        "titre": "1. CAMPAGNE — pour qui je travaille",
        "lignes": [
            "/campagne",
            "  Ce que ca fait : montre la campagne active et toutes les campagnes connues.",
            "  Exemple : /campagne",
            "",
            "/campagne nouvelle <nom> <star> dir",
            "  Ce que ca fait : NOUVELLE campagne de la MEME star, MEME directive.",
            "  Seule la VOD change. La campagne devient active tout de suite.",
            "  Exemple : /campagne nouvelle PREME_202612 Preme dir",
            "",
            "/campagne nouvelle <nom> <star>",
            "  Ce que ca fait : campagne NEUVE, sa directive reste a declarer.",
            "  Un siege est REFUSE tant que la directive n'est pas collee.",
            "  Exemple : /campagne nouvelle NOVA_202612 Nova",
            "",
            "/campagne <nom> <token>",
            "  Ce que ca fait : l'etat d'une campagne. Le token prouve l'identite.",
            "  Exemple : /campagne PREME_202611 70f120a8",
            "",
            "/campagne <nom> <token> go | nogo",
            "  Ce que ca fait : active (et coupe les autres) ou desactive.",
            "  Exemple : /campagne PREME_202611 70f120a8 go",
            "",
            "Regle : UNE seule campagne active. En activer une desactive les autres.",
        ],
    },
    "directive": {
        "titre": "2. DIRECTIVE — ce que la campagne exige",
        "lignes": [
            "Colle le bloc directement, sans commande devant :",
            "",
            "plateformes: youtube_shorts, instagram_reels",
            "requirements: Preme point focal | watermark visible",
            "taux: 0.6",
            "budget: 2500",
            "financee: oui",
            "compte: 42",
            "focus: oui",
            "",
            "Ce que ca fait : chaque ligne va dans le bon fichier de la campagne",
            "ACTIVE. Une cle inconnue fait REFUSER le bloc entier, et rien n'est ecrit.",
            "",
            "/directive",
            "  Ce que ca fait : montre ce qui est declare et ce qui MANQUE.",
            "  Exemple : /directive",
            "",
            "Cles acceptees : plateformes, requirements, banned, taux, budget,",
            "financee, compte, focus, createur, langue, campaign_id, watermark, star.",
        ],
    },
    "watermark": {
        "titre": "3. WATERMARK — le logo de la campagne",
        "lignes": [
            "/watermark",
            "  Ce que ca fait : montre le PNG declare et son poids.",
            "  Exemple : /watermark",
            "",
            "/watermark + une PHOTO en piece jointe",
            "  Ce que ca fait : verifie l'image, la range dans le dossier de campagne",
            "  et la declare. Un fichier qui n'est pas une image est REFUSE.",
            "  Exemple : envoie l'image avec la legende /watermark",
            "",
            "Sans watermark declare, le rendu doit refuser : un clip sans logo de",
            "campagne est disqualifie par le client.",
        ],
    },
    "siege": {
        "titre": "4. SIEGE — de la VOD au pack",
        "lignes": [
            "/lancer siege <url de la VOD>",
            "  Ce que ca fait : transcrit (si besoin), selectionne les fenetres,",
            "  ecrit le pack. Refuse si aucune campagne active ou si sa directive",
            "  n'est pas declaree.",
            "  Exemple : /lancer siege https://www.twitch.tv/videos/2909800627",
            "",
            "Ensuite tu regardes le pack, puis :",
            "/verdict siege valide",
            "  Ce que ca fait : ouvre la frigate suivante.",
            "",
            "Le pack porte un token (par exemple 70f120a8) : c'est le token du SIEGE,",
            "different du token de campagne.",
        ],
    },
    "verdict": {
        "titre": "5. VERDICT — ton acte entre deux frigates",
        "lignes": [
            "/verdict <fregate> valide | refuse [motif]",
            "  Ce que ca fait : ecrit ton acte dans REVIEW/verdicts.jsonl.",
            "  Une frigate ne s'ouvre que si l'amont est VALIDE sur la MEME sortie.",
            "  Exemple : /verdict siege valide",
            "  Exemple : /verdict siege refuse fenetres hors sujet",
            "",
            "Frigates non-live : siege -> look -> postprod -> rendu -> livraison",
            "Frigates live : siege -> vive -> livraison",
            "",
            "Refuser ferme l'aval : c'est un acte, pas un silence.",
        ],
    },
    "parcours": {
        "titre": "6. PARCOURS — ou en est la chaine",
        "lignes": [
            "/parcours",
            "  Ce que ca fait : la campagne active, les deux chaines (non-live et live),",
            "  les verdicts deja portes, et LA PROCHAINE COMMANDE a taper.",
            "  Exemple : /parcours",
            "",
            "/etat",
            "  Ce que ca fait : les derniers runs GitHub et leurs liens.",
            "",
            "/clips",
            "  Ce que ca fait : la liste des livrables LUTH_A0x_final.mp4.",
            "",
            "/rapport A01",
            "  Ce que ca fait : les mesures d'un clip (synchro, qa_pass, durees).",
            "",
            "/guide [section]",
            "  Ce que ca fait : ce guide. /guide campagne pour une section.",
            "  Exemple : /guide verdict",
        ],
    },
    "rendu": {
        "titre": "7. FABRICATION — non-live et live",
        "lignes": [
            "/lancer look",
            "  Ce que ca fait : ouvre la revue 1 (LOOK) sur GitHub Pages.",
            "  Exige : verdict siege valide.",
            "  Exemple : /lancer look",
            "",
            "/lancer postprod",
            "  Ce que ca fait : ouvre la revue 2 (glow, sous-titres, LUT, fade).",
            "  Exige : verdict look valide.",
            "",
            "/rendu",
            "  Ce que ca fait : rend les 9 clips (voie premium) et les publie en",
            "  artefacts. Exige : les DEUX codex signes.",
            "  Exemple : /rendu",
            "",
            "/vive A01,A02,A03",
            "  Ce que ca fait : coupe par le moteur, mode LIVE : pas de titre, pas de",
            "  sous-titres, pas de glow. Puis meme purge que le premium.",
            "  Exemple : /vive A01,A02,A03,A04,A05",
            "",
            "/lancer livraison",
            "  Ce que ca fait : manifeste V7 (sha256 + checklist, statut a_poster).",
        ],
    },
    "stop": {
        "titre": "8. STOP — voir et arreter",
        "lignes": [
            "/stop",
            "  Ce que ca fait : montre ce qui tourne. N'ARRETE RIEN.",
            "  Exemple : /stop",
            "",
            "/stop siege | rendu | vive | transcription | livraison | test",
            "  Ce que ca fait : arrete cette frigate, journalise l'acte 'annule'.",
            "  Exemple : /stop siege",
            "",
            "/stop <run_id>",
            "  Ce que ca fait : arrete ce run precis.",
            "  Exemple : /stop 46137378858",
            "",
            "/stop tout",
            "  Ce que ca fait : arrete tout ce qui tourne.",
            "",
            "Arreter est reversible : pas de phrase a taper. Publier ne l'est pas.",
        ],
    },
    "publication": {
        "titre": "9. PUBLICATION — pas encore branchee",
        "lignes": [
            "/publier VALIDER PUBLICATION <CAMPAGNE> A01",
            "  Ce que ca fait : exige une phrase complete tapee a la main.",
            "  Etat reel : le projet repond qu'il n'y a pas de jeton valide, et",
            "  RIEN n'est programme. Il ne simule pas un succes.",
            "  Exemple : /publier VALIDER PUBLICATION PREME_202611 A01",
            "",
            "Quand ce sera branche, la cle anti-doublon sera :",
            "  campagne:token_pack:clip   (ex: PREME_202611:70f120a8:A01)",
        ],
    },
}


def index():
    lignes = ["GUIDE MURUS", "",
              "/guide scenario = LE PARCOURS COMPLET, commande par commande", "",
              "/guide <section> pour le detail :", ""]
    for cle, section in SECTIONS.items():
        lignes.append("  /guide %-12s %s" % (cle, section["titre"]))
    lignes.append("")
    lignes.append("/guide toutes = tout d'un coup (coupe a 3800 caracteres)")
    lignes.append("/aide = la liste seche. /guide = la forme exacte et un exemple.")
    return "\n".join(lignes)


def section(nom):
    cle = str(nom or "").strip().lower()
    if not cle:
        return index()
    if cle == "toutes":
        return "\n\n".join(["%s\n%s" % (s["titre"], "\n".join(s["lignes"]))
                            for s in SECTIONS.values()])[:3800]
    if cle not in SECTIONS:
        return ("Section inconnue : %s. Sections : %s"
                % (cle, ", ".join(SECTIONS)))
    s = SECTIONS[cle]
    return s["titre"] + "\n\n" + "\n".join(s["lignes"])


def repondre(arguments):
    return section(arguments)
