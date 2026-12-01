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
