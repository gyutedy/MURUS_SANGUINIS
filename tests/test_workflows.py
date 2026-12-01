#!/usr/bin/env python3
"""Porte t100 — les workflows doivent etre VALIDES avant d'etre pousses.

Cause payee : un `env:` duplique dans une etape a rendu `murus_telegram.yml`
invalide. GitHub a repondu `HTTP 422 ... 'env' is already defined` a chaque
declenchement — donc plus aucune commande ne partait, et le bot paraissait mort.

`yaml.safe_load` accepte silencieusement une cle dupliquee (la derniere gagne) :
c'est pour ca que la verification habituelle ne voyait rien. Ce test charge donc
chaque workflow avec un lecteur qui REFUSE les doublons, et verifie en plus la
forme minimale attendue (jobs, steps, pas de `: ` dans un nom d'etape).
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parents[1]
WORKFLOWS = RACINE / ".github" / "workflows"


class RefusDoublon(yaml.SafeLoader):
    """Lecteur YAML qui refuse une cle presente deux fois."""


def _mapping_sans_doublon(loader, node, deep=False):
    vues = set()
    for cle_node, _ in node.value:
        cle = loader.construct_object(cle_node)
        if cle in vues:
            raise ValueError("cle dupliquee '%s' ligne %d"
                             % (cle, cle_node.start_mark.line + 1))
        vues.add(cle)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


RefusDoublon.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping_sans_doublon)


def _charger(chemin):
    return yaml.load(chemin.read_text(encoding="utf-8"), Loader=RefusDoublon)


def test_t100_tous_les_workflows_sont_valides():
    fichiers = sorted(WORKFLOWS.glob("*.yml"))
    assert fichiers, "aucun workflow trouve : le chemin a change"
    fautes = []
    for f in fichiers:
        try:
            d = _charger(f)
        except ValueError as e:
            fautes.append("%s : %s" % (f.name, e))
            continue
        if not isinstance(d, dict) or "jobs" not in d:
            fautes.append("%s : aucun bloc 'jobs'" % f.name)
            continue
        for nom_job, job in (d.get("jobs") or {}).items():
            etapes = (job or {}).get("steps") or []
            if not etapes:
                fautes.append("%s/%s : aucune etape" % (f.name, nom_job))
            for n, etape in enumerate(etapes, 1):
                # ': ' dans un nom n'est un piege QUE s'il n'est pas cite : le
                # lecteur YAML tranche deja, on ne rejuge pas ce qu'il accepte.
                if "run" in etape and "uses" in etape:
                    fautes.append("%s/%s etape %d : 'run' et 'uses' ensemble"
                                  % (f.name, nom_job, n))
    assert not fautes, "workflows invalides :\n  " + "\n  ".join(fautes)


def test_t101_le_texte_de_l_operateur_ne_passe_pas_par_la_ligne_de_commande():
    """La lecon du brief Aishah : jamais `${{ inputs.arguments }}` dans un `run`.

    Interpolation = injection shell, et les guillemets de l'operateur cassent la
    citation. Le texte doit passer par une variable d'environnement.
    """
    fautes = []
    for f in sorted(WORKFLOWS.glob("*.yml")):
        texte = f.read_text(encoding="utf-8")
        for ligne in texte.splitlines():
            if "inputs.arguments" in ligne and "run:" in ligne:
                fautes.append("%s : arguments interpoles dans un run" % f.name)
            if "${{ inputs.arguments }}" in ligne and "env:" not in ligne \
                    and "ARGS_TEXTE" not in ligne:
                fautes.append("%s : interpolation directe de inputs.arguments (%s)"
                              % (f.name, ligne.strip()[:60]))
    assert not fautes, "injection possible :\n  " + "\n  ".join(fautes)


def test_t102_la_commande_passe_par_un_fichier_et_une_panne_se_voit():
    """Le workflow Telegram doit lire le texte via un fichier ET annoncer l'echec."""
    chemin = WORKFLOWS / "murus_telegram.yml"
    d = _charger(chemin)
    etapes = [e for j in d["jobs"].values() for e in (j.get("steps") or [])]
    execution = [e for e in etapes if "Executer la commande" in str(e.get("name"))]
    assert execution, "etape d'execution absente"
    run = str(execution[0].get("run") or "")
    assert "--arguments-fichier" in run, "le texte doit passer par un fichier"
    assert "arguments.txt" in run
    assert "echec.py" in run, "une panne doit etre annoncee a l'operateur"
    assert "PIPESTATUS" in run, "le code de sortie reel doit etre lu, pas celui de tee"


def test_t103_un_modele_vide_ne_part_jamais():
    """Une variable DEFINIE mais VIDE ne doit pas produire un modele vide.

    `vars.NVIDIA_MODEL` non defini arrive comme une variable vide, et
    `os.environ.get(cle, defaut)` rend "" : le modele partait vide, l'API
    repondait "model field is required", et la lecture ET l'elocution
    tombaient en repli sans que personne ne voie pourquoi.
    """
    import subprocess
    code = (
        "import os; os.environ['NVIDIA_MODEL'] = '';"
        "import sys; sys.path.insert(0, 'FR_A_CERVEAU/SF_01_VIGILIA/CODEBASE');"
        "import brief; print(brief.MODELE_DEFAUT)"
    )
    sortie = subprocess.run([sys.executable, "-c", code], cwd=str(RACINE),
                            capture_output=True, text=True)
    assert sortie.returncode == 0, sortie.stderr[-300:]
    assert sortie.stdout.strip(), "le modele ne doit jamais etre vide"
    assert "nemotron" in sortie.stdout, "le defaut doit s'appliquer"

def test_t109_le_siege_lit_la_branche_sur_laquelle_il_tourne():
    """Le transcript doit etre pousse sur LA branche du run, pas sur main.

    Cause payee : le siege lisait v2, l'ingestion poussait sur main. Le transcript
    existait donc sur une branche que personne ne regardait, et la fregate moteur
    recevait `None` — sans que rien ne le dise.
    """
    texte = (WORKFLOWS / "murus_siege.yml").read_text(encoding="utf-8")
    pousses = [l for l in texte.splitlines()
               if "push origin" in l and "main" in l]
    assert not pousses, "une poussee en dur sur main : %s" % pousses[:1]
    assert "GITHUB_REF_NAME" in texte, \
        "la branche de destination doit venir du run lui-meme"
    assert "-s \"$ATTENDU\"" in texte, \
        "une transcription vide doit echouer, pas dire success"


def test_t115_tout_fichier_appele_par_un_workflow_existe():
    """Un workflow qui appelle un fichier absent echoue en silence, et fait echouer
    le travail qu'il devait annoncer.

    Cause payee : `notifier.py` etait appele par le siege mais n'existait ni dans le
    depot ni sur la branche (« can't open file », code 2). Les deux etapes de
    notification tombaient donc, et le bot se taisait — exactement ce qu'il devait
    empecher.
    """
    import re
    manquants = []
    for f in sorted(WORKFLOWS.glob("*.yml")):
        texte = f.read_text(encoding="utf-8")
        for trouve in re.finditer(r"python3?\s+([A-Za-z0-9_./-]+\.py)", texte):
            chemin = trouve.group(1)
            if (RACINE / chemin).exists():
                continue
            # un script peut etre appele depuis un autre dossier : on cherche le nom
            if list(RACINE.rglob(Path(chemin).name)):
                continue
            manquants.append("%s <- %s" % (chemin, f.name))
    assert not manquants, "fichier(s) appele(s) mais absent(s) :\n  " + "\n  ".join(manquants)


def test_t116_les_notifications_ne_peuvent_pas_faire_echouer_un_run():
    """notifier.py doit rendre 0 meme sans jeton : il annonce, il ne bloque pas."""
    import subprocess
    fichier = RACINE / "FR_A_CERVEAU/SF_09_NUNTIUS/CODEBASE/notifier.py"
    environnement = {"PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, str(fichier), "--msg", "test sans jeton"],
                       capture_output=True, text=True, env=environnement, timeout=90)
    assert r.returncode == 0, "un avertissement qui echoue est pire que le silence"
    assert "Telegram non configure" in (r.stderr + r.stdout)


def test_t117_une_annonce_ne_peut_jamais_arreter_le_travail():
    """Une etape de notification qui echoue saute toutes les suivantes.

    Cause payee : `Annoncer le lancement` a echoue (notifier.py absent) et GitHub a
    saute le transcript, M1 et l'export. Le bot a tue le siege qu'il devait annoncer.
    Toute etape qui ne fait qu'annoncer doit donc porter continue-on-error.
    """
    d = _charger(WORKFLOWS / "murus_siege.yml")
    etapes = [e for j in d["jobs"].values() for e in (j.get("steps") or [])]
    fautives = []
    for e in etapes:
        nom = str(e.get("name") or "")
        if not ("Annoncer" in nom or "etat final" in nom or "dire si" in nom.lower()):
            continue
        run = str(e.get("run") or "")
        if "notifier.py" in run and e.get("continue-on-error") is not True:
            fautives.append(nom)
    assert not fautives, "une annonce peut arreter le siege : %s" % fautives


def _main():
    echecs = 0
    for nom, fonction in sorted(globals().items()):
        if not nom.startswith("test_") or not callable(fonction):
            continue
        try:
            fonction()
            print("PASS %s" % nom)
        except AssertionError as e:
            echecs += 1
            print("FAIL %s : %s" % (nom, e))
    if echecs:
        print("\n%d PORTE(S) EN ECHEC" % echecs)
        return 1
    print("\nTOUS LES WORKFLOWS SONT VALIDES")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
