"""Commandes /campagne et /directive — la campagne et ses declarations.\n\n/campagne                      l'etat : quelle campagne est active, lesquelles existent\n/campagne <NOM_CAMPAGNE> <TOKEN>       l'etat detaille de cette campagne\n/campagne <NOM_CAMPAGNE> <TOKEN> go    activer (et desactiver les autres dans le meme geste)\n/campagne <NOM_CAMPAGNE> <TOKEN> nogo  desactiver\n\n/directive                     ce qui est declare, et ce qui manque\n/directive <bloc cle: valeur>  appliquer un bloc, chaque info a sa place\n"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "SF_01_VIGILIA" / "CODEBASE"))

NL = chr(10)          # saut de ligne, sans piege d'echappement
import campagnes  # noqa: E402
import directives  # noqa: E402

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
                "  -> ensuite : colle ton bloc (plateformes, taux, budget...), "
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


def repondre_directive(arguments, source="telegram"):
    bloc = (arguments or "").strip()
    if not bloc:
        texte, manques = directives.resume()
        return texte + ("\n\nRien n'est applique : envoie /directive suivi du bloc." if True else "")
    try:
        jour = directives.appliquer(bloc, source=source)
    except directives.Refus as e:
        return "REFUS : %s. Rien n'a ete applique." % e
    lignes = ["%d information(s) posee(s) :" % len(jour)]
    for ligne in jour:
        lignes.append("  %s -> %s" % (ligne["cle"], ligne["valeur"]))
    texte, manques = directives.resume()
    lignes.append("")
    lignes.append(texte)
    return "\n".join(lignes)
