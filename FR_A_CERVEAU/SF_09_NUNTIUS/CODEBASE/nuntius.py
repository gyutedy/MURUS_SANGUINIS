"""NUNTIUS — execute une commande Telegram et repond. Tourne dans GitHub Actions.

Le Worker Cloudflare ne fait que relayer : il verifie le secret Telegram, la liste
blanche des chats, repond « recu », puis declenche ce workflow. Ici on execute
vraiment, on journalise, et on repond avec des faits.

Ce que ce fichier garantit :
  - `update_id` deja vu = **ignore** (un rejeu Telegram ne lance jamais deux fois) ;
  - chaque commande et son effet sont ecrits dans ARCHIVUM/telegram/journal.jsonl ;
  - une commande non cablee le dit, elle ne fait pas semblant (pas de faux succes) ;
  - le projet ne decide rien : il annonce un etat, et attend un acte humain.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verdicts  # noqa: E402  (registre des verdicts de l'operateur)
import lancer  # noqa: E402  (ouvrir une fregate, si l'amont est valide)
import commandes_campagne  # noqa: E402  (campagne et directives)
import watermark  # noqa: E402  (le PNG du watermark)
import guide  # noqa: E402  (le guide des commandes)
import prochaine  # noqa: E402  (la commande suivante, calculee)

NL = chr(10)                 # saut de ligne, sans piege d'echappement
RACINE = Path(__file__).resolve().parents[3]
JOURNAL = RACINE / "ARCHIVUM" / "telegram" / "journal.jsonl"
PACK = RACINE / "REVIEW" / "pack_stage.json"
RAPPORT_RENDU = RACINE / "REVIEW" / "render" / "render_report.json"
DEPOT = "gyutedy/MURUS_SANGUINIS"


# ── outillage ────────────────────────────────────────────────────────────────

def maintenant():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def api(chemin, methode="GET", corps=None, jeton=None):
    jeton = jeton or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    url = "https://api.github.com" + chemin
    data = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=data, method=methode, headers={
        "Authorization": "Bearer %s" % jeton,
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "murus-nuntius",
    })
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            txt = r.read().decode() or "{}"
            return r.status, (json.loads(txt) if txt.strip().startswith(("{", "[")) else txt)
    except Exception as e:  # noqa: BLE001 - une panne d'API ne doit pas tuer le bot
        return 0, {"erreur": "%s: %s" % (type(e).__name__, e)}


def dire(texte, chat_id=None):
    """Envoie un message Telegram. Ne leve jamais : le journal garde la trace."""
    jeton = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = chat_id or os.environ.get("TELEGRAM_OPERATEUR_ID")
    if not jeton or not chat_id:
        print("[NUNTIUS] Telegram non configure : message non envoye")
        return False
    corps = json.dumps({"chat_id": int(chat_id), "text": str(texte)[:3800],
                        "disable_web_page_preview": True}).encode()
    req = urllib.request.Request(
        "https://api.telegram.org/bot%s/sendMessage" % jeton, data=corps,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status == 200
    except Exception as e:  # noqa: BLE001
        print("[NUNTIUS] envoi refuse : %s" % e)
        return False


# ── journal (append-only, rejeu impossible) ──────────────────────────────────

def deja_vu(update_id):
    if not JOURNAL.exists() or update_id in (None, ""):
        return False
    for ligne in JOURNAL.read_text(encoding="utf-8").splitlines():
        if not ligne.strip():
            continue
        try:
            if str(json.loads(ligne).get("update_id")) == str(update_id):
                return True
        except json.JSONDecodeError:
            continue
    return False


def noter(**evenement):
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    evenement.setdefault("quand", maintenant())
    with JOURNAL.open("a", encoding="utf-8") as f:
        f.write(json.dumps(evenement, ensure_ascii=False) + "\n")
    return evenement


# ── lecture d'etat ───────────────────────────────────────────────────────────

def dernier_runs(n=5):
    code, d = api("/repos/%s/actions/runs?per_page=%d" % (DEPOT, n))
    if code != 200 or not isinstance(d, dict):
        return None, "API GitHub indisponible (%s)" % (d.get("erreur") if isinstance(d, dict) else code)
    lignes = []
    for r in d.get("workflow_runs") or []:
        lignes.append("%-34s %-9s %s" % (
            (r.get("name") or "?")[:34], r.get("conclusion") or r.get("status"),
            r.get("html_url")))
    return lignes, None


def cmd_etat(arguments, chat_id):
    """L'etat doit parler du siege ACTUEL, jamais d'un reste du precedent.

    Cause payee : `/etat` annoncait "Pack <token> — 9 assets signes" en lisant
    REVIEW/pack_stage.json, sans dire de quelle campagne ni de quelle VOD. C'etait
    le pack de PREME_202611 presente comme l'etat courant.
    """
    lignes, mal = dernier_runs()
    if mal:
        return "Etat impossible : %s" % mal

    import campagnes
    import prochaine
    active = campagnes.actif()
    nom = campagnes.nom_de(active) if active else None
    entete = []
    if active:
        entete.append("Campagne active : %s (token %s)" % (nom, active.get("token")))
    else:
        entete.append("Campagne active : AUCUNE")

    if PACK.exists():
        try:
            pack = json.loads(PACK.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pack = {}
        etat_pack = prochaine.pack_de(active)
        provenance = pack.get("campagne") or "sans campagne declaree"
        vod = pack.get("vod") or "VOD inconnue"
        if etat_pack == "present":
            entete.append("Pack du siege ACTUEL : %d assets (token %s, %s)" % (
                len(pack.get("assets") or []), pack.get("pack_token") or "?", vod))
        else:
            entete.append("Pack present : %d assets — mais il appartient a %s : "
                          "il n'est PAS le siege actuel" % (
                              len(pack.get("assets") or []), provenance))
    else:
        entete.append("Aucun pack de siege : le siege n'a pas encore abouti")
    return "\n".join(entete) + "\n\n" + "\n".join(lignes)


def cmd_clips(arguments, chat_id):
    if not RAPPORT_RENDU.exists():
        return "Aucun rapport de rendu commite : lance /rendu, puis /clips."
    d = json.loads(RAPPORT_RENDU.read_text(encoding="utf-8"))
    rendus = d.get("rendus") or []
    if not rendus:
        return "Le rapport de rendu ne porte aucun livrable."
    return "%d livrable(s) :\n%s" % (len(rendus), "\n".join("  " + r for r in rendus))


def cmd_rapport(arguments, chat_id):
    clip = (arguments or "").strip().upper()
    if not clip:
        return "Quel clip ? /rapport A01"
    morceaux = []
    for chemin, quoi in ((RACINE / "REVIEW" / "render" / "%s.json" % clip.lower(), "rendu"),
                         (RACINE / "REVIEW" / "synchro" / ("%s.json" % clip.lower()), "synchro")):
        if chemin.exists():
            d = json.loads(chemin.read_text(encoding="utf-8"))
            if quoi == "synchro":
                morceaux.append("synchro : decalage %s s, derive %s s, verdict %s" % (
                    d.get("decalage_retenu_s"), d.get("derive_par_mot_s"), d.get("verdict")))
            else:
                morceaux.append("rendu : %s" % json.dumps(d, ensure_ascii=False)[:300])
    if not morceaux:
        return ("Aucun rapport commite pour %s. Les mesures existent dans les artefacts "
                "du run, pas encore dans le depot : dis-moi si tu veux que le rendu les "
                "commite." % clip)
    return "%s\n%s" % (clip, "\n".join(morceaux))


def cmd_campagne(arguments, chat_id):
    """La campagne active, son etat, son activation. Une seule active a la fois."""
    return commandes_campagne.repondre_campagne(arguments)


def cmd_directive(arguments, chat_id):
    """Recoit un bloc et met chaque information a sa place. Une cle inconnue = refus."""
    return commandes_campagne.repondre_directive(arguments)


def cmd_guide(arguments, chat_id):
    """Le guide : forme exacte, effet, exemple. `/guide <section>` pour le detail."""
    return guide.repondre(arguments)


def cmd_watermark(arguments, chat_id):
    """Voir le watermark, ou le remplacer avec une image envoyee et sa legende."""
    fichier_id = os.environ.get("TELEGRAM_FICHIER_ID") or ""
    if not fichier_id:
        return watermark.etat()
    try:
        recu = watermark.telecharger(fichier_id)
        nom = (arguments or "").strip() or None
        info = watermark.poser(recu, nom=nom)
    except watermark.Refus as e:
        return "REFUS : %s. Le watermark precedent reste en place." % e
    return ("Watermark pose : %s (%s, %.1f Ko). Remplace : %s."
            % (info["fichier"], info["format"], info["octets"] / 1024,
               info["ancien"] or "aucun"))


def cmd_lancer(arguments, chat_id):
    """Ouvre une fregate. La porte amont est verifiee AVANT tout declenchement."""
    return lancer.lancer(arguments, verdicts, campagne_du_moment(),
                         url_defaut="https://www.twitch.tv/videos/2909800627")


def cmd_transcripts(arguments, chat_id):
    """D'ou vient chaque transcript : lien de VOD, mots, empreinte verifiee.

    Un transcript sans provenance n'est pas 'probablement bon', il est d'origine
    inconnue — et cette commande le dit sans detour.
    """
    import sys as _sys
    _sys.path.insert(0, str(RACINE / "FR_A_CERVEAU" / "SF_05_VOX" / "CODEBASE"))
    import provenance
    return provenance.lister()


def cmd_selection(arguments, chat_id):
    """Repondre a la question que le projet pose sur la selection M1.

    Le projet demande, l'operateur repond, le projet trace : c'est la seule facon de
    franchir la porte `selection_approved`. Sans cette commande, il fallait passer
    par les Actions du depot — donc la question restait sans reponse possible.
    """
    reponse = (arguments or "").strip().lower()
    if reponse not in ("oui", "non", "ok", "refus"):
        # sans reponse : on MONTRE la selection. On ne peut pas valider ce qu'on ne voit pas.
        import selection_vue
        vue = selection_vue.vue()
        if vue:
            return vue
        return ("Aucune selection en attente. Forme : /selection oui  ou  /selection non")
    oui = reponse in ("oui", "ok")
    chemin = RACINE / "ARCHIVUM" / "demande" / "pending" / "selection.json"
    vod = None
    if chemin.exists():
        try:
            vod = (json.loads(chemin.read_text(encoding="utf-8")).get("payload") or {}).get("vod")
        except json.JSONDecodeError:
            vod = None
    # on trace la reponse AVANT de declencher : si le declenchement echoue, la
    # decision de l'operateur existe quand meme
    answers = RACINE / "ARCHIVUM" / "demande" / "answers.json"
    try:
        d = json.loads(answers.read_text(encoding="utf-8")) if answers.exists() else {}
    except json.JSONDecodeError:
        d = {}
    d.setdefault("answers", {})
    d["answers"]["selection"] = {"selection_approved": oui, "par": "operateur",
                                 "quand": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    answers.parent.mkdir(parents=True, exist_ok=True)
    answers.write_text(json.dumps(d, ensure_ascii=False, indent=2) + NL, encoding="utf-8")

    code, corps = api("/repos/%s/actions/workflows/murus_siege.yml/dispatches" % DEPOT,
                      "POST", {"ref": "v2", "inputs": {
                          "vod_url": vod or "",
                          "platform": "youtube_shorts",
                          "selection_approved": "oui" if oui else "non"}})
    if code not in (204, 200):
        return ("Reponse enregistree (selection_approved = %s), mais le declenchement a "
                "echoue (HTTP %s). Relance avec /lancer siege <url>." % (oui, code))
    return ("Selection %s enregistree et siege relance%s."
            % ("VALIDEE" if oui else "REFUSEE", (" sur " + vod) if vod else "")) + NL +            "Suis avec /etat ; le bot annoncera la suite."


def campagne_du_moment():
    """Le nom de la campagne active. None si aucune : on ne retombe sur AUCUN defaut."""
    try:
        import campagnes
        c = campagnes.actif()
    except Exception:  # noqa: BLE001
        return None
    if not c:
        return None
    for nom, entree in campagnes.charger()["campagnes"].items():
        if entree.get("token") == c.get("token"):
            return nom
    return None


def cmd_parcours(arguments, chat_id):
    """Montre la chaine et dit ce qui attend un acte de l'operateur."""
    lignes = []
    attente = None
    campagne = campagne_du_moment()
    if campagne is None:
        return ("Aucune campagne active : declare-en une, puis active-la. "
                "/campagne nouvelle <nom> <star> [dir]")
    lignes.append("Campagne : %s" % campagne)
    for mode in ("non-live", "live"):
        lignes.append("— mode %s" % mode)
        for l in verdicts.etat(campagne, mode):
            marque = {"valide": "OK", "refuse": "REFUS"}.get(l["verdict"], "...")
            lignes.append("  %-10s %-6s %s" % (l["fregate"], marque, l["sortie"] or ""))
            if attente is None and l["verdict"] == "en_attente":
                attente = (mode, l["fregate"])
    try:
        d = prochaine.calculer()
        lignes.append("")
        lignes.append("-> ensuite : %s  (%s)" % (d["commande"], d["raison"]))
    except Exception:  # noqa: BLE001
        if attente:
            lignes.append("")
            lignes.append("Prochain acte : /verdict %s valide  (mode %s)"
                          % (attente[1], attente[0]))
    return chr(10).join(lignes)


AIDE_VERDICT = ("Forme attendue : /verdict <fregate> valide|refuse [sortie] [motif].\n"
                "Fregates non-live : siege, look, postprod, rendu, livraison.\n"
                "Fregates live : siege, vive, livraison.")


def cmd_verdict(arguments, chat_id):
    """Ton acte : /verdict <fregate> valide|refuse [sortie] [motif]"""
    morceaux = (arguments or "").split()
    if len(morceaux) < 2:
        return (AIDE_VERDICT)
    fregate, decision = morceaux[0].lower(), morceaux[1].lower()
    mode = "live" if fregate == "vive" else "non-live"
    reste = morceaux[2:]
    if reste and (":" in reste[0] or reste[0].startswith(("pack", "run"))):
        sortie, motif = reste[0], " ".join(reste[1:])
    else:
        sortie, motif = sortie_par_defaut(fregate), " ".join(reste)
    try:
        campagne = campagne_du_moment()
        if campagne is None:
            return "Aucune campagne active : un verdict sans campagne ne veut rien dire."
        ligne = verdicts.enregistrer(campagne, fregate, decision, sortie, motif, mode=mode)
    except verdicts.Refus as e:
        return "Acte refuse : %s" % e
    prochain = None
    for l in verdicts.etat(campagne, mode):
        if l["verdict"] == "en_attente":
            prochain = l
            break
    return "Acte enregistre : %s %s sur %s. Prochain : %s" % (
        ligne["fregate"], ligne["verdict"], ligne["sortie"],
        (prochain or {}).get("fregate") or "chaine complete")


def sortie_par_defaut(fregate):
    """La sortie sur laquelle porte le verdict, quand l'operateur ne la tape pas."""
    if fregate == "siege" and PACK.exists():
        return "pack:%s" % (json.loads(PACK.read_text(encoding="utf-8")).get("pack_token") or "?")
    return {
        "look": "codex:render", "postprod": "codex:postprod",
        "rendu": "run:dernier", "vive": "run:dernier", "livraison": "run:dernier",
    }.get(fregate, "sortie:?")


def cmd_vive(arguments, chat_id):
    """Mode live : coupe par le moteur, sans titre ni sous-titres."""
    assets = (arguments or "").replace(" ", "") or "A01,A02,A03,A04,A05"
    code, d = api("/repos/%s/actions/workflows/v2_vive.yml/dispatches" % DEPOT,
                  methode="POST", corps={"ref": "v2", "inputs": {
                      "vod": "https://www.twitch.tv/videos/2909800627",
                      "assets": assets}})
    if code == 204:
        return ("Coupe par le moteur lancee (%s), mode live : pas de titre, pas de "
                "sous-titres, pas de glow. Suis avec /etat." % assets)
    return "Vive refuse par GitHub (HTTP %s) : %s" % (code, json.dumps(d)[:200])


def cmd_rendu(arguments, chat_id):
    """Lance les 9 clips. Pas de serrure : l'operateur l'a refusee explicitement."""
    code, d = api("/repos/%s/actions/workflows/murus_rendu.yml/dispatches" % DEPOT,
                  methode="POST", corps={"ref": "v2", "inputs": {
                      "vod_url": "https://www.twitch.tv/videos/2909800627",
                      "nb_clips": "9", "clip_ids": ""}})
    if code == 204:
        return "Rendu lance : 9 clips, ref v2. Tu recevras l'etat avec /etat."
    return "Rendu refuse par GitHub (HTTP %s) : %s" % (code, json.dumps(d)[:200])


WORKFLOWS_FREGATES = {
    "siege": "murus_siege.yml",
    "transcription": "murus_transcribe.yml",
    "synchro": "v2_synchro.yml",
    "vive": "v2_vive.yml",
    "rendu": "murus_rendu.yml",
    "livraison": "murus_v7.yml",
    "test": "murus_tests.yml",
    "elocution": "v2_elocution.yml",
}


def runs_actifs():
    """Les runs en cours ou en file pour les frégates connues."""
    actifs = []
    for fregate, workflow in WORKFLOWS_FREGATES.items():
        code, d = api("/repos/%s/actions/workflows/%s/runs?per_page=5" % (DEPOT, workflow))
        if code != 200 or not isinstance(d, dict):
            continue
        for r in d.get("workflow_runs") or []:
            if r.get("status") in ("in_progress", "queued", "waiting", "pending"):
                actifs.append({"fregate": fregate, "run": r.get("id"),
                               "statut": r.get("status"), "url": r.get("html_url")})
    return actifs


def annuler(fregate, run):
    code, texte = api("/repos/%s/actions/runs/%s/cancel" % (DEPOT, run), methode="POST")
    try:
        import campagnes
        active = campagnes.actif()
        campagnes.noter(acte="annule", fregate=fregate, run=run,
                        campagne=(active or {}).get("star"), http=code)
    except Exception:  # noqa: BLE001 - le journal ne doit jamais empecher l'arret
        pass
    return code, texte


def cmd_stop(arguments, chat_id):
    """Sans argument : montre ce qui tourne. Avec : arrete une fregate ou un run.

    Arreter est reversible et ne coute rien : pas de phrase a taper. La publication,
    elle, exige une phrase, parce qu'un post ne se retire pas.
    """
    morceaux = (arguments or "").split()
    if not morceaux:
        actifs = runs_actifs()
        if not actifs:
            return "Rien ne tourne. /parcours pour voir ou en est la chaine."
        lignes = ["Ce qui tourne :"]
        for a in actifs:
            lignes.append("  %-14s run %s (%s)" % (a["fregate"], a["run"], a["statut"]))
        lignes.append("")
        lignes.append("Pour arreter : /stop <fregate>  ou  /stop <run_id>  ou  /stop tout")
        return NL.join(lignes)

    cible = morceaux[0].lower()
    if cible == "tout":
        actifs = runs_actifs()
        if not actifs:
            return "Rien ne tourne : rien a arreter."
        resultats = []
        for a in actifs:
            code, _ = annuler(a["fregate"], a["run"])
            resultats.append("  %s (%s) : HTTP %s" % (a["fregate"], a["run"], code))
        return "Arret demande :" + NL + NL.join(resultats)

    if cible in WORKFLOWS_FREGATES:
        actifs = [a for a in runs_actifs() if a["fregate"] == cible]
        if not actifs:
            return "Aucun run de %s en cours." % cible
        code, _ = annuler(cible, actifs[0]["run"])
        return "Arret demande pour %s (run %s) : HTTP %s." % (cible, actifs[0]["run"], code)

    if cible.isdigit():
        code, _ = annuler("run", cible)
        return "Arret demande pour le run %s : HTTP %s." % (cible, code)

    return ("Je ne connais pas %s. Fregates : %s — ou un run_id, ou tout."
            % (cible, ", ".join(sorted(WORKFLOWS_FREGATES))))


def cmd_brief(arguments, chat_id):
    """La vue COMPLETE de la lecture : chaque regle avec sa citation, et le bloc.

    Le resume court tient sur un telephone mais ne permet pas de controler ; ici on
    montre tout, y compris le bloc exact que `OK` appliquera.
    """
    import commandes_campagne as cc
    import brief as lecteur_brief
    brouillon = cc._lire_brouillon()
    if not brouillon:
        return "Aucun brouillon : colle ton brief avec /directive, je le lirai d'abord."
    detail = lecteur_brief.detail_lisible(brouillon)
    if len(detail) > 3800:
        detail = detail[:3800] + NL + "... (tronque : le bloc entier est dans le depot)"
    return detail


def cmd_diag(arguments, chat_id):
    """Sonde le modele de lecture de brief : panne silencieuse impossible.

    Elle envoie une demande minuscule et rapporte la reponse EXACTE (code, corps
    d'erreur). Sert a distinguer une cle morte d'un modele inexistant ou d'une
    requete refusee.
    """
    import brief as lecteur_brief
    import os
    cle = os.environ.get("NVIDIA_API_KEY", "")
    modele = os.environ.get("NVIDIA_MODEL") or lecteur_brief.MODELE_DEFAUT
    if not cle:
        return "NVIDIA_API_KEY absente du runner : la lecture de brief ne peut pas marcher."
    try:
        texte, usage = lecteur_brief.appeler_modele(
            "Reponds exactement : OK", modele, cle, timeout=40)
    except (ValueError, OSError) as e:
        return ("Diagnostic : ECHEC sur %s" % modele) + NL + str(e)[:600]
    return ("Diagnostic : le modele repond." + NL + "modele : %s" % modele) + NL +            ("max_tokens retenu : %s" % usage.get("max_tokens")) + NL +            ("reponse : %s" % str(texte)[:120])


def cmd_bib(arguments, chat_id):
    """Ce que la lecture du brief a REFUSE de poser, et pourquoi.

    `/bib` sert a verifier la lecture : chaque element abandonne est une valeur qui
    n'a pas de citation litterale dans le brief. C'est la preuve qu'aucune donnee
    inventee n'a ete posee.
    """
    import commandes_campagne as cc
    brouillon = cc._lire_brouillon()
    if not brouillon:
        return "Aucun brouillon : colle un brief avec /directive, je le lirai d'abord."
    abandons = brouillon.get("abandons") or []
    if not abandons:
        return "Tout ce qui a ete lu avait sa citation. Rien d'abandonne."
    lignes = ["Ce que je n'ai PAS pose (%d) :" % len(abandons)]
    for a in abandons:
        lignes.append("  %s : %s" % (a.get("champ"), str(a.get("valeur"))[:70]))
        lignes.append("     %s" % a.get("raison"))
    return NL.join(lignes)


def cmd_publier(arguments, chat_id):
    # Honnete : la publication n'est pas branchee, et le dire vaut mieux que simuler.
    return ("Publication non branchee : aucun jeton YouTube/Instagram valide n'a ete "
            "obtenu. Phrase recue : %s. Rien n'a ete programme." % (arguments or "-"))


COMMANDES = {
    "/guide": cmd_guide, "/guides": cmd_guide,
    "/campagne": cmd_campagne, "/directive": cmd_directive,
    "/watermark": cmd_watermark,
    "/lancer": cmd_lancer, "/etat": cmd_etat, "/clips": cmd_clips, "/rapport": cmd_rapport,
    "/parcours": cmd_parcours, "/verdict": cmd_verdict, "/vive": cmd_vive,
    "/rendu": cmd_rendu, "/stop": cmd_stop, "/publier": cmd_publier,
    "/bib": cmd_bib, "/brief": cmd_brief, "/diag": cmd_diag,
    "/selection": cmd_selection, "/transcripts": cmd_transcripts,
}


def main(argv=None):
    ap = argparse.ArgumentParser(description="execute une commande Telegram MURUS")
    ap.add_argument("--commande", required=True)
    ap.add_argument("--arguments", default="")
    ap.add_argument("--arguments-fichier", default="",
                    help="fichier contenant le texte de l'operateur (guillemets et "
                         "tirets compris) : la voie sure pour un brief colle")
    ap.add_argument("--update-id", default="")
    ap.add_argument("--chat-id", default=None)
    ap.add_argument("--fichier-id", default="")
    args = ap.parse_args(argv)
    if args.arguments_fichier:
        try:
            args.arguments = Path(args.arguments_fichier).read_text(encoding="utf-8")
        except OSError as e:
            print("[NUNTIUS] arguments illisibles : %s" % e, file=sys.stderr)
            return 2

    if args.fichier_id:
        os.environ["TELEGRAM_FICHIER_ID"] = args.fichier_id
    chat_id = args.chat_id or os.environ.get("TELEGRAM_OPERATEUR_ID")
    if deja_vu(args.update_id):
        print("[NUNTIUS] update_id %s deja traite : ignore (rejeu impossible)" % args.update_id)
        noter(commande=args.commande, update_id=args.update_id, chat_id=chat_id,
              effet="rejeu_ignore", resultat="ignore")
        return 0

    fonction = COMMANDES.get(args.commande)
    if fonction is None:
        reponse = "Commande non cablee cote projet : %s" % args.commande
        noter(commande=args.commande, arguments=args.arguments, update_id=args.update_id,
              chat_id=chat_id, effet="refus", resultat=reponse)
        dire(reponse, chat_id)
        return 0

    reponse = fonction(args.arguments, chat_id)

    # « -> ensuite : ... » en fin de message. On ne radote pas : si la meme etape a
    # deja ete annoncee il y a moins de 30 minutes, on la repete quand meme sur les
    # commandes de lecture (/parcours, /etat) qui sont justement la pour ca.
    if "-> ensuite" not in reponse:
        try:
            avec_runs = args.commande in ("/etat", "/parcours", "/clips", "/campagne")
            ligne, cle = prochaine.ligne(runs=runs_actifs if avec_runs else None)
            # /parcours est LA commande de navigation : elle dit toujours la suite.
            # Ailleurs, on ne radote pas : meme etape + moins de 30 minutes = silence.
            if args.commande == "/parcours" or not prochaine.deja_dite(cle):
                reponse = reponse + NL + NL + ligne
                prochaine.marquer(cle)
        except Exception as e:  # noqa: BLE001 - une boussole cassee ne doit pas bloquer
            print("[NUNTIUS] prochaine etape indisponible : %s" % e)

    envoye = dire(reponse, chat_id)
    noter(commande=args.commande, arguments=args.arguments, update_id=args.update_id,
          chat_id=chat_id, effet="execute", resultat="ok" if envoye else "non_envoye",
          reponse=reponse[:400])
    print("[NUNTIUS] %s -> %s" % (args.commande, "repondu" if envoye else "echec envoi"))
    # le texte de la reponse reste dans le log du run : sans ca, un diagnostic
    # n'est lisible que sur le telephone, et une panne ne se documente pas.
    print("[NUNTIUS] reponse :" + NL + (reponse or ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
