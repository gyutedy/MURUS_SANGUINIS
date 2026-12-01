#!/usr/bin/env python3
"""selection_vue — montrer la selection a l'operateur, EN + FR (SF_09_NUNTIUS).

Le projet posait une question sur une selection que l'operateur ne voyait pas :
les 8 clips existaient dans `ARCHIVUM/demande/pending/selection.json`, donc dans le
depot, mais jamais dans Telegram. On ne peut pas valider ce qu'on ne voit pas.

Chaque clip est montre avec son identifiant, son timecode, le texte reel de la VOD
et l'overlay propose. L'overlay est traduit en francais pour la comprehension : la
VOD est en anglais, le titre reste en anglais (source), le FR n'est qu'une lecture.

Usage :
  python selection_vue.py [--sans-fr] [--limite 8]
Codes : 0 si une selection existe, 2 sinon.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
PENDING = RACINE / "ARCHIVUM" / "demande" / "pending" / "selection.json"
CACHE = RACINE / "ARCHIVUM" / "demande" / "traductions_fr.json"
BASE_URL = os.environ.get("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
MODELE = os.environ.get("NVIDIA_MODEL") or "nvidia/nemotron-3.5-bolt-e4b"


def charger():
    if not PENDING.exists():
        return None
    try:
        return json.loads(PENDING.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _mmss(secondes):
    try:
        s = int(float(secondes))
    except (TypeError, ValueError):
        return "?"
    return "%d:%02d" % (s // 60, s % 60)


def _cache():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _memoriser(d):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def traduire(texte, cache=None):
    """Traduit un titre en francais. Rend None si le modele ne repond pas."""
    cache = cache if cache is not None else _cache()
    if texte in cache:
        return cache[texte]
    cle = os.environ.get("NVIDIA_API_KEY", "")
    if not cle:
        return None
    corps = {"model": MODELE, "temperature": 0.0, "max_tokens": 120,
             "messages": [{"role": "user", "content":
                           "Traduis en francais ce titre de clip, sans commentaire, "
                           "sans guillemets, une seule ligne :\n" + texte}]}
    req = urllib.request.Request(
        BASE_URL.rstrip("/") + "/chat/completions",
        data=json.dumps(corps).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + cle})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
    message = (d.get("choices") or [{}])[0].get("message") or {}
    fr = (message.get("content") or message.get("reasoning_content") or "").strip()
    fr = fr.strip('"« »').splitlines()[0].strip() if fr else ""
    if fr:
        cache[texte] = fr
        _memoriser(cache)
        return fr
    return None


def vue(avec_fr=True, limite=8):
    d = charger()
    if not d:
        return None
    p = d.get("payload") or {}
    clips = (p.get("clips") or [])[:limite]
    lignes = ["Question du projet :", (d.get("question") or "").strip(), ""]
    lignes.append("%d clips retenus (demande %s, manque %s) — VOD %s" % (
        len(p.get("clips") or []), p.get("nb_demande"), p.get("manque"), p.get("vod")))
    cache = _cache()
    for c in clips:
        overlay = (c.get("overlay_propose") or c.get("overlay") or "").strip()
        lignes.append("")
        lignes.append("%s  %s -> %s" % (c.get("id"),
                                        _mmss(c.get("start")), _mmss(c.get("end"))))
        texte = (c.get("text") or "").replace("\n", " ").strip()
        lignes.append("   VOD : %s" % (texte[:120] + ("…" if len(texte) > 120 else "")))
        if overlay:
            lignes.append("   EN  : %s" % overlay)
            if avec_fr:
                fr = traduire(overlay, cache)
                lignes.append("   FR  : %s" % (fr or "(traduction indisponible)"))
    lignes.append("")
    lignes.append("Reponse : /selection oui   ou   /selection non")
    return "\n".join(lignes)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sans-fr", action="store_true")
    ap.add_argument("--limite", type=int, default=8)
    args = ap.parse_args(argv)
    texte = vue(avec_fr=not args.sans_fr, limite=args.limite)
    if not texte:
        print("Aucune selection en attente.", file=sys.stderr)
        return 2
    print(texte)
    return 0


if __name__ == "__main__":
    sys.exit(main())
