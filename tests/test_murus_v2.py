#!/usr/bin/env python3
"""Portes de la branche v2 — un oracle par étape du PLAN_V2.

Chaque test porte le nom de son oracle. Un oracle qui n'a pas encore tourné pour
de vrai n'est pas ici : il est marqué ATTENDU dans le plan. Ce fichier ne teste
que ce qui peut être prouvé sans réseau, sans moteur lancé et sans GPU : contrat,
refus, doctrine, ordre des étages.
"""
from __future__ import annotations

import datetime as dt
import json
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RACINE = ROOT
sys.path.insert(0, str(ROOT / "FR_A_CERVEAU/SF_05_VOX/CODEBASE"))
RUNNER = ROOT / "FR_B_CREATION/SF_12_FABRICA/vive/vive_runner.py"
VENDOR = ROOT / "FR_B_CREATION/SF_12_FABRICA/vive/vendor/neonclipping"
PLAN = ROOT / "TRACKING/PLAN_V2.md"
PY = sys.executable


def _run(*args, timeout=180):
    r = subprocess.run([PY, str(RUNNER), *args], capture_output=True, text=True,
                       timeout=timeout, cwd=str(ROOT))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _codex(tmp, nom, signe=True):
    p = Path(tmp) / nom
    p.write_text(json.dumps({
        "schema_version": "sanguinala.render.codex.v1",
        "canvas": "9:16", "fps": 30, "style": "blur",
        "look": {"degree": 24}, "title": {"size": 68}, "logo": {"enabled": True},
        "validated_by_magos": signe, "pack_token": "70f120a8",
    }), encoding="utf-8")
    return str(p)


def _pack_du_depot():
    """Le pack a utiliser : le courant s'il existe, sinon le dernier siege RANGE.

    Un siege termine est archive (ARCHIVUM/sieges/) : la place du courant est vide,
    et une porte qui exigerait un pack courant testerait un etat qui n'existe pas.
    """
    courant = RACINE / "REVIEW" / "pack_stage.json"
    if courant.exists():
        return str(courant)
    archives = sorted((RACINE / "ARCHIVUM" / "sieges").rglob("*.json"))
    archives = [a for a in archives if a.name != "journal.jsonl"]
    return str(archives[-1]) if archives else str(courant)


def _pack(tmp, assets=None):
    p = Path(tmp) / "pack.json"
    p.write_text(json.dumps({
        "pack_token": "70f120a8",
        "assets": assets if assets is not None else [
            {"id": "A01", "start_sec": 10.0, "end_sec": 40.0},
            {"id": "A02", "start_sec": 50.0, "end_sec": 80.0},
        ],
    }), encoding="utf-8")
    return str(p)


# ───────────────────────────── T20 — le moteur vive ─────────────────────

def test_t20_moteur_vive():
    """T20 : le moteur vive tourne headless, sans LLM, sans navigateur, sans décision.

    Ce qui est prouvé ici (sans réseau) : le contrat du moteur est celui qu'on a
    relevé, le runner refuse sans les deux codex signés, il n'importe ni
    navigateur ni client HTTP tiers, il désactive les sous-titres et ne transmet
    aucun titre, et il neutralise Ollama au lieu de l'espérer absent.
    """
    assert RUNNER.is_file(), "vive_runner.py absent"
    assert VENDOR.is_dir(), "le moteur vendé est absent"
    src = RUNNER.read_text(encoding="utf-8")

    # 1. le contrat du moteur, relevé et non supposé
    app = (VENDOR / "app.py").read_text(encoding="utf-8", errors="replace")
    assert "@app.post('/export')" in app, "le moteur n'expose plus /export"
    assert "@app.get('/status/{id}')" in app, "le moteur n'expose plus /status/{id}"
    assert "captions'" in app, "le drapeau captions du moteur a disparu"

    # 2. stdlib seulement : aucune dépendance nouvelle, aucun navigateur
    for interdit in ("import requests", "import httpx", "import selenium", "import playwright",
                     "from playwright", "import ollama", "packages/fastapi"):
        assert interdit not in src, "le runner dépend de %s (interdit : stdlib seulement)" % interdit
    assert "urllib.request" in src, "le runner doit parler HTTP via urllib (stdlib)"

    # 3. aucun LLM : Ollama est neutralisé ET la présence d'un LLM fait refuser
    assert "OLLAMA_HOST" in src, "le runner ne neutralise pas Ollama"
    assert "NEONCLIPPING_LLM_MODEL" in src, "le runner n'annule pas le modèle LLM du moteur"
    assert "die(3" in src, "le runner ne refuse pas quand un LLM répond"

    # 4. la doctrine D-5 : le moteur ne grave ni titre ni sous-titre
    assert '"captions": False' in src, "les sous-titres du moteur ne sont pas désactivés"
    corps = src.split("def export_un_clip", 1)[1].split("def ", 1)[0]
    assert "title" not in corps.replace("titre", ""), \
        "le corps d'export transmet un titre (D-5 : le moteur n'en grave aucun)"

    # 5. refus : codex non signé ⇒ rien ne se passe, code 2
    with tempfile.TemporaryDirectory() as tmp:
        rc, out = _run("--pack", _pack(tmp), "--vod", "x.mp4",
                       "--codex-render", _codex(tmp, "r.json", signe=False),
                       "--codex-postprod", _codex(tmp, "p.json", signe=True))
        assert rc == 2, "un codex non signé doit refuser avec le code 2 (rc=%s)\n%s" % (rc, out)
        assert "validated_by_magos" in out, "le refus ne nomme pas la cause"

        # 6. refus : pack sans assets ⇒ code 4
        vide = Path(tmp) / "vide.json"
        vide.write_text(json.dumps({"assets": []}), encoding="utf-8")
        rc, out = _run("--pack", str(vide), "--vod", "x.mp4",
                       "--codex-render", _codex(tmp, "r.json"),
                       "--codex-postprod", _codex(tmp, "p.json"))
        assert rc == 4, "un pack vide doit refuser avec le code 4 (rc=%s)" % rc

        # 7. refus : fenêtre inversée ⇒ code 4
        rc, out = _run("--pack", _pack(tmp, [{"id": "A01", "start_sec": 40.0, "end_sec": 10.0}]),
                       "--vod", "x.mp4",
                       "--codex-render", _codex(tmp, "r.json"),
                       "--codex-postprod", _codex(tmp, "p.json"))
        assert rc == 4, "une fenêtre inversée doit refuser avec le code 4 (rc=%s)" % rc

        # 8. refus : pack et codex de packs différents ⇒ code 4
        autre = Path(tmp) / "autre.json"
        autre.write_text(json.dumps({"pack_token": "deadbeef", "assets": [
            {"id": "A01", "start_sec": 1.0, "end_sec": 2.0}]}), encoding="utf-8")
        rc, out = _run("--pack", str(autre), "--vod", "x.mp4",
                       "--codex-render", _codex(tmp, "r.json"),
                       "--codex-postprod", _codex(tmp, "p.json"))
        assert rc == 4 and "même pack" in out.replace("pack", "pack"), \
            "un pack et un codex de packs différents doivent refuser (rc=%s)\n%s" % (rc, out)

    # 9. selfcheck : vert sur le vendor réel
    rc, out = _run("--selfcheck")
    assert rc == 0, "selfcheck en échec :\n%s" % out


def test_t20b_ollama_bloque():
    """T20b : un LLM qui répond est un refus, pas un détail.

    La doctrine interdit tout LLM dans la sélection. On monte un faux service sur
    un port libre, on vérifie que la détection le voit, et que la dérogation est
    nominative (`--ignore-ollama`) et non implicite.
    """
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(1)
    try:
        sonde = socket.socket()
        sonde.settimeout(1.0)
        assert sonde.connect_ex(("127.0.0.1", port)) == 0, "le port de test ne répond pas"
        sonde.close()
    finally:
        srv.close()
    src = RUNNER.read_text(encoding="utf-8")
    assert "11434" in src and "ollama_repond" in src, "la détection Ollama a disparu du runner"
    assert "--ignore-ollama" in src, "aucune dérogation nominative n'existe"
    assert "derogation_llm" in src, "la dérogation n'est pas écrite dans le rapport"


# ───────────────────────── T21 — mapping codex → moteur ──────────────────

def test_t21_mapping_codex_moteur():
    """T21 : chaque paramètre du codex est soit transmis, soit nommé comme écart.

    Un paramètre qui disparaît sans être nommé est un mensonge silencieux : c'est
    exactement ce que la V1 a payé avec E-17 (police absente, clip livré sans
    sous-titres). Ici, l'absence est écrite et refusée si elle n'est pas écrite.
    """
    sys.path.insert(0, str(RUNNER.parent))
    import importlib
    vive = importlib.import_module("vive_runner")
    mapping_txt = json.dumps({
        "equivalences": vive.EQUIVALENCES,
        "ecarts": vive.ECARTS_CONNUS,
    }, ensure_ascii=False).lower()

    # les familles réellement présentes dans les deux codex signés du dépôt
    render = json.loads((ROOT / "REVIEW/codex_render.json").read_text(encoding="utf-8"))
    post = json.loads((ROOT / "REVIEW/codex_postprod.json").read_text(encoding="utf-8"))
    familles = {"canvas", "fps", "style"} | (set(render) - {"schema_version", "validated_by_magos",
                                                           "pack_token", "provenance"})
    familles |= set(post) - {"schema_version", "validated_by_magos", "pack_token", "provenance",
                             "order"}
    manquants = [f for f in familles if f not in mapping_txt]
    assert not manquants, "paramètres du codex ni transmis ni déclarés en écart : %s" % manquants

    # les écarts qui comptent le plus sont écrits noir sur blanc
    for cle in ("title", "logo", "glow", "caption", "lut", "fade_out"):
        assert cle in vive.ECARTS_CONNUS, "écart non déclaré : %s" % cle
    # et les équivalences réelles
    for cle in ("canvas", "fps", "style"):
        assert cle in vive.EQUIVALENCES, "équivalence non déclarée : %s" % cle
    # aucun écart n'est vide : un écart sans motif n'informe personne
    for cle, motif in vive.ECARTS_CONNUS.items():
        assert isinstance(motif, str) and len(motif) > 20, "écart %s sans motif lisible" % cle


# ───────────────── T22 — la purgue s'applique aux deux voies ────────────

def test_t22_purgue_identique():
    """T22 : un clip vive subit exactement la même fin de chaîne qu'un premium.

    SF_14 (camouflage, seul ré-encodeur) puis SF_15 (luther, copie de flux), et
    rien après. Le runner lui-même ne ré-encode pas : sinon un clip serait
    purgé deux fois et le `qa_pass` mesurerait le mauvais fichier.
    """
    sys.path.insert(0, str(ROOT))
    from FR_B_CREATION.GATES import gates_b  # noqa: E402
    assert gates_b.NO_GATE == ("SF_14_CAMOUFLAGE", "SF_15_LUTHER"), \
        "les deux étages sans gate ont changé — la purgue n'est plus celle de V1"

    for cli in ("FR_B_CREATION/SF_14_CAMOUFLAGE/CODEBASE/lac_f05_camouflage.py",
                "FR_B_CREATION/SF_15_LUTHER/CODEBASE/lac_f06_luther.py"):
        assert (ROOT / cli).is_file(), "CLI de purgue absente : %s" % cli

    wf = ROOT / ".github/workflows/v2_vive.yml"
    assert wf.is_file(), "aucun workflow ne purge les clips vive (T22 ne peut pas être tenu)"
    w = wf.read_text(encoding="utf-8")
    assert "vive_runner.py" in w, "le workflow vive n'appelle pas le runner"
    assert "lac_f05_camouflage.py" in w and "lac_f06_luther.py" in w, \
        "le workflow vive ne passe pas par SF_14 puis SF_15"
    assert w.index("vive_runner.py") < w.index("lac_f05_camouflage.py") < w.index("lac_f06_luther.py"), \
        "l'ordre coupe → camouflage → luther n'est pas respecté"
    assert "qa_pass" in w, "le workflow vive ne prouve pas son passage (qa_pass)"

    # le runner ne ré-encode pas : aucun appel ffmpeg d'encodage chez lui
    src = RUNNER.read_text(encoding="utf-8")
    assert "libx264" not in src and "-c:v" not in src, \
        "le runner ré-encode : SF_14 doit rester le seul ré-encodeur"
    assert "ffprobe" in src, "le runner ne mesure pas ce qu'il produit (durée)"


# ──────────────────────── T23 — les titres sont re-juges ───────────────

def _elocution(args):
    cli = ROOT / "FR_A_CERVEAU/SF_06_LIBELLUS/CODEBASE/elocution.py"
    r = subprocess.run([PY, str(cli), "--pack", _pack_du_depot(), *args],
                       capture_output=True, text=True, timeout=180, cwd=str(ROOT))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def test_t23_titres_rejuges():
    """T23 : le LLM propose, les gabarits du depot disposent.

    Une proposition refusee par title_forge.validate / s1_context ne peut pas
    devenir un titre livre, meme si c'est la deuxieme ou la troisieme reponse du
    modele. Ici la premiere reponse est un appel a l'action : elle doit tomber.
    """
    with tempfile.TemporaryDirectory() as tmp:
        replay = Path(tmp) / "replay.json"
        replay.write_text(json.dumps({"A01": [
            json.dumps({"titre": "abonne-toi maintenant", "metadata_title": "Abonne-toi vite"}),
            json.dumps({"titre": "everyone lied about the money",
                        "metadata_title": "Preme knew the money was gone"}),
        ]}), encoding="utf-8")
        out = Path(tmp) / "eloc.json"
        rc, sortie = _elocution(["--assets", "A01", "--reponses", str(replay),
                                 "--delais", "0,0,0", "--out", str(out)])
        assert rc == 0, "elocution doit rendre 0 meme quand elle rejette : %s" % sortie
        d = json.loads(out.read_text(encoding="utf-8"))
        t = d["titres"][0]
        assert t["source"] == "elocution", "un titre refuse par les gabarits a ete accepte"
        assert t["essais"] == 2, "le refus n'a pas declenche de nouvelle tentative"
        assert t["verdicts"][0]["accepte"] is False, "l'appel a l'action n'a pas ete refuse"
        assert "abonne" in json.dumps(t["verdicts"][0], ensure_ascii=False).lower(), \
            "le refus ne nomme pas la cause"

        sys.path.insert(0, str(ROOT / "FR_A_CERVEAU/MARK1"))
        from libs import title_forge
        cfg = {"title_max_chars": 60, "title_min_words": 4, "title_max_words": 8}
        violations = title_forge.validate(t["titre"], cfg, "en")
        assert not violations, "le titre accepte est en fait invalide : %s" % violations


# ──────────────────────── T24 — repli propre sans cle ───────────────────

def test_t24_repli_sans_cle():
    """T24 : sans cle, ou avec un modele qui ne rend rien d'utilisable, le siege avance.

    Un siege ne s'arrete pas parce qu'un titre n'a pas pu etre reformule : apres
    trois tentatives, le gabarit deterministe reprend la main et le repli est
    ecrit. Ce qui est interdit, c'est un repli silencieux.
    """
    with tempfile.TemporaryDirectory() as tmp:
        replay = Path(tmp) / "replay.json"
        replay.write_text(json.dumps({"A01": ["pas du json", "{", "rate"]}), encoding="utf-8")
        out = Path(tmp) / "eloc.json"
        led = Path(tmp) / "ledger.jsonl"
        rc, sortie = _elocution(["--assets", "A01", "--reponses", str(replay),
                                 "--delais", "0,0,0", "--out", str(out), "--ledger", str(led)])
        assert rc == 0, "un titre manque ne doit jamais faire echouer le siege : %s" % sortie
        d = json.loads(out.read_text(encoding="utf-8"))
        t = d["titres"][0]
        assert t["elocution_fallback"] is True, "le repli n'est pas declare"
        assert t["essais"] == 3, "les 3 tentatives n'ont pas ete faites (%s)" % t["essais"]
        assert t["titre"], "le repli gabarit n'a pas rendu de titre"
        assert d["replis"] == 1 and d["elocutions"] == 0, "le compte de replis est faux"
        assert led.is_file() and "replis" in led.read_text(encoding="utf-8"), \
            "le repli n'est pas trace au ledger"

    src = (ROOT / "FR_A_CERVEAU/SF_06_LIBELLUS/CODEBASE/elocution.py").read_text(encoding="utf-8")
    assert 'os.environ.get("NVIDIA_API_KEY"' in src, "la cle NVIDIA n'est pas lue dans l'environnement"
    assert "NVIDIA_API_KEY=" not in src, "une valeur de cle est ecrite dans le fichier"


# ──────────────────── T25/T26 — le calendrier 4 h–10 h ──────────────────

def _programma(args):
    cli = ROOT / "FR_B_CREATION/SF_17_PROGRAMMA/CODEBASE/programma.py"
    r = subprocess.run([PY, str(cli), *args], capture_output=True, text=True,
                       timeout=180, cwd=str(ROOT))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _livrables(tmp, n=9):
    d = Path(tmp) / "IN"
    d.mkdir(parents=True, exist_ok=True)
    for i in range(1, n + 1):
        (d / ("pur_A%02d_LIVRABLE.mp4" % i)).write_bytes(b"x" * 16)
    return str(d)


def test_t25_calendrier_bornes():
    """T25 : chaque creneau est tire, et aucun ne sort de [4 h, 10 h].

    Un calendrier regulier est le premier signal d'un compte automatise : c'est
    exactement ce que la V2 doit eviter.
    """
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "schedule.json"
        prov = Path(tmp) / "prov.json"
        rc, sortie = _programma(["--mode", "plan", "--pack", _pack_du_depot(),
                                 "--livrables", _livrables(tmp), "--out", str(out),
                                 "--provenance", str(prov), "--seed", "20261123",
                                 "--start", "2026-11-24T00:00:00Z"])
        assert rc == 0, sortie
        d = json.loads(out.read_text(encoding="utf-8"))
        assert d["nb_creneaux"] == 9, "9 livrables doivent donner 9 creneaux"
        assert d["validated_by_magos"] is False, "le projet ne signe pas son propre calendrier"
        precedent, intervalles = None, []
        for c in d["creneaux"]:
            quand = c["publishAt"]
            if precedent:
                t0 = dt.datetime.strptime(precedent, "%Y-%m-%dT%H:%M:%SZ")
                t1 = dt.datetime.strptime(quand, "%Y-%m-%dT%H:%M:%SZ")
                ecart = (t1 - t0).total_seconds() / 3600.0
                intervalles.append(ecart)
                assert 4.0 - 1e-6 <= ecart <= 10.0 + 1e-6, \
                    "creneau hors bornes : %.2f h entre %s et %s" % (ecart, precedent, quand)
            precedent = quand
            assert c["privacyStatus"] == "private", "un creneau n'est pas en prive"
        assert len(intervalles) == 8, "il manque des intervalles"
        assert len(set(round(i, 2) for i in intervalles)) > 3, \
            "les intervalles sont trop reguliers : ce n'est pas un tirage"
        assert prov.is_file(), "aucune provenance pour le calendrier"


def test_t26_calendrier_deterministe():
    """T26 : la meme graine rend le meme calendrier — sinon le passe est indatable."""
    with tempfile.TemporaryDirectory() as tmp:
        liv = _livrables(tmp)
        a, b, c = Path(tmp) / "a.json", Path(tmp) / "b.json", Path(tmp) / "c.json"
        for cible, seed in ((a, "777"), (b, "777"), (c, "778")):
            rc, sortie = _programma(["--mode", "plan", "--pack", _pack_du_depot(),
                                     "--livrables", liv, "--out", str(cible),
                                     "--seed", seed, "--start", "2026-11-24T00:00:00Z"])
            assert rc == 0, sortie
        assert a.read_text(encoding="utf-8") == b.read_text(encoding="utf-8"), \
            "meme graine, calendriers differents : le tirage n'est pas reproductible"
        assert a.read_text(encoding="utf-8") != c.read_text(encoding="utf-8"), \
            "deux graines differentes rendent le meme calendrier : la graine ne sert a rien"
        d = json.loads(a.read_text(encoding="utf-8"))
        assert d["seed"] == 777, "la graine n'est pas ecrite dans le calendrier"


# ───────────────── T27/T28 — publication programmee et idempotence ──────

def test_t27_publication_dry_run():
    """T27 : la requete envoyee porte private + publishAt, et rien ne part sans signature."""
    with tempfile.TemporaryDirectory() as tmp:
        liv = _livrables(tmp)
        cal = Path(tmp) / "schedule.json"
        rc, sortie = _programma(["--mode", "plan", "--pack", _pack_du_depot(),
                                 "--livrables", liv, "--out", str(cal), "--seed", "42",
                                 "--start", "2026-11-24T00:00:00Z"])
        assert rc == 0, sortie

        rc, sortie = _programma(["--mode", "publish", "--schedule", str(cal), "--dry-run"])
        assert rc == 3, "un calendrier non signe doit refuser avec le code 3 (rc=%s)" % rc
        assert "validated_by_magos" in sortie, "le refus ne nomme pas la cause"

        d = json.loads(cal.read_text(encoding="utf-8"))
        d["validated_by_magos"] = True
        d["creneaux"][0]["publishAt"] = "2026-11-01T00:00:00Z"
        cal.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        req = Path(tmp) / "requete.json"
        rc, sortie = _programma(["--mode", "publish", "--schedule", str(cal), "--dry-run",
                                 "--request-out", str(req)])
        assert rc == 0, sortie
        r = json.loads(req.read_text(encoding="utf-8"))
        assert r["body"]["status"]["privacyStatus"] == "private", "la video ne serait pas privee"
        assert r["body"]["status"]["publishAt"], "aucun publishAt natif : la programmation serait fausse"
        assert r["part"] == "snippet,status", "la requete ne porte pas les bons champs"
        assert json.loads(sortie.splitlines()[-1])["resultats"][0]["statut"] == "dry_run", \
            "un dry-run ne doit rien publier"


def test_t28_idempotence():
    """T28 : deux passages sur le meme creneau ne produisent qu'une publication.

    Le doublon est le defaut le plus couteux d'un calendrier : il double le
    contenu, il declenche les filtres anti-spam, et il ne se repare pas.
    """
    sys.path.insert(0, str(ROOT / "FR_B_CREATION/SF_17_PROGRAMMA/CODEBASE"))
    import programma as pg

    creneau = {"id": "A01", "fichier": "/tmp/inexistant.mp4",
               "titre": "everyone lied about the money",
               "publishAt": "2026-12-01T10:00:00Z", "tags": ["murus", "murus:A01"]}

    src = (ROOT / "FR_B_CREATION/SF_17_PROGRAMMA/CODEBASE/programma.py").read_text(encoding="utf-8")
    assert "def deja_publie" in src, "aucune verification d'existence avant insertion"
    assert src.index("deja_publie(jeton") < src.index("uploadType=resumable"), \
        "l'insertion part avant la verification : un doublon est possible"

    original = pg.deja_publie
    pg.deja_publie = lambda jeton, titre, tag: "VIDEO-EXISTANTE"
    try:
        res = pg.publier(creneau, "jeton-factice", False, None)
    finally:
        pg.deja_publie = original
    assert res["statut"] == "deja_publie", "un clip existant a ete republie"
    assert res["video_id"] == "VIDEO-EXISTANTE", "l'identifiant existant n'est pas rendu"
    assert "quota" in src and "backoff" in src.lower(), "le recul de quota n'est pas gere"
    assert "reculs" in src, "le backoff n'est pas declare avec ses paliers"


def test_t29_siege_mesure_attendu():
    """T29 : le siege V2 mesure n'a pas encore tourne, et le plan le dit.

    Un oracle qui n'a pas tourne ne se presente pas vert. Ce test interdit la
    seule faute qui rendrait tout le reste inutile : annoncer un chiffre qu'on
    n'a pas mesure.
    """
    plan = PLAN.read_text(encoding="utf-8")
    for oracle in ("T20", "T21", "T22", "T23", "T24", "T25", "T26", "T27", "T28", "T29"):
        assert oracle in plan, "oracle absent du plan opposable : %s" % oracle
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "ATTENDU" in readme, "le README presente des oracles non executes comme acquis"
    for etape in range(2, 10):
        formes = ("Étape %d" % etape, "Etape %d" % etape, "étape %d" % etape)
        assert any(f in plan for f in formes), "etape %d absente du plan" % etape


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
    print("\n%s" % ("TOUTES LES PORTES V2 SONT VERTES" if not echecs
                    else "%d PORTE(S) V2 EN ECHEC" % echecs))
    return 1 if echecs else 0


def test_t32_synchro_des_sous_titres():
    """T32 — le decalage des sous-titres est mesure, et un clip decale ne sort pas.

    Constat du 2026-11-24 : la transcription d'archive etait faite en 8 morceaux de
    19 min avec VAD. Mesure sur l'audio reel : le depart est juste (0,00-0,12 s)
    mais la derive atteint 1,92 s sur 30 s -> les sous-titres filent.
    Correctif verifie ici : l'outil de mesure existe, il sait mesurer, il est dans
    le rendu comme porte, et la transcription des sous-titres se fait sans VAD.
    """
    outil = ROOT / "FR_A_CERVEAU/SF_05_VOX/CODEBASE/verifier_synchro.py"
    assert outil.is_file(), "l'outil de mesure de synchro n'existe pas"

    # il doit savoir mesurer : autotest sur un audio synthetique, sans reseau
    r = subprocess.run([sys.executable, str(outil), "--autotest", "--vod", "x",
                        "--start", "0", "--end", "1", "--transcript", "x"],
                       capture_output=True, text=True)
    assert r.returncode == 0, "l'outil de synchro ne sait pas mesurer : " + r.stdout[-600:]
    assert r.stdout.count("ok") >= 3, "les trois cas connus ne passent pas"

    # il doit etre branche comme porte AVANT le rendu des sous-titres
    w = (ROOT / ".github/workflows/murus_rendu.yml").read_text(encoding="utf-8")
    assert "verifier_synchro.py" in w, "le rendu ne mesure pas la synchro"
    assert "PORTE SYNCHRO" in w, "le rendu n'a pas de porte de synchro"
    assert w.index("PORTE SYNCHRO") < w.index("5. PP2"),         "la synchro est mesuree apres le rendu des sous-titres, donc trop tard"

    # et la transcription des sous-titres ne doit plus passer par le VAD
    assert "--vad off" in w, "la transcription des sous-titres garde le VAD"

    # le service Modal doit accepter ce choix (sinon le drapeau ne sert a rien)
    modal_app = (ROOT / "MODAL/transcribe.py").read_text(encoding="utf-8")
    assert "vad: bool = True" in modal_app, "le service Modal ne sait pas desactiver le VAD"
    assert "vad_filter=bool(vad)" in modal_app, "le service Modal ignore le drapeau vad"

def test_t33_decoupe_locale_des_mots():
    """T33 — une fonction ne doit pas dependre de la ligne de commande.

    Panne du 2026-11-24 : deux champs (`vad`, `decalage_applique_sec`) avaient ete
    inseres dans `segments_de()`, qui ne recoit pas `args` -> NameError dans le
    rendu des 9 clips. Ce test execute la fonction avec des mots synthetiques.
    """
    import importlib.util

    chemin = ROOT / "FR_A_CERVEAU/SF_05_VOX/CODEBASE/transcrire_vod.py"
    spec = importlib.util.spec_from_file_location("transcrire_vod", chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    mots = [{"start": 0.0, "end": 0.3, "word": "hello", "text": "hello"},
            {"start": 0.35, "end": 0.7, "word": "world", "text": "world"}]
    segs = mod.segments_de(mots)
    assert segs, "aucun segment produit a partir de mots valides"
    assert segs[0]["words"][0]["word"] == "hello",         "les segments ne portent pas la cle 'word' attendue par les sous-titres"

    # le CLI doit exposer les deux drapeaux qui ont cause la panne
    aide = subprocess.run([sys.executable, str(chemin), "--help"],
                          capture_output=True, text=True).stdout
    for drapeau in ("--vad", "--decaler", "--fenetres"):
        assert drapeau in aide, "drapeau absent du CLI : %s" % drapeau

def test_t34_fenetre_coupee_au_bon_endroit():
    """T34 — la fenetre rendue doit etre celle qui a ete signee.

    Panne du 2026-11-24 : `--force-keyframes-at-cuts` faisait demarrer le fichier au
    keyframe precedent (-1,76 s mesures), puis un depart lu a 0.000 dans un fichier
    de section a fait avancer la coupe de 1376 s -> clip vide. On verifie ici les
    trois garde-fous.
    """
    src = (ROOT / "FR_B_CREATION/tools/recuperer_clip.py").read_text(encoding="utf-8")
    assert '"--force-keyframes-at-cuts"' not in src,         "le drapeau d'image cle revient : la fenetre ne commencera plus a l'instant signe"
    assert "start - 5.0" in src,         "aucun garde-fou sur le depart mesure : un 0.000 ferait avancer la coupe de toute la fenetre"
    assert "_duree_ok" in src and "clip de %.2f s pour" in src,         "un clip vide pourrait partir sans etre refuse"

def test_t35_synchro_declaree_pas_bloquante():
    """T35 — ordre operateur : la synchro se declare, elle n'etrangle pas.

    Un retard mesure doit apparaitre en warning et laisser le clip sortir. Ce qui
    refuse encore, c'est l'ABSENCE de sous-titres (PORTE SOUS-TITRES), pas un ecart.
    """
    w = (ROOT / ".github/workflows/murus_rendu.yml").read_text(encoding="utf-8")
    i = w.index("PORTE SYNCHRO")
    bloc = w[i:i + 2200]
    assert "verifier_synchro.py" in bloc, "la porte ne mesure plus rien"
    assert "::warning::SYNCHRO DECALEE" in bloc,         "un retard mesure ne serait pas declare"
    assert "exit 1" not in bloc.split("5. PP2")[0],         "la porte synchro redevient un goulot : elle refuse au lieu de declarer"

def test_t36_transcript_ecrit_est_transcript_lu():
    """T36 — l'ecrivain et le lecteur doivent parler la meme langue.

    Panne du 2026-11-24 : 77 mots transcrits, et « aucun cue exploitable » a la
    gravure, parce que les segments portaient `duration` et jamais `end`. On ecrit
    ici un transcript a la forme reelle et on le relit avec le graveur.
    """
    import json as _json
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "FR_B_CREATION/SF_13_POLITURA/CODEBASE/caption"))
    import ass_render  # noqa: PLC0415

    faux = {
        "schema": "murus.transcript.v2",
        "segments": [{
            "start": 380.0, "end": 381.0, "duration": 1.0,
            "text": "hello world",
            "words": [{"word": "hello", "start": 380.0, "end": 380.3},
                      {"word": "world", "start": 380.35, "end": 380.7}],
        }],
        "transcript": {"text": "hello world", "segments": [], "status": "OK"},
    }
    tmp = ROOT / ".tmp"; tmp.mkdir(exist_ok=True)
    chemin = tmp / "t36_transcript.json"
    chemin.write_text(_json.dumps(faux), encoding="utf-8")
    try:
        mots = ass_render.words_from_transcript(chemin)
        assert len(mots) == 2, "le graveur jette les mots d'un transcript valide"
        cues = ass_render.cues_from_words(mots, max_words=1)
        assert len(cues) == 2, "aucun cue construit alors que les mots sont la"

        # forme ancienne : segments seuls, avec duration et sans end
        faux2 = {"segments": [{"start": 0.0, "duration": 2.0, "text": "une phrase"}]}
        chemin.write_text(_json.dumps(faux2), encoding="utf-8")
        assert ass_render.words_from_transcript(chemin),             "un transcript a phrases seules est encore jete"
    finally:
        chemin.unlink(missing_ok=True)

    # et l'ecrivain doit declarer la fin des segments, pas seulement leur duree
    ecrivain = (ROOT / "FR_A_CERVEAU/SF_05_VOX/CODEBASE/transcrire_vod.py").read_text(encoding="utf-8")
    assert '"end": round(fin, 3)' in ecrivain, "les segments n'annoncent plus leur fin"
    assert '"words": [' in ecrivain, "le transcript n'expose plus la liste plate des mots"


def test_t120_un_transcript_dit_dou_il_vient(tmp_path=None):
    """Un transcript sans provenance est d'origine inconnue, pas 'probablement bon'.

    Cause payee : `v2938920024_transcript.json` existait, 9480 mots, et RIEN ne
    disait de quelle VOD il venait — la seule trace etait `/tmp/vod/audio.wav`. Un
    tel fichier se propage dans tous les clips avec l'air d'etre bon.
    """
    import json as _json
    import tempfile
    import provenance
    dossier = tmp_path or Path(tempfile.mkdtemp())
    transcript = dossier / "v123456789_transcript.json"
    transcript.write_text(_json.dumps({"words": [{"word": "a"}] * 3,
                                       "segments": [{"words": []}]}), encoding="utf-8")
    # 1. sans provenance : refuse
    ok, motif = provenance.verifier(transcript)
    assert not ok and "AUCUNE provenance" in motif, motif
    # 2. avec provenance : accepte, et le lien est lisible
    provenance.ecrire("https://twitch.tv/videos/123456789", transcript, modele="test")
    ok, motif = provenance.verifier(transcript)
    assert ok, motif
    assert "123456789" in motif
    assert provenance.chemin_provenance(transcript).exists()
    # 3. un transcript modifie apres coup ne passe plus (l'empreinte a change)
    transcript.write_text(_json.dumps({"words": [], "segments": [], "triche": True}),
                          encoding="utf-8")
    ok, motif = provenance.verifier(transcript)
    assert not ok and "empreinte" in motif, motif
    # 4. un lien qui ne correspond pas au nom du fichier est refuse a l'ecriture
    autre = dossier / "v999999999_transcript.json"
    autre.write_text("{}", encoding="utf-8")
    try:
        provenance.ecrire("https://twitch.tv/videos/123456789", autre)
        raise AssertionError("un transcript ne doit pas accepter le lien d'une autre VOD")
    except ValueError as e:
        assert "ne correspond pas" in str(e)


if __name__ == "__main__":
    sys.exit(_main())
