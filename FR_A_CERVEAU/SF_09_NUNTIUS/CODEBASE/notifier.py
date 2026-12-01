#!/usr/bin/env python3
"""notifier — le bot qui parle pendant que le projet travaille (SF_09_NUNTIUS).

Un run qui echoue en silence est un mensonge : l'operateur attend devant un
telephone muet. Ce module envoie a Telegram :

  --msg "texte"                       un message simple
  --etape "SIEGE mark1 export" \      l'annonce d'une etape qui vient d'echouer,
      --echec sortie.log                avec les dernieres lignes REELLES du log

Il ne decide rien : il annonce. Il ne peut pas faire echouer un run (code 0
toujours) : un avertissement qui casse le travail serait pire que le silence.

Usage :
  python notifier.py --msg "SIEGE lance (VOD 123)"
  python notifier.py --etape "SIEGE transcription" --echec /tmp/etape.log
Codes : 0 toujours.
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

MOTIF_SECRET = re.compile(
    r"(ghp_[A-Za-z0-9]{10,}|sk-[A-Za-z0-9]{10,}|[0-9]{8,10}:[A-Za-z0-9_-]{30,}"
    r"|Bearer\s+\S+)", re.IGNORECASE)
BRUIT = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s?")
INTERESSANT = re.compile(
    r"(refus|error|erreur|traceback|fatal|exception|introuvable|absent|manque|"
    r"impossible|echec|échec|not found|failed|NoneType|::error|exit code)", re.IGNORECASE)


def masquer(texte):
    """Aucune cle ne sort dans un message (depot public)."""
    return MOTIF_SECRET.sub("<masque>", str(texte))


def _decouper(texte, limite=3800):
    """Telegram refuse au-dela de 4096 : on coupe proprement, jamais au hasard."""
    texte = str(texte or "")
    if len(texte) <= limite:
        return [texte]
    morceaux, courant = [], ""
    for ligne in texte.splitlines(True):
        if len(courant) + len(ligne) > limite:
            morceaux.append(courant)
            courant = ligne
        else:
            courant += ligne
    if courant:
        morceaux.append(courant)
    return morceaux


def envoyer(texte, jeton=None, chat=None):
    jeton = jeton or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = chat or os.environ.get("TELEGRAM_OPERATEUR_ID", "")
    if not jeton or not chat:
        print("[NOTIFIER] Telegram non configure : message non envoye", file=sys.stderr)
        print("[NOTIFIER] aurait dit : %s" % str(texte)[:300], file=sys.stderr)
        return False
    envoye = True
    for morceau in _decouper(texte):
        corps = json.dumps({"chat_id": int(chat), "text": morceau,
                            "disable_web_page_preview": True}).encode("utf-8")
        req = urllib.request.Request(
            "https://api.telegram.org/bot%s/sendMessage" % jeton, data=corps,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                envoye = envoye and r.status == 200
        except urllib.error.URLError as e:
            print("[NOTIFIER] envoi impossible : %s" % e, file=sys.stderr)
            envoye = False
    return envoye


def lignes_utiles(chemin, nombre=6):
    """Les lignes qui EXPLIQUENT, pas les mille lignes de bruit."""
    try:
        brut = Path(chemin).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    propres = [BRUIT.sub("", l).rstrip() for l in brut.splitlines() if l.strip()]
    utiles = [l for l in propres if INTERESSANT.search(l)]
    choisies = (utiles or propres)[-nombre:]
    return "\n".join(l[:300] for l in choisies)


def main(argv=None):
    ap = argparse.ArgumentParser(description="le bot qui annonce les etapes d'un run")
    ap.add_argument("--msg", default="")
    ap.add_argument("--etape", default="")
    ap.add_argument("--echec", default="")
    ap.add_argument("--chat", default="")
    ap.add_argument("--prefixe", default="")
    args = ap.parse_args(argv)

    if args.etape:
        texte = "ECHEC — %s" % args.etape
        detail = lignes_utiles(args.echec) if args.echec else ""
        if detail:
            texte += "\n\nCe que le projet a dit :\n" + detail
        else:
            texte += "\n\n(aucune sortie : l'etape n'a pas demarre)"
    else:
        texte = args.msg or "(message vide)"
    texte = masquer((args.prefixe + texte).strip())
    envoye = envoyer(texte, chat=args.chat or None)
    print("[NOTIFIER] %s : %s" % ("envoye" if envoye else "NON envoye",
                                  texte.splitlines()[0][:80]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
