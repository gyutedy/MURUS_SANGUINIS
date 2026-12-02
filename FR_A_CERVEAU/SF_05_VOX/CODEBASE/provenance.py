#!/usr/bin/env python3
"""provenance — chaque transcript dit d'OU il vient (SF_05_VOX).

Un fichier nommé `v123_transcript.json` ne prouve rien : il peut avoir ete renomme,
copie, ou produit depuis un autre lien. Un transcript sans provenance est un
transcript d'origine inconnue, et un clip bati dessus est un clip dont on ne peut
pas repondre de la source.

Ce module donne a chaque transcript un **acte de naissance**
(`<vid>.provenance.json`) qui porte :

  vod_url     le lien exact fourni par l'operateur
  vid         l'identifiant extrait de ce lien
  sha256      l'empreinte du transcript (le fichier est verifie, pas suppose)
  mots, chunks, modele, duree, quand, run
  mesuree     true  = ecrite au moment de la transcription
              false = reconstituee apres coup (et alors elle le DIT)

Verification :
  python provenance.py --verifier ARCHIVUM/montage/transcripts
  python provenance.py --ecrire --vod URL --transcript FICHIER [--reconstituee]
Codes : 0 conforme · 2 provenance manquante, fausse ou empreinte differente.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
DOSSIER = RACINE / "ARCHIVUM" / "montage" / "transcripts"


def maintenant():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def vid_de(url):
    """L'identifiant de la VOD dans un lien. None si le lien n'en porte pas."""
    m = re.search(r"(\d{6,})", str(url or ""))
    return m.group(1) if m else None


def empreinte(chemin):
    h = hashlib.sha256()
    with Path(chemin).open("rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def chemin_provenance(transcript):
    p = Path(transcript)
    return p.with_name(p.name.replace("_transcript.json", ".provenance.json"))


def ecrire(vod_url, transcript, modele=None, chunks=None, run=None,
           reconstituee=False, quand=None):
    """Ecrit l'acte de naissance d'un transcript. Rend le chemin ecrit."""
    transcript = Path(transcript)
    if not transcript.exists():
        raise FileNotFoundError(transcript)
    vid = vid_de(vod_url)
    if not vid:
        raise ValueError("le lien ne porte pas d'identifiant de VOD : %r" % vod_url)
    if vid not in transcript.name:
        raise ValueError("le transcript %s ne correspond pas a la VOD %s"
                         % (transcript.name, vid))
    d = {}
    try:
        d = json.loads(transcript.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        d = {}
    fiche = {
        "vod_url": str(vod_url),
        "vid": vid,
        "transcript": transcript.name,
        "sha256": empreinte(transcript),
        "octets": transcript.stat().st_size,
        "mots": len(d.get("words") or []) or sum(
            len(s.get("words") or []) for s in (d.get("segments") or [])),
        "segments": len(d.get("segments") or []),
        "duree_sec": d.get("duration_sec") or d.get("duration"),
        "langue": d.get("language"),
        "modele": modele,
        "chunks": chunks,
        "run": run or os.environ.get("GITHUB_RUN_ID"),
        "quand": quand or maintenant(),
        "mesuree": not reconstituee,
        "note": ("reconstituee apres coup : le lien vient du declenchement, pas d'une "
                 "trace ecrite au moment de la transcription") if reconstituee else
                "ecrite au moment de la transcription",
    }
    chemin = chemin_provenance(transcript)
    chemin.write_text(json.dumps(fiche, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    return chemin


def verifier(transcript):
    """Rend (ok, motif). Un transcript sans preuve n'est pas 'probable', il est faux."""
    transcript = Path(transcript)
    chemin = chemin_provenance(transcript)
    if not transcript.exists():
        return False, "transcript absent : %s" % transcript.name
    if not chemin.exists():
        return False, "AUCUNE provenance pour %s : origine inconnue" % transcript.name
    try:
        fiche = json.loads(chemin.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False, "provenance illisible pour %s" % transcript.name
    if not fiche.get("vod_url"):
        return False, "provenance sans lien de VOD pour %s" % transcript.name
    vid = vid_de(fiche["vod_url"])
    if not vid or vid not in transcript.name:
        return False, "le lien (%s) ne correspond pas au fichier %s" % (
            fiche.get("vod_url"), transcript.name)
    if fiche.get("sha256") != empreinte(transcript):
        return False, ("le transcript a change depuis sa provenance : l'empreinte ne "
                       "correspond plus (%s)" % transcript.name)
    return True, "provenance verifiee : %s (%d mots, %s)" % (
        fiche["vod_url"], fiche.get("mots") or 0,
        "mesuree" if fiche.get("mesuree") else "reconstituee")


def lister(dossier=None):
    dossier = Path(dossier or DOSSIER)
    lignes = []
    for f in sorted(dossier.glob("*_transcript.json")):
        ok, motif = verifier(f)
        lignes.append("%s %s" % ("OK " if ok else "!! ", motif))
    return "\n".join(lignes) or "aucun transcript"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ecrire", action="store_true")
    ap.add_argument("--vod", default=os.environ.get("VOD_URL"))
    ap.add_argument("--transcript")
    ap.add_argument("--modele", default=None)
    ap.add_argument("--chunks", default=None)
    ap.add_argument("--run", default=None)
    ap.add_argument("--reconstituee", action="store_true")
    ap.add_argument("--verifier", default=None, nargs="?")
    args = ap.parse_args(argv)

    if args.ecrire:
        if not args.transcript:
            print("PROVENANCE : --transcript obligatoire", file=sys.stderr)
            return 2
        try:
            chemin = ecrire(args.vod, args.transcript, modele=args.modele,
                            chunks=args.chunks, run=args.run,
                            reconstituee=args.reconstituee)
        except (ValueError, FileNotFoundError) as e:
            print("PROVENANCE REFUS (2) : %s" % e, file=sys.stderr)
            return 2
        print("provenance ecrite : %s" % chemin.name)
        return 0

    if args.verifier is not None:
        dossier = Path(args.verifier or DOSSIER)
        mauvais = 0
        for f in sorted(dossier.glob("*_transcript.json")):
            ok, motif = verifier(f)
            print("%s %s" % ("OK " if ok else "!! ", motif))
            if not ok:
                mauvais += 1
        if mauvais:
            print("%d transcript(s) sans provenance valable" % mauvais, file=sys.stderr)
            return 2
        return 0

    print(lister())
    return 0


if __name__ == "__main__":
    sys.exit(main())
