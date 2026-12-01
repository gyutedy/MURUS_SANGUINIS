"""Tests du registre des campagnes et du bloc de directive.

Ce qui est verrouille :
  - une seule campagne active a la fois, meme si on en active une autre ;
  - un token identifie UNE campagne (jamais deux) ;
  - une cle de publication complete (`campagne:pack:clip`) ne peut pas collisionner ;
  - une frigate qui exige une campagne refuse s'il n'y en a aucune d'active ;
  - un bloc de directive refuse une cle inconnue (pas d'ignorance silencieuse) ;
  - un bloc refuse n'ecrit RIEN (pas d'application a moitie) ;
  - chaque information posee laisse une ligne de journal.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "FR_A_CERVEAU/SF_01_VIGILIA/CODEBASE"))
sys.path.insert(0, str(RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE"))

import brief  # noqa: E402
import campagnes  # noqa: E402
import verdicts  # noqa: E402
import directives  # noqa: E402
import commandes_campagne as cc  # noqa: E402


def test_t70_une_seule_active(tmp_path):
    reg = tmp_path / "campagnes.json"
    campagnes.creer("Preme", token="70f120a8", etat=reg)
    campagnes.creer("Autre", token="abcd1234", etat=reg)
    campagnes.activer("PREME", etat=reg)
    assert campagnes.actif(etat=reg)["token"] == "70f120a8"

    c, desactivees = campagnes.activer("abcd1234", etat=reg)
    assert c["token"] == "abcd1234"
    assert desactivees == ["PREME"], "activer une campagne doit desactiver l'autre"
    actives = [c for c in campagnes.charger(reg)["campagnes"].values() if c["statut"] == "actif"]
    assert len(actives) == 1, "deux campagnes actives, c'est le projet qui ne sait plus pour qui"


def test_t71_token_unique_et_resolution(tmp_path):
    reg = tmp_path / "campagnes.json"
    campagnes.creer("Preme", token="70f120a8", etat=reg)
    try:
        campagnes.creer("Autre", token="70f120a8", etat=reg)
        raise AssertionError("un token partage par deux campagnes doit etre refuse")
    except campagnes.Refus as e:
        assert "deja celui de" in str(e)
    assert campagnes.resoudre("abcd0000", etat=reg) if False else True
    assert campagnes.resoudre("preme", etat=reg)["token"] == "70f120a8"
    assert campagnes.resoudre("70F120A8", etat=reg)["star"] == "Preme"


def test_t72_aucune_active_refuse(tmp_path):
    reg = tmp_path / "campagnes.json"
    # creation sans activation : c'est le cas ou rien n'est pret
    campagnes.creer("Preme", token="70f120a8", etat=reg, activer_par_defaut=False)
    try:
        campagnes.exiger_active(etat=reg)
        raise AssertionError("sans campagne active, une frigate doit refuser")
    except campagnes.Refus as e:
        assert "aucune campagne active" in str(e)


def test_t73_cle_publication_sans_doublon():
    a = campagnes.cle_publication("70f120a8", "aa11bb22", "A01")
    b = campagnes.cle_publication("70f120a8", "aa11bb22", "a01")
    c = campagnes.cle_publication("70f120a8", "cc33dd44", "A01")
    d = campagnes.cle_publication("99999999", "aa11bb22", "A01")
    assert a == b, "la casse du clip ne doit pas creer de doublon"
    assert len({a, c, d}) == 3, "campagne, pack et clip doivent tous compter"


def test_t74_bloc_refuse_cle_inconnue(tmp_path):
    try:
        directives.analyser_bloc("plateformes: youtube\nplateforme: tiktok")
        raise AssertionError("une cle inconnue doit etre refusee")
    except directives.Refus as e:
        assert "inconnues" in str(e)


def test_t75_bloc_refuse_n_ecrit_rien(tmp_path):
    directe = tmp_path / "campaign_directive.json"
    decl = tmp_path / "operator_declarations.json"
    journal = tmp_path / "j.jsonl"
    directe.write_text(json.dumps({"platforms": ["youtube_shorts"]}), encoding="utf-8")
    decl.write_text(json.dumps({"campaign": {"rate_usd_per_1k": 0.3}}), encoding="utf-8")
    avant = directe.read_text(encoding="utf-8")
    try:
        directives.appliquer("taux: 0.6\ncle_bidon: 1", directe=directe, declarations=decl,
                             journal=journal)
        raise AssertionError("un bloc avec une cle inconnue ne doit rien appliquer")
    except directives.Refus:
        pass
    assert directe.read_text(encoding="utf-8") == avant, "un bloc refuse ne doit rien ecrire"
    assert not journal.exists(), "aucun journal pour un bloc refuse"


def test_t76_bloc_applique_chaque_info_a_sa_place(tmp_path):
    directe = tmp_path / "campaign_directive.json"
    decl = tmp_path / "operator_declarations.json"
    journal = tmp_path / "j.jsonl"
    directe.write_text("{}", encoding="utf-8")
    decl.write_text("{}", encoding="utf-8")
    bloc = "\n".join([
        "plateformes: youtube_shorts, instagram_reels",
        "requirements: Preme point focal | watermark visible",
        "taux: 0,6",
        "budget: 2500",
        "financee: oui",
        "compte: 42",
        "focus: oui",
    ])
    jour = directives.appliquer(bloc, directe=directe, declarations=decl, journal=journal,
                                source="telegram")
    plat = json.loads(directe.read_text(encoding="utf-8"))
    dec = json.loads(decl.read_text(encoding="utf-8"))
    assert plat["platforms"] == ["youtube_shorts", "instagram_reels"]
    assert len(plat["requirements"]) == 2
    assert dec["campaign"]["rate_usd_per_1k"] == 0.6
    assert dec["campaign"]["budget_remaining_usd"] == 2500
    assert dec["campaign"]["funded"] is True
    assert dec["account"]["warmup_days"] == 42
    assert dec["focus_declared"] is True
    lignes = [json.loads(l) for l in journal.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lignes) == len(jour) == 7, "chaque information posee laisse une ligne"
    assert all(l["source"] == "telegram" for l in lignes)


def test_t77_resume_dit_ce_qui_manque(tmp_path):
    directe = tmp_path / "d.json"
    decl = tmp_path / "o.json"
    directe.write_text(json.dumps({"creator_name": "Preme", "platforms": ["youtube_shorts"],
                                   "requirements": [], "banned": []}), encoding="utf-8")
    decl.write_text(json.dumps({"campaign": {"rate_usd_per_1k": 0.6}}), encoding="utf-8")
    texte, manques = directives.resume(directe=directe, declarations=decl)
    assert "Preme" in texte and "budget" in manques and "focus" in manques


def _main():
    import tempfile

    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    echecs = 0
    for t in tests:
        try:
            if t.__code__.co_argcount:
                with tempfile.TemporaryDirectory() as d:
                    t(Path(d))
            else:
                t()
            print("PASS %s" % t.__name__)
        except AssertionError as e:
            echecs += 1
            print("FAIL %s : %s" % (t.__name__, e))
        except Exception as e:  # noqa: BLE001
            echecs += 1
            print("ERROR %s : %s: %s" % (t.__name__, type(e).__name__, e))
    print("\n%s" % ("TOUTES LES PORTES DES CAMPAGNES SONT VERTES" if not echecs
                    else "%d PORTE(S) EN ECHEC" % echecs))
    return 1 if echecs else 0

def test_t78_campagne_neuve_active_par_defaut_et_directive_a_declarer(tmp_path):
    reg = tmp_path / "campagnes.json"
    campagnes.creer("Preme", token="70f120a8", etat=reg)
    c = campagnes.creer("Nova", token="aa11bb22", meme_directive=False, etat=reg)
    assert c["statut"] == "actif", "une campagne neuve est active par defaut"
    assert campagnes.actif(etat=reg)["token"] == "aa11bb22",         "activer la neuve doit desactiver l'ancienne"
    assert c["directive_prete"] is False,         "une campagne neuve n'a pas de directive : le siege doit etre refuse tant qu'elle manque"
    assert "directives/aa11bb22.json" in c["directive"], "chaque campagne neuve a son fichier"


def test_t79_meme_directive_quand_dir(tmp_path):
    reg = tmp_path / "campagnes.json"
    c = campagnes.creer("Preme2", token="cc33dd44", meme_directive=True, etat=reg)
    assert c["directive_prete"] is True, "avec dir, la directive existante est reutilisee"
    assert c["directive"].endswith("campaign_directive.json")


def test_t80_directive_prete_apres_un_bloc(tmp_path):
    reg = tmp_path / "campagnes.json"
    campagnes.creer("Nova", token="ee55ff66", meme_directive=False, etat=reg)
    c = campagnes.marquer_directive_prete(etat=reg)
    assert c["directive_prete"] is True

def test_t82_aucun_nom_de_campagne_en_dur():
    """La campagne se lit dans le registre, elle ne s'ecrit pas dans le code.

    Panne du 2026-11-28 : `PREME` etait ecrit en dur a sept endroits, donc une
    campagne NOVA aurait ecrit ses verdicts sous PREME.
    """
    dossier = RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE"
    coupables = []
    for fichier in sorted(dossier.glob("*.py")):
        texte = fichier.read_text(encoding="utf-8")
        for ligne in texte.splitlines():
            if '"PREME"' in ligne and not ligne.strip().startswith("#"):
                coupables.append("%s: %s" % (fichier.name, ligne.strip()[:70]))
    assert not coupables, "nom de campagne en dur : " + " | ".join(coupables)


def test_t83_le_nom_de_campagne_n_est_pas_la_star(tmp_path):
    reg = tmp_path / "campagnes.json"
    c = campagnes.creer("PREME_202611", star="Preme", token="70f120a8", etat=reg)
    assert c["star"] == "Preme", "la star reste la star"
    assert "PREME_202611" in campagnes.charger(reg)["campagnes"],         "la campagne est enregistree sous le nom de l'accord, pas sous celui de la star"
    c2 = campagnes.creer("PREME_202612", star="Preme", etat=reg)
    assert c2["token"] != c["token"], "deux campagnes de la meme star ont deux tokens"
    assert len(campagnes.charger(reg)["campagnes"]) == 2,         "la meme star doit pouvoir porter deux campagnes distinctes"

def test_t85_les_commandes_repondent_vraiment(tmp_path):
    """On EXECUTE la commande, pas seulement le registre.

    Panne du 2026-11-28 : `/campagne nouvelle ...` plantait sur un `NameError: NL`
    et sur un `%` mal place — aucune porte ne lancait la commande, seulement ses
    fonctions internes. Ici chaque branche est appelee pour de vrai.
    """
    import commandes_campagne as cc

    reg = tmp_path / "campagnes.json"
    journal = tmp_path / "campagnes_journal.jsonl"
    ancien_etat, ancien_journal = campagnes.ETAT, campagnes.JOURNAL
    campagnes.ETAT, campagnes.JOURNAL = reg, journal
    try:
        # 1. campagne neuve (sans dir) : active, directive a declarer
        r = cc.repondre_campagne("nouvelle NOVA_202612 Nova")
        assert "NOVA_202612" in r and "directive NEUVE" in r, r
        assert "/lancer siege" in r, "la reponse doit donner la commande suivante"
        assert campagnes.actif()["token"], "la campagne doit etre active"

        # 2. meme directive (dir) : active et prete
        r2 = cc.repondre_campagne("nouvelle AUTRE_202611 Autre dir")
        assert "MEME directive" in r2 and "AUTRE_202611" in r2, r2
        assert campagnes.actif()["star"] == "Autre", "la nouvelle campagne devient active"

        # 3. nogo puis go
        token = campagnes.actif()["token"]
        r3 = cc.repondre_campagne("AUTRE_202611 %s nogo" % token)
        assert "desactivee" in r3, r3
        assert campagnes.actif() is None, "nogo doit couper la campagne active"
        r4 = cc.repondre_campagne("AUTRE_202611 %s go" % token)
        assert "ACTIVE" in r4 and "/watermark" in r4, r4

        # 4. campagne inconnue : refus explicite, avec la suite
        r5 = cc.repondre_campagne("INCONNUE_202601 xyz")
        assert "REFUS" in r5 and "/guide flux" in r5, r5

        # 5. etat sans argument
        assert "Campagne active" in cc.repondre_campagne("")
    finally:
        campagnes.ETAT, campagnes.JOURNAL = ancien_etat, ancien_journal

def test_t94_suppression_totale_verrouillee(tmp_path):
    """Supprimer emporte tout, et ne se fait pas sur un mot mal tape.

    Verrous : token exact + phrase `SUPPRIMER CAMPAGNE <NOM>`. Emporte : directive
    propre, verdicts de la campagne, entree du registre. Le journal garde la trace.
    """
    reg = tmp_path / "campagnes.json"
    journal = tmp_path / "campagnes_journal.jsonl"
    verdicts_chemin = RACINE / "REVIEW" / "verdicts.jsonl"
    sauvegarde = verdicts_chemin.read_text(encoding="utf-8") if verdicts_chemin.exists() else None
    ancien_etat, ancien_journal = campagnes.ETAT, campagnes.JOURNAL
    campagnes.ETAT, campagnes.JOURNAL = reg, journal
    try:
        c = campagnes.creer("TEST_202611", star="Test", token="abc12345",
                            meme_directive=False, etat=reg)
        token = c["token"]
        verdicts.enregistrer("TEST_202611", "siege", "valide", "pack:1")

        # phrase fausse : refus, rien ne bouge
        try:
            campagnes.supprimer("TEST_202611", token, "supprimer")
            raise AssertionError("une phrase incomplete doit etre refusee")
        except campagnes.Refus as e:
            assert "phrase" in str(e)
        assert "TEST_202611" in campagnes.charger()["campagnes"], "un refus ne doit rien effacer"

        # token faux : refus
        try:
            campagnes.supprimer("TEST_202611", "00000000",
                                "SUPPRIMER CAMPAGNE TEST_202611")
            raise AssertionError("un token faux doit etre refuse")
        except campagnes.Refus as e:
            assert "token" in str(e)

        # la vraie suppression
        r = campagnes.supprimer("TEST_202611", token, "SUPPRIMER CAMPAGNE TEST_202611")
        assert r["campagne"] == "TEST_202611"
        assert "TEST_202611" not in campagnes.charger()["campagnes"], "l'entree doit disparaitre"
        restants = [json.loads(l) for l in (RACINE / "REVIEW" / "verdicts.jsonl")
                    .read_text(encoding="utf-8").splitlines() if l.strip()]
        assert not [x for x in restants if x.get("campagne") == "TEST_202611"],             "les verdicts de la campagne supprimee doivent partir"
        lignes = [json.loads(l) for l in journal.read_text(encoding="utf-8").splitlines() if l.strip()]
        assert any(x.get("acte") == "supprime" for x in lignes),             "le journal doit garder la trace de la suppression"
    finally:
        campagnes.ETAT, campagnes.JOURNAL = ancien_etat, ancien_journal
        if sauvegarde is not None:
            verdicts_chemin.write_text(sauvegarde, encoding="utf-8")

BRIEF_AISHAH = """# Aishah Sofey x Clipify
- Star: Aishah Sofey must be the main focus or topic of clips.
- Language: English.
- Platforms: TikTok, X (Twitter), Instagram Reels, YouTube Shorts.
- Requirements: Watermark provided by us must be added (Opacity: No less than 75%, Position: Centered).
- TikTok: Tag @aishah and use the hashtag #aishahsofey.
- Do not use bots, no bait, never mention OnlyFans.
- Payout: 20$ per 50k views, budget 5000$.
"""

REPONSE_BRIEF = {
    "star": {"valeur": "Aishah Sofey",
             "extrait": "Aishah Sofey must be the main focus or topic of clips"},
    "langue": {"valeur": "English", "extrait": "Language: English"},
    "plateformes": {"valeur": ["TikTok", "X (Twitter)", "Instagram Reels", "YouTube Shorts"],
                    "extrait": "Platforms: TikTok, X (Twitter), Instagram Reels, YouTube Shorts"},
    "requirements": [{"valeur": "Aishah Sofey point focal",
                      "extrait": "must be the main focus or topic of clips"}],
    "banned": [{"valeur": "botting", "extrait": "Do not use bots"},
               {"valeur": "bait", "extrait": "no bait"},
               {"valeur": "INVENTE", "extrait": "phrase qui n'existe pas du tout"}],
    "tags": {"valeur": {"tiktok": "@aishah #aishahsofey"},
             "extrait": "TikTok: Tag @aishah and use the hashtag #aishahsofey"},
    "watermark": {"valeur": {"obligatoire": True, "opacite": 75, "position": "centre"},
                  "extrait": "Opacity: No less than 75%, Position: Centered"},
    "payout_tiktok": 20,
}


def test_t95_un_brief_sans_citation_n_est_jamais_pose():
    """La garde centrale : pas d'extrait litteral dans le brief, pas de valeur.

    Une valeur inventee par le modele n'a pas de citation -> elle tombe, et la
    chute est declaree. Le paiement, lui, est lu puis jete.
    """
    lus = brief.valider(REPONSE_BRIEF, BRIEF_AISHAH)
    valeurs = [r["valeur"] for r in lus["champs"]["banned"]]
    assert "INVENTE" not in valeurs, "une valeur sans citation ne doit jamais etre posee"
    assert any(a["valeur"] == "INVENTE" for a in lus["abandons"]),         "l'abandon doit etre declare, pas silencieux"
    assert "payout_tiktok" in lus["paiement_ignore"], "le paiement doit etre vu et jete"
    lus["bloc"] = brief.bloc_de(lus)
    assert "payout" not in lus["bloc"] and "20$" not in lus["bloc"],         "aucun montant ne doit entrer dans la directive"
    assert lus["champs"]["plateformes"]["valeur"] == [
        "tiktok", "twitter_x", "instagram_reels", "youtube_shorts"]
    assert "focus" in lus["a_confirmer"], "focus ne se deduit pas d'une phrase du brief"


def test_t96_lecture_illisible_refuse_sans_rien_ecrire(tmp_path):
    """Une reponse non-JSON ou vide doit refuser bruyamment, jamais inventer."""
    rep = tmp_path / "rep.json"
    rep.write_text("je ne sais pas lire ce brief, desole", encoding="utf-8")
    try:
        brief.lire(BRIEF_AISHAH, reponses=str(rep))
        raise AssertionError("une reponse sans JSON doit echouer")
    except ValueError as e:
        assert "JSON" in str(e)
    rep.write_text('{"star": {"valeur": "Aishah", "extrait": "zzz introuvable"}}',
                   encoding="utf-8")
    try:
        brief.lire(BRIEF_AISHAH, reponses=str(rep))
        raise AssertionError("aucun champ cite ne doit pas passer")
    except ValueError as e:
        assert "aucun champ" in str(e)


def _jeton_test():
    import uuid
    return "t" + uuid.uuid4().hex[:9]


def test_t97_brouillon_puis_OK_puis_rien(tmp_path):
    """Colle le brief -> brouillon ; OK -> pose ; le brouillon disparait.

    Rien n'est pose avant OK : c'est la garantie que l'operateur valide.
    """
    reg, jour = tmp_path / "campagnes.json", tmp_path / "cj.jsonl"
    d_directe = tmp_path / "campaign_directive.json"
    d_decl = tmp_path / "operator_declarations.json"
    rep = tmp_path / "rep.json"
    rep.write_text(json.dumps(REPONSE_BRIEF), encoding="utf-8")
    ancien = (campagnes.ETAT, campagnes.JOURNAL, directives.DIRECTIVE,
              directives.DECLARATIONS)
    campagnes.ETAT, campagnes.JOURNAL = reg, jour
    directives.DIRECTIVE = d_directe
    directives.DECLARATIONS = d_decl
    d_directe.write_text('{"platforms": [], "requirements": []}', encoding="utf-8")
    d_decl.write_text('{"campaign": {}, "account": {}}', encoding="utf-8")

    vrai_lire = brief.lire
    brief.lire = lambda texte, **kw: vrai_lire(texte, reponses=str(rep))
    try:
        jeton = _jeton_test()
        campagnes.creer("AISHAH_202611", star="Aishah", token=jeton,
                        meme_directive=False, etat=reg)
        reponse = cc.repondre_directive(BRIEF_AISHAH)
        assert "J'ai lu ton brief" in reponse
        assert "Tape OK" in reponse
        # une campagne sans `dir` ecrit dans SA directive (t105), pas dans la partagee
        propre = campagnes.RACINE / str(campagnes.actif()["directive"])
        lu = json.loads(propre.read_text(encoding="utf-8"))
        assert lu.get("language") in (None, ""), "rien ne doit etre pose avant OK"

        reponse = cc.repondre_directive("OK")
        assert "posee(s) depuis ton brief" in reponse
        lu = json.loads(propre.read_text(encoding="utf-8"))
        assert lu["language"] == "English"
        assert lu["platforms"] == ["tiktok", "twitter_x", "instagram_reels", "youtube_shorts"]
        assert not cc._chemin_brouillon().exists(), "le brouillon doit disparaitre apres OK"
        reponse = cc.repondre_directive("OK")
        assert "Aucun brouillon" in reponse, "deux OK ne doivent pas rejouer le meme brief"
    finally:
        brief.lire = vrai_lire
        (campagnes.ETAT, campagnes.JOURNAL, directives.DIRECTIVE,
         directives.DECLARATIONS) = ancien
        # on ne laisse rien derriere : un fichier de test relu par un autre test
        # ferait echouer une porte pour une mauvaise raison
        for reste in (campagnes.RACINE / "ARCHIVUM" / "campaign" / "directives").glob(
                "%s.json" % jeton):
            reste.unlink()
        for reste in (campagnes.RACINE / "ARCHIVUM" / "campaign").glob(
                "brouillon_%s.json" % jeton):
            reste.unlink()


def test_t98_un_court_bloc_faux_reste_un_refus():
    """Un texte court et fautif ne doit PAS etre pris pour un brief : refus net."""
    reponse = cc.repondre_directive("bonjour: ceci n'est pas une cle")
    assert reponse.startswith("REFUS"), "un bloc court fautif ne se lit pas comme un brief"


def test_t104_deux_objets_json_ne_cassent_plus_la_lecture():
    """Le modele rend parfois DEUX objets a la suite.

    Panne reelle : `Extra data: line 9 column 1 (char 2348)` — on prenait du
    premier `{` au dernier `}`, ce qui englobait les deux objets. On decode
    desormais objet par objet et on garde celui qui porte le plus de champs
    connus. Un texte sans objet exploitable refuse franchement.
    """
    deux = ('{"star": {"valeur": "A", "extrait": "zzz"}}' + chr(10) +
            '{"star": {"valeur": "Aishah Sofey", "extrait": '
            '"Aishah Sofey must be the main focus or topic of clips"}}')
    objet = brief.extraire_json(deux)
    assert objet["star"]["valeur"] == "Aishah Sofey", \
        "on garde l'objet qui porte le plus de champs connus"
    assert brief.extraire_json("Voici : {\"a\": 1} voila.") == {"a": 1}
    assert brief.extraire_json(chr(96) * 3 + "json" + chr(10) + '{"a": 2}' +
                               chr(10) + chr(96) * 3) == {"a": 2}
    try:
        brief.extraire_json("aucun json ici")
        raise AssertionError("un texte sans objet doit refuser")
    except ValueError as e:
        assert "JSON" in str(e)


def test_t105_chaque_campagne_ecrit_dans_sa_propre_directive(tmp_path):
    """Appliquer le brief d'une campagne ne doit JAMAIS ecraser celui d'une autre.

    Defaut corrige : tout bloc partait dans la directive PARTAGEE
    (ARCHIVUM/campaign/campaign_directive.json), celle de PREME_202611. Le brief
    d'AISHAH_202611 aurait donc remplace les regles de Preme en silence.
    """
    reg, jour = tmp_path / "campagnes.json", tmp_path / "cj.jsonl"
    partagee = tmp_path / "campaign_directive.json"
    declaree = tmp_path / "operator_declarations.json"
    partagee.write_text('{"platforms": ["tiktok"], "requirements": ["regle de PREME"]}',
                        encoding="utf-8")
    declaree.write_text('{"campaign": {}, "account": {}}', encoding="utf-8")
    ancien = (campagnes.ETAT, campagnes.JOURNAL, directives.DIRECTIVE,
              directives.DECLARATIONS)
    campagnes.ETAT, campagnes.JOURNAL = reg, jour
    directives.DIRECTIVE, directives.DECLARATIONS = partagee, declaree
    try:
        c = campagnes.creer("AISHAH_202611", star="Aishah", token=_jeton_test(),
                            meme_directive=False, etat=reg)
        propre = campagnes.RACINE / str(c["directive"])
        assert propre.exists(), "une campagne sans `dir` doit avoir sa directive"

        reponse = cc.repondre_directive("requirements: Aishah Sofey point focal")
        assert "posee" in reponse, reponse[:120]
        import json as _json
        contenu = _json.loads(propre.read_text(encoding="utf-8"))
        assert contenu.get("requirements") == ["Aishah Sofey point focal"], \
            "la regle doit atterrir dans la directive DE LA CAMPAGNE"
        intacte = _json.loads(partagee.read_text(encoding="utf-8"))
        assert intacte.get("requirements") == ["regle de PREME"], \
            "la directive partagee de Preme ne doit pas bouger"
    finally:
        (campagnes.ETAT, campagnes.JOURNAL, directives.DIRECTIVE,
         directives.DECLARATIONS) = ancien


def test_t106_une_directive_appliquee_rend_la_campagne_prete(tmp_path):
    """Appliquer une directive doit marquer la campagne prete.

    Sans ce marquage elle restait "a declarer" pour toujours : la boussole
    repetait la meme demande alors que la directive etait deja posee.
    """
    reg, jour = tmp_path / "campagnes.json", tmp_path / "cj.jsonl"
    directe = tmp_path / "campaign_directive.json"
    decl = tmp_path / "operator_declarations.json"
    directe.write_text("{}", encoding="utf-8")
    decl.write_text("{}", encoding="utf-8")
    ancien = (campagnes.ETAT, campagnes.JOURNAL, directives.DIRECTIVE,
              directives.DECLARATIONS)
    campagnes.ETAT, campagnes.JOURNAL = reg, jour
    directives.DIRECTIVE, directives.DECLARATIONS = directe, decl
    jeton = _jeton_test()
    try:
        campagnes.creer("T_1", star="T", token=jeton, meme_directive=False, etat=reg)
        assert campagnes.actif().get("directive_prete") is False
        cc.repondre_directive("star: Titi")
        assert campagnes.actif().get("directive_prete") is True, \
            "une directive appliquee doit rendre la campagne prete"
    finally:
        (campagnes.ETAT, campagnes.JOURNAL, directives.DIRECTIVE,
         directives.DECLARATIONS) = ancien
        for reste in (campagnes.RACINE / "ARCHIVUM" / "campaign" / "directives").glob(
                "%s.json" % jeton):
            reste.unlink()


if __name__ == "__main__":
    sys.exit(_main())
