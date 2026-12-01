"""Tests de la boussole : « -> ensuite : ... » doit dire VRAI a chaque etat.

Une boussole fausse est pire que pas de boussole : elle envoie l'operateur lancer un
rendu alors qu'un run tourne, ou signer une frigate deja signee. On deroule donc la
matrice des etats reels, un par un.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "FR_A_CERVEAU/SF_01_VIGILIA/CODEBASE"))
sys.path.insert(0, str(RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE"))

import campagnes  # noqa: E402
import prochaine  # noqa: E402
import ranger  # noqa: E402
import nuntius  # noqa: E402
import verdicts  # noqa: E402
import watermark  # noqa: E402


class Bac:
    """Un etat complet et isole : registre, verdicts, watermark, pack."""

    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.anciens = (campagnes.ETAT, campagnes.JOURNAL, verdicts.REGISTRE,
                        watermark.DIRECTIVE, watermark.DOSSIER, prochaine.sortie_presente)
        campagnes.ETAT = self.tmp / "campagnes.json"
        campagnes.JOURNAL = self.tmp / "campagnes.jsonl"
        verdicts.REGISTRE = self.tmp / "verdicts.jsonl"
        watermark.DIRECTIVE = self.tmp / "directive.json"
        watermark.DOSSIER = self.tmp / "watermarks"
        self.sorties = set()
        ancien = prochaine.sortie_presente
        prochaine.sortie_presente = lambda f: f in self.sorties
        self._ancienne_sortie = ancien
        # le pack appartient a la campagne du bac (t110 verifie le cas etranger)
        ancien_pack = prochaine.pack_de
        prochaine.pack_de = lambda active: "present" if "siege" in self.sorties else "absent"
        self._ancien_pack = ancien_pack

    def campagne(self, nom="TEST", star="Test", token="abc12345", active=True,
                 directive_prete=True):
        c = campagnes.creer(nom, star=star, token=token,
                            activer_par_defaut=active, etat=campagnes.ETAT)
        if not directive_prete:
            d = campagnes.charger()
            d["campagnes"][nom]["directive_prete"] = False
            campagnes.ecrire(d)
        return c

    def watermark(self, present=True):
        self.watermark_directive = self.tmp / "directive.json"
        self.watermark_directive.write_text(
            json.dumps({"watermark": {"file": "logo.png"}}), encoding="utf-8")
        if present:
            watermark.DOSSIER.mkdir(parents=True, exist_ok=True)
            (watermark.DOSSIER / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)

    def verdict(self, fregate, decision="valide"):
        campagnes.charger()
        verdicts.enregistrer("TEST", fregate, decision, "sortie:1", registre=verdicts.REGISTRE)

    def sortie(self, *fregates):
        self.sorties.update(fregates)

    def fermer(self):
        (campagnes.ETAT, campagnes.JOURNAL, verdicts.REGISTRE,
         watermark.DIRECTIVE, watermark.DOSSIER, _) = self.anciens
        prochaine.sortie_presente = self._ancienne_sortie
        prochaine.pack_de = self._ancien_pack


def test_t86_aucune_campagne(tmp_path):
    bac = Bac(tmp_path)
    try:
        d = prochaine.calculer()
        assert d["cle"] == "aucune_campagne" and "/campagne nouvelle" in d["commande"], d
    finally:
        bac.fermer()


def test_t87_campagne_inactive(tmp_path):
    bac = Bac(tmp_path)
    try:
        bac.campagne(active=False)
        d = prochaine.calculer()
        assert d["cle"] == "campagne_inactive", d
        assert d["commande"] == "/campagne TEST abc12345 go", d["commande"]
    finally:
        bac.fermer()


def test_t88_directive_puis_watermark(tmp_path):
    bac = Bac(tmp_path)
    try:
        bac.campagne(directive_prete=False)
        d = prochaine.calculer()
        assert d["cle"] == "directive_manquante", d
        assert d["commande"] == "/directive", d
        # et si un brief a deja ete LU, la prochaine etape est la validation
        import json as _json
        from pathlib import Path as _P
        jeton = campagnes.actif()["token"]
        brouillon = prochaine._P if False else None  # noqa: F841
        racine = _P(prochaine.__file__).resolve().parents[3]
        fichier = racine / "ARCHIVUM" / "campaign" / ("brouillon_%s.json" % jeton)
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_text(_json.dumps({"bloc": "star: X"}), encoding="utf-8")
        d_attente = prochaine.calculer()
        assert d_attente["cle"] == "brief_a_valider", d_attente
        assert "/directive OK" in d_attente["commande"], d_attente
        fichier.unlink()

        # on declare la directive, puis on regarde le watermark manquant
        etat = campagnes.charger()
        etat["campagnes"]["TEST"]["directive_prete"] = True
        campagnes.ecrire(etat)
        bac.watermark(present=False)
        d2 = prochaine.calculer()
        # declare mais absent du disque : "introuvable" ; pas declare : "manquant".
        # Dans les deux cas le geste est le meme : envoyer le PNG.
        assert d2["cle"] in ("watermark_manquant", "watermark_introuvable"), d2
        assert "/watermark" in d2["commande"], d2
    finally:
        bac.fermer()


def test_t89_run_en_cours_ne_propose_pas_de_doubler(tmp_path):
    bac = Bac(tmp_path)
    try:
        bac.campagne()
        bac.watermark()
        d = prochaine.calculer(runs=lambda: [{"fregate": "siege", "run": 1}])
        assert d["cle"] == "run_en_cours", d
        assert d["commande"] == "/parcours", "on ne propose pas de lancer pendant un run"
        d2 = prochaine.calculer(runs=lambda: [])
        assert d2["cle"] == "lancer_siege", d2
    finally:
        bac.fermer()


def test_t90_chaine_complete_dans_l_ordre(tmp_path):
    bac = Bac(tmp_path)
    try:
        bac.campagne()
        bac.watermark()
        assert prochaine.calculer()["cle"] == "lancer_siege", prochaine.calculer()

        bac.sortie("siege")
        assert prochaine.calculer()["cle"] == "verdict_siege", prochaine.calculer()

        bac.verdict("siege")
        d = prochaine.calculer()
        assert d["cle"] == "lancer_look", d
        assert d["commande"] == "/lancer look", d

        bac.sortie("look")
        assert prochaine.calculer()["cle"] == "verdict_look", prochaine.calculer()
        bac.verdict("look")

        assert prochaine.calculer()["cle"] == "lancer_postprod"
        bac.sortie("postprod")
        bac.verdict("postprod")

        assert prochaine.calculer()["cle"] == "lancer_rendu"
        bac.sortie("rendu")
        bac.verdict("rendu")

        assert prochaine.calculer()["cle"] == "lancer_livraison"
        bac.sortie("livraison")
        bac.verdict("livraison")

        d = prochaine.calculer()
        assert d["cle"] == "chaine_complete", d
        assert d["commande"] == "/publier VALIDER PUBLICATION TEST A01", d["commande"]
    finally:
        bac.fermer()


def test_t91_refus_dit_de_corriger(tmp_path):
    bac = Bac(tmp_path)
    try:
        bac.campagne()
        bac.watermark()
        bac.sortie("siege")
        bac.verdict("siege", "refuse")
        d = prochaine.calculer()
        assert d["cle"] == "refus_siege" and "REFUSE" in d["raison"], d
    finally:
        bac.fermer()


def test_t92_ligne_copiable_avec_vraies_valeurs(tmp_path):
    bac = Bac(tmp_path)
    try:
        bac.campagne(active=False)
        ligne, cle = prochaine.ligne()
        assert ligne.startswith("-> ensuite : "), ligne
        assert "TEST abc12345 go" in ligne, "la commande doit etre copiable telle quelle"
        assert "<NOM" not in ligne, "pas de placeholder quand la valeur est connue"
        assert cle == "campagne_inactive"
    finally:
        bac.fermer()


def _main():
    import tempfile

    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    echecs = 0
    for t in tests:
        try:
            with tempfile.TemporaryDirectory() as d:
                t(Path(d))
            print("PASS %s" % t.__name__)
        except AssertionError as e:
            echecs += 1
            print("FAIL %s : %s" % (t.__name__, e))
        except Exception as e:  # noqa: BLE001
            echecs += 1
            print("ERROR %s : %s: %s" % (t.__name__, type(e).__name__, e))
    print("\n%s" % ("TOUTES LES PORTES DE LA BOUSSOLE SONT VERTES" if not echecs
                    else "%d PORTE(S) EN ECHEC" % echecs))
    return 1 if echecs else 0

def test_t93_pas_de_radot_sur_la_meme_etape(tmp_path):
    """Robuste = utile, pas envahissant : la meme ligne ne se repete pas.

    Elle revient si l'etape change, ou si la derniere annonce date de plus de
    30 minutes (l'operateur a pu oublier).
    """
    etat = tmp_path / "prochaine_etat.json"
    assert prochaine.deja_dite("lancer_siege", etat=etat) is False

    prochaine.marquer("lancer_siege", etat=etat)
    assert prochaine.deja_dite("lancer_siege", etat=etat) is True,         "la meme etape ne doit pas etre repetee tout de suite"
    assert prochaine.deja_dite("verdict_siege", etat=etat) is False,         "un changement d'etape doit reapparaitre"

    # au-dela de la fenetre, on la redit : il a pu oublier
    assert prochaine.deja_dite("lancer_siege", minutes=-1, etat=etat) is False

    # un fichier casse ne doit pas empecher de repondre
    etat.write_text("pas du json", encoding="utf-8")
    assert prochaine.deja_dite("lancer_siege", etat=etat) is False


def test_t110_un_pack_etranger_n_est_jamais_propose(tmp_path):
    """Un pack de siege appartient a UNE campagne.

    Cause payee : la boussole a propose `/verdict siege valide` en lisant le pack de
    PREME_202611 alors que AISHA_02 etait active. Valider aurait fait entrer la
    sortie d'une autre campagne dans celle-ci. Un pack sans identite est traite
    comme etranger : on ne valide jamais a l'aveugle.
    """
    import json as _json
    chemin = prochaine.RACINE / "REVIEW" / "pack_stage.json"
    sauvegarde = chemin.read_text(encoding="utf-8") if chemin.exists() else None
    actif = campagnes.actif()
    if not actif:
        return  # rien a comparer : la porte ne peut pas se prononcer
    try:
        # 1. un pack SANS identite (l'ancien) est etranger
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(_json.dumps({"assets": []}), encoding="utf-8")
        assert prochaine.pack_de(actif) == "etranger", \
            "un pack sans campagne declaree ne doit jamais etre attribue"
        # 2. le pack d'une AUTRE campagne est etranger
        chemin.write_text(_json.dumps({"assets": [], "campagne": "UNE_AUTRE",
                                       "token": "00000000"}), encoding="utf-8")
        assert prochaine.pack_de(actif) == "etranger"
        d = prochaine.calculer()
        assert d["cle"] != "verdict_siege", \
            "un pack etranger ne doit jamais mener a un verdict"
        # 3. le pack de la campagne active est le sien
        chemin.write_text(_json.dumps({"assets": [], "campagne": "ACTIVE",
                                       "token": actif.get("token")}), encoding="utf-8")
        assert prochaine.pack_de(actif) == "present", \
            "le pack de la campagne active doit etre reconnu"
        # 4. fichier illisible = etranger, jamais une exception
        chemin.write_text("pas du json", encoding="utf-8")
        assert prochaine.pack_de(actif) == "etranger"
    finally:
        if sauvegarde is None:
            chemin.unlink(missing_ok=True)
        else:
            chemin.write_text(sauvegarde, encoding="utf-8")


def test_t111_l_etat_parle_du_siege_actuel_pas_du_precedent(tmp_path=None):
    """`/etat` ne doit jamais presenter le pack d'une autre campagne comme l'etat.

    Cause payee : il annoncait "Pack <token> — 9 assets signes" en lisant
    REVIEW/pack_stage.json, sans campagne ni VOD. C'etait le pack de PREME_202611.
    """
    import json as _json
    import nuntius
    chemin = prochaine.RACINE / "REVIEW" / "pack_stage.json"
    sauvegarde = chemin.read_text(encoding="utf-8") if chemin.exists() else None
    ancien_runs = nuntius.dernier_runs
    nuntius.dernier_runs = lambda n=5: (["(runs simules)"], None)
    actif = campagnes.actif()
    try:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        # un pack SANS campagne : il ne doit pas etre presente comme l'etat
        chemin.write_text(_json.dumps({"assets": [1, 2, 3], "pack_token": "70f120a8"}),
                          encoding="utf-8")
        texte = nuntius.cmd_etat("", 1)
        assert "Campagne active" in texte, "l'etat doit nommer la campagne active"
        assert "PAS le siege actuel" in texte, \
            "un pack d'une autre campagne doit etre DESIGNE comme tel : %s" % texte[:200]
        # le pack de la campagne active, lui, est annonce comme l'etat
        if actif:
            chemin.write_text(_json.dumps({"assets": [1], "campagne": "ACTIVE",
                                           "token": actif.get("token"),
                                           "vod": "https://twitch.tv/videos/1"}),
                              encoding="utf-8")
            texte = nuntius.cmd_etat("", 1)
            assert "Pack du siege ACTUEL" in texte, texte[:200]
            assert "videos/1" in texte, "l'etat doit citer la VOD du siege"
    finally:
        nuntius.dernier_runs = ancien_runs
        if sauvegarde is None:
            chemin.unlink(missing_ok=True)
        else:
            chemin.write_text(sauvegarde, encoding="utf-8")


def test_t112_aucune_campagne_en_dur_dans_le_siege(tmp_path=None):
    """Le rapport de siege et la phrase de publication ne nomment aucune campagne.

    Un fichier SIEGE_PREME.md ecrit par un siege AISHA_02, c'est l'ancien siege qui
    parle a la place du nouveau.
    """
    siege = (RACINE / ".github" / "workflows" / "murus_siege.yml").read_text(
        encoding="utf-8")
    assert "SIEGE_PREME" not in siege, "le rapport de siege nomme une campagne en dur"
    assert "SIEGE_%s.md" in siege or "SIEGE_*" in siege, \
        "le rapport doit porter le nom de la campagne active"
    for f in (RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/LISTEN/parse.py",
              RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/LISTEN/src/index.js"):
        texte = f.read_text(encoding="utf-8")
        assert "PUBLICATION PREME" not in texte, \
            "%s nomme une campagne reelle dans la phrase de publication" % f.name


def test_t113_un_siege_se_range_il_ne_s_efface_pas(tmp_path):
    """Chaque siege est conserve, mais range avec SA campagne et SA VOD.

    Un siege precedent ne doit ni disparaitre ni rester a la place du courant :
    il part dans ARCHIVUM/sieges/. Un pack sans identite va sous SANS_IDENTITE —
    on ne l'attribue jamais a la campagne active par commodite.
    """
    import json as _json
    import ranger
    pack = ranger.PACK
    archives = ranger.ARCHIVES
    sauvegarde = pack.read_text(encoding="utf-8") if pack.exists() else None
    ancien_archives = archives
    ranger.ARCHIVES = tmp_path / "sieges"
    try:
        pack.parent.mkdir(parents=True, exist_ok=True)
        # 1. un pack identifie : range sous SA campagne, pas sous l'active
        pack.write_text(_json.dumps({"assets": [1, 2], "campagne": "PREME_202611",
                                     "vod": "https://twitch.tv/videos/111"}),
                        encoding="utf-8")
        chemin = ranger.ranger(quand="2026-12-01T20:00:00Z")
        assert chemin and chemin.exists(), "le siege doit etre archive"
        assert chemin.parent.name == "PREME_202611", \
            "l'archive doit porter la campagne du pack (%s)" % chemin.parent.name
        assert not pack.exists(), "le pack courant doit etre retire apres rangement"
        contenu = _json.loads(chemin.read_text(encoding="utf-8"))
        assert contenu["archive"]["vod"].endswith("111")
        assert contenu["archive"]["range_le"]

        # 2. un pack SANS identite : jamais attribue a la campagne active
        pack.write_text(_json.dumps({"assets": [3]}), encoding="utf-8")
        chemin2 = ranger.ranger(quand="2026-12-01T20:05:00Z")
        assert chemin2.parent.name == "SANS_IDENTITE", \
            "un pack sans campagne ne doit pas etre attribue par defaut"

        # 3. deux rangements ne s'ecrasent jamais
        pack.write_text(_json.dumps({"assets": [4], "campagne": "X", "vod": "v"}),
                        encoding="utf-8")
        a = ranger.ranger(quand="2026-12-01T20:10:00Z")
        pack.write_text(_json.dumps({"assets": [5], "campagne": "X", "vod": "v"}),
                        encoding="utf-8")
        b = ranger.ranger(quand="2026-12-01T20:10:00Z")
        assert a != b and a.exists() and b.exists(), "aucune archive ne doit ecraser une autre"

        # 4. rien a ranger : on ne cree rien
        assert ranger.ranger() is None
    finally:
        ranger.ARCHIVES = ancien_archives
        if sauvegarde is not None:
            pack.write_text(sauvegarde, encoding="utf-8")


def test_t114_un_pack_est_identifie_par_son_token(tmp_path=None):
    """Un pack dont le token est celui d'une campagne du registre est identifie.

    Sans ca, un siege termine partait sous SANS_IDENTITE alors que son token disait
    exactement a qui il appartenait : une preuve vaut mieux qu'une supposition, et
    mieux qu'un abandon.
    """
    import json as _json
    import ranger
    pack = ranger.PACK
    sauvegarde = pack.read_text(encoding="utf-8") if pack.exists() else None
    ancien = ranger.ARCHIVES
    ranger.ARCHIVES = tmp_path / "sieges"
    actif = campagnes.actif()
    if not actif:
        return
    try:
        pack.parent.mkdir(parents=True, exist_ok=True)
        pack.write_text(_json.dumps({"assets": [1], "pack_token": actif.get("token")}),
                        encoding="utf-8")
        chemin = ranger.ranger(quand="2026-12-01T21:00:00Z")
        attendu = campagnes.nom_de(actif)
        assert chemin.parent.name == attendu, \
            "le token doit identifier la campagne (%s != %s)" % (chemin.parent.name, attendu)
    finally:
        ranger.ARCHIVES = ancien
        if sauvegarde is not None:
            pack.write_text(sauvegarde, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(_main())
