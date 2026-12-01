"""Commandes /campagne et /directive — la campagne et ses declarations.\n\n/campagne                      l'etat : quelle campagne est active, lesquelles existent\n/campagne <NOM_CAMPAGNE> <TOKEN>       l'etat detaille de cette campagne\n/campagne <NOM_CAMPAGNE> <TOKEN> go    activer (et desactiver les autres dans le meme geste)\n/campagne <NOM_CAMPAGNE> <TOKEN> nogo  desactiver\n\n/directive                     ce qui est declare, et ce qui manque\n/directive <bloc cle: valeur>  appliquer un bloc, chaque info a sa place\n"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "SF_01_VIGILIA" / "CODEBASE"))

NL = chr(10)          # saut de ligne, sans piege d'echappement
import campagnes  # noqa: E402
import directives  # noqa: E402
import brief as lecteur_brief  # noqa: E402

AIDE_CAMPAGNE = (
    "/campagne — la campagne active\n"
    "/campagne <NOM_CAMPAGNE> <TOKEN> — l'etat de cette campagne\n"
    "/campagne <NOM_CAMPAGNE> <TOKEN> go — l'activer (une seule active a la fois)\n"
    "/campagne <NOM_CAMPAGNE> <TOKEN> nogo — la desactiver\n"
    "/campagne nouvelle <NOM_CAMPAGNE> <STAR> dir — NOUVELLE campagne, MEME directive (seule la VOD change)\n"
    "/campagne nouvelle <NOM_CAMPAGNE> <STAR> — campagne NEUVE : sa directive reste a declarer")

AIDE_DIRECTIVE = (
    "/directive — ce qui est declare et ce qui manque\n"
    "/directive puis un bloc, une info par ligne :\n"
    "  plateformes: youtube_shorts, instagram_reels\n"
    "  requirements: Preme point focal | watermark visible\n"
    "  taux: 0.6\n  budget: 2500\n  financee: oui\n  compte: 42\n  focus: oui")


def repondre_campagne(arguments, source="telegram"):
    morceaux = (arguments or "").split()
    if not morceaux:
        return campagnes.etat_lisible()

    if morceaux[0].lower() == "nouvelle":
        if len(morceaux) < 2:
            return AIDE_CAMPAGNE
        # /campagne nouvelle <NOM_CAMPAGNE> <STAR> [dir] [token]
        nom_campagne = morceaux[1]
        reste = morceaux[2:]
        meme = any(m.lower() == "dir" for m in reste)
        libres = [m for m in reste if m.lower() != "dir"]
        star = libres[0] if libres else None
        token = libres[1] if len(libres) > 1 else None
        try:
            c = campagnes.creer(nom_campagne, star=star, token=token, meme_directive=meme)
        except campagnes.Refus as e:
            return ("REFUS : %s" % e) + NL + "  -> /guide flux"
        if meme:
            texte = ("Campagne %s ACTIVE (star %s, token %s), MEME directive : "
                     "seule la VOD change." % (nom_campagne, c["star"], c["token"]))
            return texte + NL + "  -> ensuite : /lancer siege <url>"
        texte = ("Campagne %s ACTIVE (star %s, token %s), directive NEUVE."
                 % (nom_campagne, c["star"], c["token"]))
        return (texte + NL +
                "  -> ensuite : colle ton bloc ton brief entier, "
                "puis /lancer siege <url>")

    if morceaux[0].lower() == "supprimer":
        # /campagne supprimer <NOM> <TOKEN> SUPPRIMER CAMPAGNE <NOM>
        if len(morceaux) < 3:
            return AIDE_CAMPAGNE
        nom = morceaux[1]
        token = morceaux[2]
        phrase = " ".join(morceaux[3:])
        try:
            r = campagnes.supprimer(nom, token, phrase or "SUPPRIMER CAMPAGNE %s"
                                    % nom.upper().replace(" ", "_"))
        except campagnes.Refus as e:
            return ("REFUS : %s" % e) + NL +                    "  -> la forme exacte : /campagne supprimer %s %s SUPPRIMER CAMPAGNE %s" % (
                       nom, token, nom.upper().replace(" ", "_"))
        lignes = ["Campagne %s SUPPRIMEE." % r["campagne"]]
        if r["emporte"]:
            lignes.append("Emporte : %s" % ", ".join(r["emporte"]))
        else:
            lignes.append("Rien d'autre n'etait attache.")
        if r["artefacts_a_nettoyer"]:
            lignes.append("Artefacts a nettoyer : %s" % ", ".join(r["artefacts_a_nettoyer"]))
        lignes.append("Le journal garde la trace de la suppression.")
        return NL.join(lignes)

    reference = morceaux[0]
    token = morceaux[1] if len(morceaux) > 1 and morceaux[1].lower() not in ("go", "nogo") else None
    intention = morceaux[-1].lower() if len(morceaux) > 1 else ""

    try:
        c = campagnes.resoudre(reference if not token else token)
    except campagnes.Refus:
        # on accepte aussi "star token" : la star par son nom, le token pour prouver
        cible = None
        try:
            candidat = campagnes.resoudre(reference)
            if token and candidat.get("token") != token.lower():
                return ("Le token ne correspond pas a cette campagne. Refus : un token "
                        "prouve l'identite de la campagne.")
            cible = candidat
        except campagnes.Refus as e:
            return ("REFUS : %s" % e) + NL + "  -> /guide flux"
        c = cible

    if intention == "go":
        c, desactivees = campagnes.activer(c["token"], par=source)
        texte = "Campagne ACTIVE : %s (token %s)." % (c["star"], c["token"])
        if desactivees:
            texte += " Desactivees : %s." % ", ".join(desactivees)
        return (texte + NL +
                "  -> ensuite : /watermark (si pas encore pose), puis /lancer siege <url>")
    if intention == "nogo":
        c = campagnes.desactiver(c["token"], par=source)
        return "Campagne desactivee : %s (token %s). Aucune campagne active si c'etait la derniere." % (
            c["star"], c["token"])

    return ("Campagne %s — star %s, token %s, statut %s, campagne %s\nPlateformes : %s"
            % (c["star"], c["star"], c["token"], c.get("statut") or "?",
               c.get("campaign_id") or "?", ", ".join(c.get("platforms") or []) or "-"))


def _directive_courante():
    """Le fichier de directive de la campagne ACTIVE.

    Defaut corrige : tout bloc s'ecrivait dans la directive PARTAGEE
    (`ARCHIVUM/campaign/campaign_directive.json`), celle de PREME_202611. Appliquer
    le brief d'AISHAH_202611 aurait donc ecrase les regles de Preme. Une campagne
    creee sans `dir` a SA directive (`meme_directive: false`) ; c'est elle qu'on ecrit.
    """
    c = campagnes.actif()
    if not c:
        return None
    if c.get("meme_directive") is False and c.get("directive"):
        return campagnes.RACINE / str(c["directive"])
    return None


def _marquer_prete():
    """Une directive APPLIQUEE rend la campagne prete.

    Sans ce marquage elle restait "a declarer" pour toujours : la boussole repetait
    la meme demande alors que la directive etait deja posee. (Perdu une fois par un
    `git reset --hard` : cette fois il est verifie par une porte.)
    """
    try:
        campagnes.marquer_directive_prete()
    except campagnes.Refus:
        pass  # aucune campagne active : il n'y a rien a marquer


def _chemin_brouillon():
    c = campagnes.actif()
    if not c:
        return None
    return campagnes.RACINE / "ARCHIVUM" / "campaign" / ("brouillon_%s.json" % c["token"])


def _lire_brouillon():
    chemin = _chemin_brouillon()
    if not chemin or not chemin.exists():
        return None
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _proposer_brief(texte):
    """Le brief colle tel quel -> un brouillon. RIEN n'est pose."""
    try:
        lus = lecteur_brief.lire(texte)
    except (ValueError, OSError) as e:
        return ("Je n'ai pas pu lire ton brief : %s" % e) + NL +                "Rien n'a ete pose. Envoie un bloc cle: valeur, ou renvoie le brief."
    chemin = _chemin_brouillon()
    if chemin:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(json.dumps(lus, ensure_ascii=False, indent=2), encoding="utf-8")
    return lecteur_brief.resume_lisible(lus)


def repondre_directive(arguments, source="telegram"):
    bloc = (arguments or "").strip()
    if not bloc:
        brouillon = _lire_brouillon()
        if brouillon:
            return ("Brouillon en attente (lecture de ton brief)." + NL +
                    lecteur_brief.resume_lisible(brouillon))
        texte, manques = directives.resume(directe=_directive_courante())
        return texte + NL + NL + "Rien n'est applique : envoie /directive suivi d'un bloc, "                "ou colle ton brief entier."

    # 0. raccourcis de lecture. `/brief` et `/bib` existent comme commandes, mais le
    # relais Telegram deploye n'accepte que les noms qu'il connait : tant qu'il n'est
    # pas redeploye, /directive brief et /directive bib passent, eux, toujours.
    court = bloc.lower().strip()
    if court in ("brief", "detail", "bib", "bloc"):
        brouillon = _lire_brouillon()
        if not brouillon:
            return "Aucun brouillon : colle ton brief avec /directive, je le lirai d'abord."
        if court in ("bib",):
            abandons = brouillon.get("abandons") or []
            if not abandons:
                return "Tout ce qui a ete lu avait sa citation. Rien d'abandonne."
            lignes = ["Ce que je n'ai PAS pose (%d) :" % len(abandons)]
            for a in abandons:
                lignes.append("  %s : %s" % (a.get("champ"), str(a.get("valeur"))[:70]))
                lignes.append("     %s" % a.get("raison"))
            return NL.join(lignes)
        if court == "bloc":
            return lecteur_brief.bloc_lisible(brouillon)
        return lecteur_brief.detail_lisible(brouillon)

    # 1. valider la lecture
    if bloc.upper() in ("OK", "OUI", "VALIDE"):
        brouillon = _lire_brouillon()
        if not brouillon:
            return "Aucun brouillon a appliquer. Colle ton brief, je le lirai d'abord."
        try:
            jour = directives.appliquer(brouillon["bloc"], source=source,
                                        directe=_directive_courante())
            _marquer_prete()
        except directives.Refus as e:
            return "REFUS : %s. Rien n'a ete applique." % e
        _chemin_brouillon().unlink()
        lignes = ["%d information(s) posee(s) depuis ton brief :" % len(jour)]
        for ligne in jour:
            lignes.append("  %s -> %s" % (ligne["cle"], ligne["valeur"]))
        texte, manques = directives.resume(directe=_directive_courante())
        lignes.extend(["", texte])
        return NL.join(lignes)

    if bloc.lower().startswith("corriger"):
        brouillon = _lire_brouillon()
        if not brouillon:
            return "Aucun brouillon a corriger. Colle ton brief d'abord."
        correction = bloc[len("corriger"):].strip()
        if ":" not in correction:
            return "Forme attendue : corriger <cle>: <valeur> (exemple : corriger focus: oui)"
        cle, valeur = correction.split(":", 1)
        cle, valeur = cle.strip().lower(), valeur.strip()
        lignes = [l for l in (brouillon.get("bloc") or "").splitlines() if l.strip()]
        for i, ligne in enumerate(lignes):
            if ligne.lower().startswith(cle + ":"):
                lignes[i] = "%s: %s" % (cle, valeur)
                break
        else:
            lignes.append("%s: %s" % (cle, valeur))
        brouillon["bloc"] = chr(10).join(lignes)
        _chemin_brouillon().write_text(json.dumps(brouillon, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        return ("Corrige : %s = %s" % (cle, valeur)) + NL + NL + "Bloc propose :" + NL +                brouillon["bloc"] + NL + NL + "Tape OK pour enregistrer."

    # 2. un bloc cle: valeur s'applique directement
    try:
        jour = directives.appliquer(bloc, source=source,
                                    directe=_directive_courante())
        _marquer_prete()
    except directives.Refus as e:
        # 3. ca ressemble a un brief colle : on le LIT au lieu de refuser
        if len(bloc) > 150 or "#" in bloc or "- " in bloc:
            return _proposer_brief(bloc)
        return "REFUS : %s. Rien n'a ete applique." % e
    lignes = ["%d information(s) posee(s) :" % len(jour)]
    for ligne in jour:
        lignes.append("  %s -> %s" % (ligne["cle"], ligne["valeur"]))
    texte, manques = directives.resume(directe=_directive_courante())
    lignes.extend(["", texte])
    return NL.join(lignes)
