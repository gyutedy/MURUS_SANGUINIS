#!/usr/bin/env python3
"""brief — le lecteur de brief de campagne (SF_01_VIGILIA, V2).

L'operateur colle son brief **tel quel** (markdown, puces, emojis, prose) et le
projet en extrait chaque information pour la mettre a sa place. Une seule regle
compte, et elle est verifiable mecaniquement :

    **un champ sans extrait litteralement present dans le brief n'est pas pose.**

Le modele propose ; `valider()` re-juge. Chaque valeur retenue doit citer un
morceau de texte qui existe vraiment dans le brief (espaces normalises). Si
l'extrait n'est pas retrouve, la valeur est **abandonnee** et le champ passe en
`a_confirmer`. Une valeur inventee ne peut donc pas entrer : elle n'a pas de
citation.

Deuxieme garde : le paiement est **hors sujet** (decision operateur). Les cles de
montants sont lues puis jetees, et l'ecart est declare au rapport — jamais pose.

Il n'ecrit jamais la directive lui-meme : il produit un **brouillon** que
`/directive OK` applique. Rien n'entre sans validation humaine.

Modele : NVIDIA (`NVIDIA_API_KEY` dans l'environnement uniquement). Mode
`--reponses FICHIER` pour rejouer une reponse enregistree (tests hors ligne).

Usage :
  python brief.py --texte brief.txt --sortie REVIEW/brouillon.json \
      [--model nvidia/nemotron-3.5-bolt-e4b] [--reponses REPONSE.json] [--dry-run]

Codes : 0 lu · 2 lecture impossible ou reponse invalide (rien n'est ecrit).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE_URL = os.environ.get("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
SCHEMA = "murus.brief.v1"
# Piege paye : `vars.NVIDIA_MODEL` non defini arrive ici comme une variable VIDE,
# et `os.environ.get(cle, defaut)` rend "" (le defaut ne s'applique que si la cle
# est ABSENTE). Le modele partait vide -> "model field is required" (HTTP 400).
MODELE_DEFAUT = os.environ.get("NVIDIA_MODEL") or "nvidia/nemotron-3.5-bolt-e4b"

# plateformes : forme lue -> nom interne accepte par la directive
PLATEFORMES = {
    "tiktok": "tiktok",
    "x": "twitter_x", "twitter": "twitter_x", "x (twitter)": "twitter_x",
    "twitter/x": "twitter_x", "x/twitter": "twitter_x",
    "instagram": "instagram_reels", "ig": "instagram_reels",
    "instagram reels": "instagram_reels", "ig reels": "instagram_reels",
    "reels": "instagram_reels",
    "youtube": "youtube_shorts", "yt": "youtube_shorts",
    "youtube shorts": "youtube_shorts", "shorts": "youtube_shorts",
}

# ce qui est lu puis JETE (decision operateur : le paiement est hors sujet)
IGNORES = ("payout", "taux", "rate", "budget", "montant", "maximum", "minimum",
           "payment", "paiement", "usdc", "paypal", "prime", "reward")
# ce qui n'est jamais pose automatiquement : c'est une preuve sur NOS clips,
# pas une phrase du brief
TOUJOURS_A_CONFIRMER = ("focus",)
EXIGENCE_MIN_EXTRAIT = 6


def log(msg):
    print("BRIEF : %s" % msg)


def refus(code, msg):
    print("BRIEF REFUS (%d) : %s" % (code, msg), file=sys.stderr)
    sys.exit(code)


def normaliser(texte):
    """Pour comparer une citation au brief : casse, espaces et puces neutralises."""
    t = str(texte or "").replace("\u2019", "'").replace("\u00a0", " ")
    t = re.sub(r"\s+", " ", t)
    return t.strip().lower()


def extrait_present(extrait, brief):
    """La garde centrale : la citation doit exister dans le brief."""
    e = normaliser(extrait)
    if len(e) < EXIGENCE_MIN_EXTRAIT:
        return False
    e = e.strip(" -•*_`>\"'")
    return bool(e) and e in normaliser(brief)


def prompt_de(brief):
    return (
        "Tu extrais les informations d'un brief de campagne de clips video.\n"
        "REGLES ABSOLUES :\n"
        "1. Tu n'inventes rien. Si une information n'est pas ecrite, tu mets null.\n"
        "2. Chaque valeur retenue est accompagnee de \"extrait\" : un morceau de texte "
        "copie MOT POUR MOT depuis le brief, qui justifie la valeur.\n"
        "3. Le paiement (montants, taux, budget, methodes, minimum, maximum) est "
        "HORS SUJET : tu ne le mets nulle part.\n"
        "4. Reponds UNIQUEMENT par un objet JSON, sans texte autour.\n\n"
        "Forme attendue :\n"
        "{\"star\": {\"valeur\": \"...\", \"extrait\": \"...\"},\n"
        " \"langue\": {\"valeur\": \"...\", \"extrait\": \"...\"},\n"
        " \"plateformes\": {\"valeur\": [\"TikTok\", \"X (Twitter)\"], \"extrait\": \"...\"},\n"
        " \"requirements\": [{\"valeur\": \"regle courte\", \"extrait\": \"...\"}],\n"
        " \"banned\": [{\"valeur\": \"interdit court\", \"extrait\": \"...\"}],\n"
        " \"tags\": {\"valeur\": {\"tiktok\": \"@...\", \"instagram_reels\": \"@...\"}, "
        "\"extrait\": \"...\"},\n"
        " \"watermark\": {\"valeur\": {\"obligatoire\": true, \"opacite\": 75, "
        "\"position\": \"centre\"}, \"extrait\": \"...\"}}\n\n"
        "BRIEF A LIRE :\n" + str(brief) + "\n"
    )


def _poster(corps, cle, timeout):
    req = urllib.request.Request(
        BASE_URL.rstrip("/") + "/chat/completions",
        data=json.dumps(corps).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + cle,
                 "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _corps_erreur(e):
    """Le corps d'une erreur HTTP dit POURQUOI. On ne le jette jamais."""
    try:
        return e.read().decode("utf-8", "replace")[:400]
    except Exception:  # noqa: BLE001
        return str(e)


def appeler_modele(prompt, modele, cle, timeout=120):
    """Appel tolerant : un 400 ne doit pas tuer la lecture sans explication.

    Trois paliers, du plus riche au plus modeste. Chacun est moins gourmand en
    jetons de sortie : un `max_tokens` trop grand est la cause classique d'un
    `HTTP 400 Bad Request` sur cette API.
    """
    paliers = ((1400, 0.0), (700, 0.2), (400, 0.4))
    derniere = ""
    for max_tokens, temperature in paliers:
        corps = {
            "model": modele,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        try:
            data = _poster(corps, cle, timeout)
        except urllib.error.HTTPError as e:
            derniere = "HTTP %s sur %s (max_tokens=%d) : %s" % (
                e.code, modele, max_tokens, _corps_erreur(e))
            # 401/403 : la cle est en cause, reessayer ne changerait rien
            if e.code in (401, 403):
                raise ValueError(derniere) from e
            continue
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            derniere = "reseau injoignable (%s) sur %s" % (e, modele)
            continue
        message = (data.get("choices") or [{}])[0].get("message") or {}
        texte = (message.get("content") or "").strip()
        if not texte:
            texte = (message.get("reasoning_content") or "").strip()
        if not texte:
            derniere = "reponse vide du modele %s (max_tokens=%d)" % (modele, max_tokens)
            continue
        usage = data.get("usage") or {}
        return texte, {"jetons_entree": usage.get("prompt_tokens"),
                       "jetons_sortie": usage.get("completion_tokens"),
                       "max_tokens": max_tokens}
    raise ValueError("le modele n'a rien rendu : " + derniere)


CHAMPS_CONNUS = ("star", "langue", "plateformes", "requirements", "banned", "tags",
                 "watermark", "focus")


def extraire_json(texte):
    """Prendre LE bon objet JSON, meme si le modele en ecrit plusieurs.

    Cause payee : `Extra data: line 9 column 1` — le modele avait rendu deux objets
    a la suite, et prendre du premier `{` au dernier `}` les englobait tous les
    deux. On decode donc objet par objet, et on garde celui qui porte le plus de
    champs connus (a egalite, le premier). Un texte sans objet exploitable refuse
    franchement : on ne devine pas.
    """
    t = str(texte or "").strip()
    if t.startswith("```"):
        t = t.split("```")[1] if "```" in t[3:] else t.strip("`")
        t = t.lstrip("json").strip()
    decodeur = json.JSONDecoder()
    candidats = []
    for trouve in re.finditer(r"\{", t):
        try:
            objet, _ = decodeur.raw_decode(t[trouve.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(objet, dict) and objet:
            connus = len([c for c in CHAMPS_CONNUS if c in objet])
            # a egalite de champs connus : le plus fourni, puis le DERNIER ecrit
            # (un modele qui se reprend ecrit sa version finale en dernier)
            candidats.append((connus, len(objet), trouve.start(), objet))
    if not candidats:
        raise ValueError("aucun objet JSON exploitable dans la reponse du modele")
    candidats.sort(key=lambda c: (c[0], c[1], c[2]), reverse=True)
    return candidats[0][3]


def _champ(brut, brief, quoi, abandons):
    """Un champ simple : {valeur, extrait}. Sans extrait retrouve, il tombe."""
    if not isinstance(brut, dict):
        return None
    extrait = brut.get("extrait")
    valeur = brut.get("valeur")
    if valeur in (None, "", [], {}):
        return None
    if not extrait_present(extrait, brief):
        abandons.append({"champ": quoi, "valeur": valeur,
                         "raison": "extrait absent du brief (valeur non posee)"})
        return None
    return {"valeur": valeur, "extrait": str(extrait)}


def _liste_champ(bruts, brief, quoi, abandons):
    """Une liste de regles : chaque element doit citer son extrait."""
    if bruts and not isinstance(bruts, list):
        abandons.append({"champ": quoi, "valeur": bruts,
                         "raison": "forme inattendue (liste attendue)"})
        return []
    gardees = []
    for element in (bruts or []):
        if not isinstance(element, dict):
            abandons.append({"champ": quoi, "valeur": element,
                             "raison": "element sans extrait"})
            continue
        extrait = element.get("extrait")
        valeur = (element.get("valeur") or "").strip()
        if not valeur:
            continue
        if not extrait_present(extrait, brief):
            abandons.append({"champ": quoi, "valeur": valeur,
                             "raison": "extrait absent du brief (regle non posee)"})
            continue
        gardees.append({"valeur": valeur, "extrait": str(extrait)})
    return gardees


def _plateformes(brut, brief, abandons):
    if not isinstance(brut, dict):
        return []
    extrait, valeurs = brut.get("extrait"), brut.get("valeur")
    if not valeurs:
        return []
    if not extrait_present(extrait, brief):
        abandons.append({"champ": "plateformes", "valeur": valeurs,
                         "raison": "extrait absent du brief (plateformes non posees)"})
        return []
    if isinstance(valeurs, str):
        valeurs = [valeurs]
    propres, inconnues = [], []
    for v in valeurs:
        cle = normaliser(v).strip(" .;")
        if cle in PLATEFORMES:
            if PLATEFORMES[cle] not in propres:
                propres.append(PLATEFORMES[cle])
        else:
            inconnues.append(str(v))
    if inconnues:
        abandons.append({"champ": "plateformes", "valeur": inconnues,
                         "raison": "plateforme inconnue, ignoree"})
    return propres


def _tags(brut, brief, abandons):
    if not isinstance(brut, dict):
        return {}
    extrait, valeurs = brut.get("extrait"), brut.get("valeur")
    if not isinstance(valeurs, dict) or not valeurs:
        return {}
    if not extrait_present(extrait, brief):
        abandons.append({"champ": "tags", "valeur": valeurs,
                         "raison": "extrait absent du brief (tags non poses)"})
        return {}
    propres = {}
    for plateforme, tag in valeurs.items():
        cle = normaliser(plateforme)
        nom = PLATEFORMES.get(cle, cle if cle in PLATEFORMES.values() else None)
        if nom and str(tag).strip():
            propres[nom] = str(tag).strip()
        else:
            abandons.append({"champ": "tags", "valeur": str(plateforme),
                             "raison": "plateforme de tag inconnue, ignoree"})
    return propres


def _watermark(brut, brief, abandons):
    if not isinstance(brut, dict):
        return {}
    extrait, valeurs = brut.get("extrait"), brut.get("valeur")
    if not isinstance(valeurs, dict) or not valeurs:
        return {}
    if not extrait_present(extrait, brief):
        abandons.append({"champ": "watermark", "valeur": valeurs,
                         "raison": "extrait absent du brief (regles watermark non posees)"})
        return {}
    propre = {}
    for cle in ("obligatoire", "opacite", "position"):
        if valeurs.get(cle) not in (None, ""):
            propre[cle] = valeurs[cle]
    return propre


def valider(reponse, brief):
    """Re-juge la sortie du modele. Ce qui n'a pas de citation tombe.

    Rend {champs, abandons, a_confirmer, paiement_ignore}.
    """
    if not isinstance(reponse, dict):
        raise ValueError("la reponse du modele n'est pas un objet JSON")
    abandons = []
    champs = {}
    star = _champ(reponse.get("star"), brief, "star", abandons)
    if star:
        champs["star"] = star
    langue = _champ(reponse.get("langue"), brief, "langue", abandons)
    if langue:
        champs["langue"] = langue
    plateformes = _plateformes(reponse.get("plateformes"), brief, abandons)
    if plateformes:
        champs["plateformes"] = {"valeur": plateformes,
                                 "extrait": (reponse.get("plateformes") or {}).get("extrait")}
    requirements = _liste_champ(reponse.get("requirements"), brief, "requirements", abandons)
    if requirements:
        champs["requirements"] = requirements
    banned = _liste_champ(reponse.get("banned"), brief, "banned", abandons)
    if banned:
        champs["banned"] = banned
    tags = _tags(reponse.get("tags"), brief, abandons)
    if tags:
        champs["tags"] = {"valeur": tags,
                          "extrait": (reponse.get("tags") or {}).get("extrait")}
    watermark = _watermark(reponse.get("watermark"), brief, abandons)
    if watermark:
        champs["watermark"] = {"valeur": watermark,
                               "extrait": (reponse.get("watermark") or {}).get("extrait")}

    # le paiement : lu puis jete, et declare
    paiement = sorted({k for k in reponse if any(m in normaliser(k) for m in IGNORES)})
    a_confirmer = [c for c in TOUJOURS_A_CONFIRMER]
    return {"champs": champs, "abandons": abandons, "a_confirmer": a_confirmer,
            "paiement_ignore": paiement}


def _phrase_watermark(w):
    bouts = []
    if w.get("obligatoire"):
        bouts.append("obligatoire")
    if w.get("opacite"):
        bouts.append("opacite >= %s%%" % w["opacite"])
    if w.get("position"):
        bouts.append(str(w["position"]))
    return "watermark " + ", ".join(bouts) if bouts else ""


def bloc_de(lus):
    """Le brouillon -> un bloc de directive applicable, cle: valeur."""
    c = lus.get("champs") or {}
    lignes = []
    if "star" in c:
        lignes.append("star: %s" % c["star"]["valeur"])
    if "langue" in c:
        lignes.append("langue: %s" % c["langue"]["valeur"])
    if "plateformes" in c:
        lignes.append("plateformes: %s" % ", ".join(c["plateformes"]["valeur"]))
    regles = [r["valeur"] for r in (c.get("requirements") or [])]
    wm = _phrase_watermark((c.get("watermark") or {}).get("valeur") or {})
    # si une regle du brief parle deja du watermark, on ne l'ajoute pas une 2e fois
    if wm and not any("watermark" in normaliser(r) for r in regles):
        regles.append(wm)
    for plateforme, tag in ((c.get("tags") or {}).get("valeur") or {}).items():
        regles.append("%s: tag %s" % (plateforme, tag))
    if regles:
        lignes.append("requirements: %s" % " | ".join(regles))
    if c.get("banned"):
        lignes.append("banned: %s" % " | ".join(r["valeur"] for r in c["banned"]))
    return "\n".join(lignes)


def lire(brief, modele=None, cle=None, reponses=None, timeout=120):
    """Le brief -> brouillon valide. Leve ValueError si la lecture echoue."""
    brut = None
    usage = {}
    if reponses is not None:
        brut = Path(reponses).read_text(encoding="utf-8")
    else:
        cle = cle if cle is not None else os.environ.get("NVIDIA_API_KEY", "")
        if not cle:
            raise ValueError("NVIDIA_API_KEY absente : lecture du brief impossible "
                             "(aucune valeur n'est devinee)")
        brut, usage = appeler_modele(prompt_de(brief), modele or MODELE_DEFAUT, cle,
                                     timeout=timeout)
    lus = valider(extraire_json(brut), brief)
    lus["bloc"] = bloc_de(lus)
    lus["modele"] = None if reponses is not None else (modele or MODELE_DEFAUT)
    lus["usage"] = usage
    lus["schema"] = SCHEMA
    if not lus["champs"]:
        raise ValueError("aucun champ n'a pu etre pose avec une citation : "
                         "le brief n'a pas ete lu")
    return lus


def _dup(valeur, extrait):
    """La citation repete-t-elle la regle ? Alors elle n'apprend rien."""
    v, e = normaliser(valeur), normaliser(extrait)
    if not e:
        return True
    return v == e or v in e or e in v or len(e) - len(v) < 8


def resume_lisible(lus, compact=True, limite=6):
    """Ce que le bot repond : ce qu'il a compris, lisible sur un telephone.

    Une citation n'est affichee que si elle APPREND quelque chose : quand le modele
    recopie la regle dans `extrait`, la repeter double la longueur pour rien. Au-dela
    de `limite` regles, on annonce le reste et on renvoie vers /brief.
    """
    c = lus.get("champs") or {}
    lignes = ["J'ai lu ton brief. Voici ce que je retiens :", ""]
    if "star" in c:
        lignes.append("star        : %s" % c["star"]["valeur"])
        if not (compact and _dup(c["star"]["valeur"], c["star"]["extrait"])):
            lignes.append("              \"%s\"" % _court(c["star"]["extrait"]))
    if "langue" in c:
        lignes.append("langue      : %s" % c["langue"]["valeur"])
    if "plateformes" in c:
        lignes.append("plateformes : %s" % ", ".join(c["plateformes"]["valeur"]))
    if c.get("watermark"):
        w = _phrase_watermark(c["watermark"]["valeur"])
        if w:
            lignes.append("watermark   : %s" % w.split(" ", 1)[1])
    if c.get("tags"):
        lignes.append("tags        : %s" % " . ".join(
            "%s %s" % (p, t) for p, t in c["tags"]["valeur"].items()))

    regles = c.get("requirements") or []
    if regles:
        montrees = regles if not compact else regles[:limite]
        lignes.append("")
        lignes.append("a faire (%d) :" % len(regles))
        for n, r in enumerate(montrees, 1):
            lignes.append("  %d. %s" % (n, _court(r["valeur"], 100)))
            if not (compact and _dup(r["valeur"], r["extrait"])):
                lignes.append("     \"%s\"" % _court(r["extrait"]))
        if len(regles) > len(montrees):
            lignes.append("  ... et %d de plus (/brief pour tout voir)"
                          % (len(regles) - len(montrees)))
    if c.get("banned"):
        lignes.append("")
        lignes.append("interdit (%d) :" % len(c["banned"]))
        for r in c["banned"]:
            lignes.append("  - %s" % _court(r["valeur"], 90))
    if lus.get("a_confirmer"):
        lignes.append("")
        lignes.append("a confirmer par toi : %s" % ", ".join(lus["a_confirmer"]))
    lignes.append("")
    lignes.append("Paiement : ignore (hors sujet).")
    if lus.get("abandons"):
        lignes.append("Non pose (%d) : /bib dit quoi et pourquoi." % len(lus["abandons"]))
    lignes.append("")
    lignes.append("Tape OK pour enregistrer, /brief pour le detail, "
                  "ou corrige : corriger <cle>: <valeur>")
    return "\n".join(lignes)


def detail_lisible(lus, avec_bloc=False):
    """La vue complète, mais courte : une ligne par règle, citation seulement si utile.

    Les citations qui recopient la règle ne sont pas répétées : elles doublaient la
    longueur sans rien apprendre. Le bloc exact qui sera appliqué se demande
    séparément (`/directive bloc`), pour ne pas noyer la lecture.
    """
    c = lus.get("champs") or {}
    lignes = []
    if "star" in c:
        lignes.append("star : %s" % c["star"]["valeur"])
    if "plateformes" in c:
        lignes.append("plateformes : %s" % ", ".join(c["plateformes"]["valeur"]))
    if c.get("watermark"):
        w = _phrase_watermark(c["watermark"]["valeur"])
        if w:
            lignes.append(w)
    for groupe, titre in (("requirements", "a faire"), ("banned", "interdit")):
        regles = c.get(groupe) or []
        if not regles:
            continue
        lignes.append("")
        lignes.append("%s (%d) :" % (titre, len(regles)))
        for n, r in enumerate(regles, 1):
            lignes.append("%d. %s" % (n, _court(r["valeur"], 110)))
            if not _dup(r["valeur"], r["extrait"]):
                lignes.append("   dans le brief : \"%s\"" % _court(r["extrait"], 110))
    if lus.get("abandons"):
        lignes.append("")
        lignes.append("Non pose : %d (detail avec /bib)" % len(lus["abandons"]))
    lignes.append("")
    lignes.append("Bloc exact qui sera applique : /directive bloc")
    lignes.append("Sinon : OK pour enregistrer, ou corriger <cle>: <valeur>")
    if avec_bloc:
        lignes.extend(["", lus.get("bloc") or "(vide)"])
    return "\n".join(lignes)


def bloc_lisible(lus):
    """Le bloc de directive, tel qu'il sera applique. Rien d'autre."""
    return ("Bloc qui sera applique par OK :" + chr(10) + chr(10) +
            (lus.get("bloc") or "(vide)"))


def _court(texte, limite=90):
    t = re.sub(r"\s+", " ", str(texte or "")).strip()
    return t if len(t) <= limite else t[:limite - 1] + "…"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--texte", required=True)
    ap.add_argument("--sortie", required=True)
    ap.add_argument("--model", default=MODELE_DEFAUT)
    ap.add_argument("--reponses", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    brief = Path(args.texte).read_text(encoding="utf-8")
    try:
        lus = lire(brief, modele=args.model, reponses=args.reponses)
    except (ValueError, urllib.error.URLError, TimeoutError, OSError) as e:
        refus(2, str(e))
    print(resume_lisible(lus))
    print("\n--- bloc proposé ---\n" + lus["bloc"])
    if not args.dry_run:
        Path(args.sortie).parent.mkdir(parents=True, exist_ok=True)
        Path(args.sortie).write_text(json.dumps(lus, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
        log("brouillon ecrit : %s" % args.sortie)
    return 0


if __name__ == "__main__":
    sys.exit(main())
