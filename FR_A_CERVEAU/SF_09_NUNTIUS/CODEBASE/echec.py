#!/usr/bin/env python3
"""echec — dire a l'operateur qu'une commande est tombee (SF_09_NUNTIUS).

Une panne silencieuse est un mensonge : l'operateur croit avoir agi, rien n'a ete
fait. Ce module envoie a Telegram les dernieres lignes de la sortie du run, pour
que l'echec soit lisible depuis le telephone, pas seulement dans le log.

Il ne decide rien et ne repond jamais a la place du bot : il annonce, avec le code
de sortie et la fin de la sortie reelle.

Usage :
  python echec.py --sortie FICHIER --code N [--lignes 12]
Codes : 0 toujours (un avertissement qui echoue serait pire que le silence).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

MOTIF_HONTEUX = re.compile(r"(nvidia_api_key|ghp_|sk-[a-z0-9]|bearer )", re.IGNORECASE)


def bavarder(texte):
    """On ne recopie jamais une cle dans un message."""
    return MOTIF_HONTEUX.sub("<masque>", str(texte))


def envoyer(message, jeton=None, chat=None):
    jeton = jeton or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = chat or os.environ.get("TELEGRAM_OPERATEUR_ID", "")
    if not jeton or not chat:
        print("[ECHEC] Telegram non configure : message non envoye", file=sys.stderr)
        return False
    corps = json.dumps({"chat_id": int(chat), "text": message[:3900],
                        "disable_web_page_preview": True}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.telegram.org/bot%s/sendMessage" % jeton, data=corps,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status == 200
    except Exception as e:  # noqa: BLE001 — l'echec ne doit pas en cacher d'autres
        print("[ECHEC] envoi impossible : %s" % e, file=sys.stderr)
        return False


def dernieres_lignes(chemin, nombre=12):
    try:
        texte = Path(chemin).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lignes = [l for l in texte.splitlines() if l.strip()]
    return "\n".join(lignes[-nombre:])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sortie", default="")
    ap.add_argument("--code", default="?")
    ap.add_argument("--lignes", type=int, default=12)
    args = ap.parse_args(argv)
    fin = dernieres_lignes(args.sortie, args.lignes) if args.sortie else ""
    message = ("ECHEC de la commande (code %s). Rien n'a ete applique.\n" % args.code)
    if fin:
        message += "\nDernieres lignes :\n" + bavarder(fin)
    else:
        message += "\nAucune sortie : la commande n'a pas demarre."
    envoye = envoyer(bavarder(message))
    print("[ECHEC] message %s" % ("envoye" if envoye else "NON envoye"),
          file=sys.stderr if not envoye else sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
