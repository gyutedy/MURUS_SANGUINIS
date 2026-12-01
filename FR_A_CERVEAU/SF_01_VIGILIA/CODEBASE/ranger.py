#!/usr/bin/env python3
"""ranger — chaque siege est conserve, mais range a sa place (SF_01_VIGILIA).

Trois etats, jamais confondus :

  REVIEW/pack_stage.json                      LE siege courant (un seul)
  ARCHIVUM/sieges/<CAMPAGNE>/<date>_<vod>.json  les sieges termines, rangés
  TRACKING/SIEGE_<CAMPAGNE>.md                le rapport lisible du siege

Un siege n'est jamais efface : il est **range**. Au demarrage d'un nouveau siege,
le pack present est archive avec la campagne et la VOD qui l'ont produit, PUIS
retire de la place courante — sinon `/etat` continue de presenter l'ancien comme
s'il etait actuel (cause payee).

Usage :
  python ranger.py --avant-siege            ranger le pack courant avant d'en lancer un
  python ranger.py --montrer               lister les sieges archives
Codes : 0 toujours (ranger ne doit jamais empecher un siege de partir), sauf 2 si
l'archive ne peut pas etre ecrite.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
PACK = RACINE / "REVIEW" / "pack_stage.json"
ARCHIVES = RACINE / "ARCHIVUM" / "sieges"
REGISTRE = RACINE / "REVIEW" / "campagnes.json"


def maintenant():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(texte, defaut="sans-vod"):
    t = re.sub(r"[^a-z0-9]+", "-", str(texte or "").lower()).strip("-")
    return (t or defaut)[:60]


def _par_token(pack):
    """Identifie un pack par son token, en le comparant au registre des campagnes."""
    jeton = str(pack.get("token") or pack.get("campagne_token")
                or pack.get("pack_token") or "").strip()
    if not jeton or not REGISTRE.exists():
        return None
    try:
        d = json.loads(REGISTRE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    for nom, c in (d.get("campagnes") or {}).items():
        if str(c.get("token") or "").strip() == jeton:
            return nom
    return None


def _campagne_active():
    if not REGISTRE.exists():
        return None, None
    try:
        d = json.loads(REGISTRE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None, None
    nom = d.get("actif")
    if not nom:
        return None, None
    return nom, d.get("campagnes", {}).get(nom)


def _relatif(chemin):
    """Un chemin lisible, meme si l'archive est hors du depot (tests)."""
    try:
        return str(Path(chemin).resolve().relative_to(RACINE))
    except ValueError:
        return str(chemin)


def ranger(vod=None, quand=None):
    """Archive le pack courant. Rend le chemin d'archive, ou None s'il n'y a rien."""
    if not PACK.exists():
        return None
    try:
        pack = json.loads(PACK.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        pack = {}
    # On n'attribue JAMAIS un pack a la campagne active par defaut : un pack sans
    # identite est un pack dont on ne sait pas a qui il appartient. L'actif est
    # une hypothese, et une hypothese rangee dans les archives devient un mensonge.
    # En revanche on SAIT lire un token : s'il correspond a une campagne du
    # registre, le pack est identifie par preuve, pas par supposition.
    nom = pack.get("campagne") or _par_token(pack) or "SANS_IDENTITE"
    vod = vod or pack.get("vod") or "sans-vod"
    # le nom de campagne reste lisible : PREME_202611, pas preme-202611
    dossier = ARCHIVES / re.sub(r"[^A-Za-z0-9_.-]+", "-", str(nom))
    dossier.mkdir(parents=True, exist_ok=True)
    horodatage = (quand or maintenant()).replace(":", "").replace("-", "")
    cible = dossier / ("%s_%s.json" % (horodatage, _slug(vod)))
    # jamais deux archives au meme nom : on suffixe plutot que d'ecraser
    n = 2
    while cible.exists():
        cible = dossier / ("%s_%s_%d.json" % (horodatage, _slug(vod), n))
        n += 1
    pack["archive"] = {"range_le": quand or maintenant(), "campagne": nom,
                       "vod": vod, "source": "REVIEW/pack_stage.json"}
    cible.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    PACK.unlink()
    journal = ARCHIVES / "journal.jsonl"
    journal.parent.mkdir(parents=True, exist_ok=True)
    with journal.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"acte": "range", "campagne": nom, "vod": vod,
                            "archive": _relatif(cible),
                            "assets": len(pack.get("assets") or []),
                            "quand": quand or maintenant()}, ensure_ascii=False) + "\n")
    return cible


def montrer():
    if not ARCHIVES.exists():
        return "Aucun siege archive."
    lignes = []
    for dossier in sorted(ARCHIVES.iterdir()):
        if not dossier.is_dir():
            continue
        fichiers = sorted(dossier.glob("*.json"))
        if not fichiers:
            continue
        lignes.append("%s : %d siege(s)" % (dossier.name, len(fichiers)))
        for f in fichiers[-3:]:
            lignes.append("   %s" % f.name)
    return "\n".join(lignes) or "Aucun siege archive."


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--avant-siege", action="store_true")
    ap.add_argument("--vod", default=os.environ.get("VOD_URL"))
    ap.add_argument("--montrer", action="store_true")
    args = ap.parse_args(argv)
    if args.montrer:
        print(montrer())
        return 0
    if args.avant_siege:
        try:
            chemin = ranger(vod=args.vod)
        except OSError as e:
            print("RANGER REFUS (2) : %s" % e, file=sys.stderr)
            return 2
        if chemin:
            print("siege precedent range : %s" % _relatif(chemin))
        else:
            print("aucun siege precedent a ranger")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
