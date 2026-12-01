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

import json
import sys
from datetime import datetime, timezone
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


def _brouillon_en_attente(token):
    """Un brief a-t-il ete lu sans etre valide ? Alors la prochaine tape est OK."""
    if not token:
        return False
    from pathlib import Path as _P
    racine = _P(__file__).resolve().parents[3]
    return (racine / "ARCHIVUM" / "campaign" / ("brouillon_%s.json" % token)).exists()


def _watermark_de(active):
    """Le watermark de CETTE campagne : absent, fichier_absent, ou present.

    Une campagne qui partage la directive lit la partagee (celle de PREME_202611) ;
    une campagne neuve lit la sienne. On ne demande donc jamais a Aishah de fournir
    le PNG de Preme, ni l'inverse.
    """
    import json
    if active.get("meme_directive") is False and active.get("directive"):
        fichier = watermark.RACINE / str(active["directive"])
    else:
        fichier = watermark.DIRECTIVE
    if not Path(fichier).exists():
        return "absent"
    try:
        d = json.loads(Path(fichier).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return "absent"
    nom = ((d.get("watermark") or {}).get("file") or "").strip()
    if not nom:
        return "absent"
    return "present" if (Path(watermark.DOSSIER) / nom).exists() else "fichier_absent"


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


def pack_de(active):
    """Le pack de siege appartient-il a la campagne active ?

    Rend "absent" (pas de pack), "etranger" (pack d'une autre campagne) ou "present".
    Cause payee : la boussole proposait `/verdict siege valide` en lisant le pack de
    PREME_202611 alors que la campagne active etait AISHA_02 — valider ce verdict
    aurait fait entrer la sortie d'une autre campagne dans celle-ci.
    """
    import json
    chemin = RACINE / "REVIEW" / "pack_stage.json"
    if not chemin.exists():
        return "absent"
    try:
        d = json.loads(chemin.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return "etranger"      # illisible = on ne s'en sert pas
    if not active:
        return "etranger"
    campagne_pack = str(d.get("campagne") or "").strip()
    jeton_pack = str(d.get("token") or d.get("campagne_token") or "").strip()
    attendu = str(active.get("token") or "").strip()
    if not campagne_pack and not jeton_pack:
        return "etranger"      # pack sans identite : on ne valide pas a l'aveugle
    if jeton_pack and attendu:
        return "present" if jeton_pack == attendu else "etranger"
    return "present" if campagne_pack == str(active.get("nom") or "").strip() else "etranger"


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
        # un brief deja LU attend une validation : c'est ca, la prochaine etape
        if _brouillon_en_attente(token):
            return {"cle": "brief_a_valider",
                    "commande": "/directive OK",
                    "raison": "j'ai lu ton brief pour %s, il attend ta validation" % nom}
        return {"cle": "directive_manquante",
                "commande": "/directive",
                "raison": "colle ton brief entier a la suite de /directive"}

    # 3. SON watermark — pas celui d'une autre campagne
    etat_wm = _watermark_de(active)
    if etat_wm == "absent":
        return {"cle": "watermark_manquant",
                "commande": "envoie l'image avec la legende /watermark",
                "raison": "aucun watermark declare pour %s" % nom}
    if etat_wm == "fichier_absent":
        return {"cle": "watermark_introuvable",
                "commande": "envoie l'image avec la legende /watermark",
                "raison": "le watermark declare pour %s n'est pas dans le depot" % nom}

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
        if fregate in ("siege",) and sortie_presente(fregate):
            etat_pack = pack_de(active)
            if etat_pack == "etranger":
                return {"cle": "pack_etranger",
                        "commande": LANCEMENT[fregate],
                        "raison": "le pack present appartient a une AUTRE campagne : "
                                  "relance le siege pour %s" % nom}
            if etat_pack == "absent":
                return {"cle": "lancer_%s" % fregate,
                        "commande": LANCEMENT[fregate],
                        "raison": "aucun pack de siege pour %s" % nom}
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


ETAT = RACINE / "ARCHIVUM" / "telegram" / "prochaine_etat.json"
RAFRAICHIR_MIN = 30          # au-dela, on la redit meme si rien n'a change


def _maintenant():
    return datetime.now(timezone.utc)


def deja_dite(cle, minutes=RAFRAICHIR_MIN, etat=None):
    """La meme etape a-t-elle deja ete annoncee il y a moins de N minutes ?

    Robuste = utile, pas envahissant : une ligne identique sur chaque message devient
    du papier peint et on ne la lit plus.
    """
    fichier = Path(etat or ETAT)
    if not fichier.exists():
        return False
    try:
        d = json.loads(fichier.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    if d.get("cle") != cle:
        return False
    try:
        quand = datetime.strptime(d.get("quand", ""), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return False
    return (_maintenant() - quand).total_seconds() < minutes * 60


def marquer(cle, etat=None):
    fichier = Path(etat or ETAT)
    try:
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_text(json.dumps({
            "cle": cle, "quand": _maintenant().strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, ensure_ascii=False) + chr(10), encoding="utf-8")
    except OSError:
        pass          # un etat non ecrit ne doit pas empecher de repondre


def ligne(mode="non-live", runs=None):
    """La ligne a coller en fin de message : courte, copiable, vraie."""
    d = calculer(mode, runs)
    return "-> ensuite : %s  (%s)" % (d["commande"], d["raison"]), d["cle"]
