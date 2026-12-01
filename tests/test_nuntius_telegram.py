"""Tests du pilotage Telegram (NUNTIUS).\n\nCe qui est verrouille ici :\n- un chat etranger est ignore, sans reponse (aucune fuite) ;\n- une commande inconnue ne declenche rien ;\n- un acte irreversible sans la phrase complete est refuse ;\n- `update_id` deja journalise = ignoré (rejeu Telegram impossible) ;\n- le Worker Cloudflare et le contrat Python disent la meme chose ;\n- le workflow refuse un demandeur qui n'est pas l'operateur.\n"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/LISTEN"))
sys.path.insert(0, str(RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE"))

import parse  # noqa: E402

OPERATEUR = "7710898895"


def _up(texte, chat=OPERATEUR, uid=1):
    return {"update_id": uid, "message": {"message_id": 10, "chat": {"id": int(chat)},
                                          "text": texte}}


import tempfile
import selection_vue

def test_t40_chat_etranger_ignore():
    d = parse.analyser(_up("/rendu", chat="999999999"), [OPERATEUR])
    assert d["action"] == "ignore", "un chat etranger doit etre ignore"
    assert "texte" not in d, "on ne repond pas a un inconnu : pas de fuite d'information"
    assert d["raison"] == "chat_etranger"


def test_t41_commande_inconnue_ne_declenche_rien():
    d = parse.analyser(_up("/rm-rf"), [OPERATEUR])
    assert d["action"] == "repondre" and d["raison"] == "inconnue"
    d2 = parse.analyser(_up("bonjour sans slash"), [OPERATEUR])
    assert d2["action"] == "repondre" and d2["raison"] == "pas_une_commande"


def test_t42_publication_sans_phrase_refusee():
    d = parse.analyser(_up("/publier PREME A01"), [OPERATEUR])
    assert d["action"] == "repondre" and d["raison"] == "phrase_absente", \
        "un mot seul ne doit jamais publier"
    ok = parse.analyser(_up("/publier VALIDER PUBLICATION PREME A01"), [OPERATEUR])
    assert ok["action"] == "dispatch", "la phrase complete doit passer"
    presque = parse.analyser(_up("/publier VALIDER PUBLICATION A01"), [OPERATEUR])
    assert presque["action"] == "repondre", "une phrase incomplete ne passe pas"


def test_t43_rendu_sans_serrure():
    """L'operateur a refuse une serrure sur les rendus : /rendu passe seul."""
    d = parse.analyser(_up("/rendu"), [OPERATEUR])
    assert d["action"] == "dispatch" and d["commande"] == "/rendu"
    assert d["workflow"] == "murus_rendu.yml"


def test_t44_rapport_exige_argument():
    d = parse.analyser(_up("/rapport"), [OPERATEUR])
    assert d["raison"] == "argument_manquant"
    ok = parse.analyser(_up("/rapport A01"), [OPERATEUR])
    assert ok["action"] == "dispatch" and ok["arguments"] == "A01"


def test_t45_rejeu_impossible(tmp_path=None):
    import nuntius

    journal = RACINE / "ARCHIVUM" / "telegram" / "journal_test.jsonl"
    ancien = nuntius.JOURNAL
    nuntius.JOURNAL = journal
    try:
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.unlink(missing_ok=True)
        assert nuntius.deja_vu("88421") is False
        nuntius.noter(commande="/etat", update_id="88421", effet="execute")
        assert nuntius.deja_vu("88421") is True, \
            "un update_id journalise doit rendre le rejeu impossible"
        assert nuntius.deja_vu("88422") is False
    finally:
        journal.unlink(missing_ok=True)
        nuntius.JOURNAL = ancien


def test_t46_worker_et_contrat_alignes():
    js = (RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/LISTEN/src/index.js").read_text(encoding="utf-8")
    # Le relais ne tient PLUS la liste des commandes : c'etait une deuxieme verite,
    # et /brief, cablee dans le projet, etait refusee ici ("Commande inconnue").
    assert "const NOMS = new Set(" not in js,         "le Worker garde une liste de commandes en dur : le projet doit trancher"
    assert "NOM_VALIDE" in js, "le Worker doit valider la FORME du nom, pas son existence"
    assert "VALIDER\\s+PUBLICATION" in js, "le Worker ne verifie pas la phrase complete"
    assert "chat_etranger" in js, "le Worker ne marque pas les chats etrangers"
    assert "TELEGRAM_CHAT_IDS" in js, \
        "le Worker ne lit pas une LISTE de chats autorises (l'operateur doit pouvoir deleguer)"
    assert "update_id" in js and "update_id" in (
        RACINE / ".github/workflows/murus_telegram.yml").read_text(encoding="utf-8"), \
        "update_id doit traverser Worker -> workflow -> journal"


def test_t47_workflow_refuse_un_autre_demandeur():
    w = (RACINE / ".github/workflows/murus_telegram.yml").read_text(encoding="utf-8")
    assert "TELEGRAM_OPERATEUR_ID" in w, "le workflow ne revérifie pas le demandeur"
    assert "nuntius.py" in w, "le workflow n'execute pas la commande"
    assert "journal.jsonl" in w, "le workflow ne pousse pas le journal des decisions"


def _main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    echecs = 0
    for t in tests:
        try:
            t()
            print("PASS %s" % t.__name__)
        except AssertionError as e:
            echecs += 1
            print("FAIL %s : %s" % (t.__name__, e))
        except Exception as e:  # noqa: BLE001
            echecs += 1
            print("ERROR %s : %s: %s" % (t.__name__, type(e).__name__, e))
    print("\n%s" % ("TOUTES LES PORTES TELEGRAM SONT VERTES" if not echecs
                    else "%d PORTE(S) TELEGRAM EN ECHEC" % echecs))
    return 1 if echecs else 0

def test_t48_bloc_de_directive_sans_commande():
    """L'operateur colle son bloc, il ne tape pas /directive devant."""
    bloc = "plateformes: youtube_shorts, instagram_reels\ntaux: 0.6\nbudget: 2500"
    d = parse.analyser(_up(bloc), [OPERATEUR])
    assert d["action"] == "dispatch", "un bloc colle doit etre reconnu"
    assert d["commande"] == "/directive"
    assert "taux: 0.6" in d["arguments"], "le bloc doit passer entier, pas la 1re ligne"

    libre = parse.analyser(_up("salut, ca va ?"), [OPERATEUR])
    assert libre["action"] == "repondre", "un texte libre n'est pas une directive"


def test_t49_watermark_refuse_ce_qui_n_est_pas_une_image():
    import watermark

    tmp = RACINE / ".tmp"
    tmp.mkdir(exist_ok=True)
    faux = tmp / "pas_une_image.png"
    faux.write_text("ceci est du texte", encoding="utf-8")
    try:
        watermark.verifier_image(faux)
        raise AssertionError("un fichier texte ne doit pas passer pour un watermark")
    except watermark.Refus as e:
        assert "entete" in str(e) or "image" in str(e)
    vide = tmp / "vide.png"
    vide.write_bytes(b"")
    try:
        watermark.verifier_image(vide)
        raise AssertionError("un fichier vide doit etre refuse")
    except watermark.Refus as e:
        assert "vide" in str(e)
    faux.unlink(missing_ok=True)
    vide.unlink(missing_ok=True)

def test_t81_stop_sans_argument_montre_ce_qui_tourne():
    """`/stop` seul ne stoppe rien : il montre. Sinon on coupe une chaine par erreur."""
    import nuntius

    appels = {"cancel": 0}

    def faux_api(chemin, methode="GET", corps=None, jeton=None):
        if "/cancel" in chemin:
            appels["cancel"] += 1
            return 202, ""
        return 200, {"workflow_runs": [
            {"id": 111, "status": "in_progress", "html_url": "u"},
            {"id": 222, "status": "completed", "html_url": "u"},
        ]}

    vrai = nuntius.api
    nuntius.api = faux_api
    try:
        texte = nuntius.cmd_stop("", OPERATEUR)
        assert "Ce qui tourne" in texte and "111" in texte, texte
        assert appels["cancel"] == 0, "/stop sans argument ne doit rien annuler"

        texte2 = nuntius.cmd_stop("siege", OPERATEUR)
        assert "Arret demande" in texte2 and appels["cancel"] >= 1, texte2
    finally:
        nuntius.api = vrai

def test_t84_le_guide_couvre_chaque_commande():
    """Le guide doit couvrir ce qui existe, avec la forme exacte et un exemple."""
    import guide
    import nuntius

    tout = "\n".join("\n".join(x["lignes"]) for x in guide.SECTIONS.values())
    assert len(guide.section("toutes")) <= 3800, "le guide complet depasse la limite Telegram"
    for commande in nuntius.COMMANDES:
        if commande in ("/aide", "/guides"):
            continue
        nom = commande.lstrip("/")
        assert "/" + nom in tout, "commande absente du guide : %s" % commande

    attendus = {"flux", "scenario", "campagne", "directive", "watermark", "siege",
                "verdict", "parcours", "rendu", "stop", "publication"}
    assert set(guide.SECTIONS) == attendus, "sections du guide incompletes"

    for cle, section in guide.SECTIONS.items():
        texte = "\n".join(section["lignes"])
        if cle in ("scenario", "flux"):
            assert texte.count("/") >= 10, "cette section est faite de commandes"
        else:
            assert "Exemple" in texte or "Colle le bloc" in texte,                 "section sans exemple copiable : %s" % cle
        assert len(texte) < 3900, "section trop longue pour Telegram : %s" % cle

    assert "/guide" in guide.index()

    # les exemples ne doivent pas ressembler a une donnee reelle : un operateur lit
    # "PREME" comme une obligation (panne signalee le 2026-11-28)
    source_guide = (RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE/guide.py").read_text(encoding="utf-8")
    assert "PREME" not in source_guide, "un nom de campagne reel traine dans les exemples"
    assert "<NOM_CAMPAGNE>" in source_guide, "les exemples doivent etre des placeholders"

    # le flux doit montrer la suite par des fleches, dans l'ordre reel
    flux = guide.section("flux")
    assert flux.count("v" + chr(10)) >= 8 or flux.count("->") >= 3,         "le flux n'a pas de fleches"
    etapes = ["/campagne nouvelle", "/watermark", "/lancer siege", "/verdict siege",
              "/lancer look", "/verdict look", "/lancer postprod", "/rendu",
              "/lancer livraison"]
    pos = [flux.find(e) for e in etapes]
    assert all(x >= 0 for x in pos), "etape absente du flux"
    assert pos == sorted(pos), "le flux n'est pas dans l'ordre"
    assert "BRANCHES" in flux, "le flux doit dire quoi faire quand ca refuse"

    # le parcours complet doit citer les commandes DANS L'ORDRE du parcours
    parcours = guide.section("scenario")
    ordre = ["/campagne nouvelle", "/watermark", "/lancer siege", "/verdict siege",
             "/lancer look", "/verdict look", "/lancer postprod", "/verdict postprod",
             "/rendu", "/clips", "/lancer livraison"]
    positions = [parcours.find(c) for c in ordre]
    assert all(p >= 0 for p in positions), "commande absente du parcours complet"
    assert positions == sorted(positions), "le parcours complet n'est pas dans l'ordre"
    assert "/vive" in parcours, "le mode live doit avoir son parcours"


def test_t99_un_brief_colle_arrive_intact(tmp_path=None):
    """Le texte de l'operateur passe par un FICHIER, pas par la ligne de commande.

    Cause payee : le brief Aishah contient des guillemets et des tirets ; injecte
    entre guillemets dans le shell, il fermait la citation, argparse refusait le
    reste, et le bot restait MUET. Ici on verifie que le fichier rend le texte
    intact, guillemets et tirets compris.
    """
    import argparse
    from pathlib import Path as _P
    brief = (
        "# Aishah Sofey x Clipify" + chr(10) +
        "- Platforms: TikTok, X (Twitter)" + chr(10) +
        '- Never mention "OnlyFans"— say Content Creator instead.' + chr(10) +
        "- Payout: 20$ per 50k" + chr(10)
    )
    tmp_path = tmp_path or Path(tempfile.mkdtemp())
    chemin = tmp_path / "arguments.txt"
    chemin.write_text(brief, encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--arguments", default="")
    ap.add_argument("--arguments-fichier", default="")
    args = ap.parse_args(["--arguments-fichier", str(chemin)])
    lu = _P(args.arguments_fichier).read_text(encoding="utf-8")
    assert lu == brief, "le brief doit arriver octet pour octet"
    assert chr(34) + "OnlyFans" + chr(34) in lu, "les guillemets doivent survivre"
    assert chr(10) + "- Payout" in lu, "les tirets de debut de ligne doivent survivre"

def test_t118_la_question_du_projet_trouve_sa_reponse():
    """Une question publiee doit avoir une reponse possible depuis Telegram.

    Sans `/selection`, la porte `selection_approved` ne pouvait etre franchie que par
    les Actions du depot : le projet posait une question a laquelle l'operateur ne
    pouvait pas repondre, et la chaine s'arretait pour toujours.
    """
    source = (RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE/nuntius.py").read_text(
        encoding="utf-8")
    assert "/selection" in source, "la commande de reponse n'est pas cablee"
    assert "def cmd_selection" in source
    assert "selection_approved" in source, "la reponse doit atteindre la porte"
    assert "answers.json" in source, "la reponse de l'operateur doit etre tracee"

    # le guide doit la documenter (t84 l'exige pour toute commande)
    guide = (RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE/guide.py").read_text(
        encoding="utf-8")
    assert "/selection" in guide, "commande non documentee dans le guide"


def test_t119_la_selection_est_montree_pas_seulement_posee():
    """On ne valide pas ce qu'on ne voit pas.

    La question etait posee avec une selection que l'operateur ne pouvait voir que
    dans le depot, et sans les deux versions (EN source, FR comprehension). La vue
    doit exister, etre branchee sur /selection sans argument, et ne jamais casser
    sans cle de modele.
    """
    import selection_vue
    source = (RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE/nuntius.py").read_text(
        encoding="utf-8")
    assert "selection_vue" in source, "/selection sans argument doit montrer la selection"
    assert "def vue" in Path(selection_vue.__file__).read_text(encoding="utf-8")
    # sans cle, la traduction rend None au lieu de lever : la vue reste lisible
    ancien = os.environ.pop("NVIDIA_API_KEY", None)
    try:
        assert selection_vue.traduire("un titre de test", {}) is None
    finally:
        if ancien is not None:
            os.environ["NVIDIA_API_KEY"] = ancien
    # le siege doit envoyer la liste a l'operateur
    siege = (RACINE / ".github/workflows/murus_siege.yml").read_text(encoding="utf-8")
    assert "selection_vue.py" in siege, \
        "le siege doit montrer la selection sur Telegram, pas seulement dans le depot"


if __name__ == "__main__":
    sys.exit(_main())
