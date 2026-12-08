#!/usr/bin/env python3
"""EnkiFlux : contrôle des fichiers produits par la collecte, avant publication.

Usage : python scripts/verify.py data.json archive.json versions.json
  (seuls les fichiers passés en argument sont contrôlés)

Chaque fichier est comparé à sa version publiée (git HEAD). Un fichier invalide est remis
dans son état publié (il n'est donc pas publié) et le script se termine en erreur, après
avoir contrôlé les autres : un problème sur les articles n'empêche pas de publier les versions.

Contrôles :
  data.json      JSON valide, 5 rubriques, au moins 10 articles, champs requis, URL https,
                 dates des 10 derniers jours (ou du mois), pas de doublon dans une rubrique, date de mise à jour = aujourd'hui
  archive.json   JSON valide, aucune perte : chaque article publié auparavant est toujours là
  versions.json  JSON valide, au moins autant d'outils qu'avant, versions au format x.y.z,
                 champs requis des changements et des retraits
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

TODAY = datetime.now(ZoneInfo("America/Toronto")).date()
SEMVER = re.compile(r"\d+\.\d+\.\d+")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def published(path):
    """Contenu publié (git HEAD) du fichier, ou None s'il n'existe pas encore."""
    r = subprocess.run(["git", "show", f"HEAD:{path}"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None


def https(u):
    p = urlparse(u or "")
    return p.scheme == "https" and bool(p.hostname)


def check_data(d, old):
    errs = []
    topics = d.get("topics") or []
    if len(topics) < 5:
        errs.append(f"{len(topics)} rubriques au lieu de 5")
    total = 0
    oldest = TODAY - timedelta(days=10)
    months = {TODAY.strftime("%Y-%m"), (TODAY.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")}
    for t in topics:
        seen = set()  # un même article peut figurer dans deux rubriques, pas deux fois dans la même
        for it in t.get("items", []):
            total += 1
            where = f"{t.get('id')} : {str(it.get('t', ''))[:50]}"
            if not all(isinstance(it.get(k), str) and it[k].strip() for k in ("t", "u", "s", "d", "x")):
                errs.append(f"champ manquant ({where})")
                continue
            if not https(it["u"]):
                errs.append(f"URL invalide ({where})")
            if it["u"] in seen:
                errs.append(f"doublon ({where})")
            seen.add(it["u"])
            if DAY.fullmatch(it["d"]):
                day = datetime.strptime(it["d"], "%Y-%m-%d").date()
                if day > TODAY or day < oldest:
                    errs.append(f"date hors fenêtre {it['d']} ({where})")
            elif it["d"] not in months:
                errs.append(f"date invalide {it['d']} ({where})")
    if total < 10:
        errs.append(f"seulement {total} articles")
    if d.get("updated") != TODAY.isoformat():
        errs.append(f"date de mise à jour {d.get('updated')} au lieu de {TODAY}")
    return errs, f"{total} articles"


def check_archive(d, old):
    errs = []
    now = {it.get("u") for items in (d.get("topics") or {}).values() for it in items}
    if old:
        lost = [it.get("u") for items in (old.get("topics") or {}).values() for it in items if it.get("u") not in now]
        if lost:
            errs.append(f"{len(lost)} articles archivés perdus (ex. {lost[0]})")
    return errs, f"{len(now)} articles archivés"


def check_versions(d, old):
    errs = []
    tools = d.get("tools") or []
    if old and len(tools) < len(old.get("tools") or []):
        errs.append(f"{len(tools)} outils au lieu de {len(old['tools'])}")
    if not tools:
        errs.append("aucun outil")
    for t in tools:
        v = (t.get("latest") or {}).get("v", "")
        if not SEMVER.fullmatch(v) or not https((t.get("latest") or {}).get("u")):
            errs.append(f"version invalide pour {t.get('id')} : {v!r}")
    for e in d.get("events") or []:
        if not (e.get("tool") and SEMVER.fullmatch(e.get("v", "")) and DAY.fullmatch(e.get("d", "")) and e.get("k")):
            errs.append(f"changement incomplet : {e.get('tool')} {e.get('v')}")
    for r in d.get("retirements") or []:
        if not (r.get("id") and r.get("t") and https(r.get("u")) and DAY.fullmatch(r.get("d", ""))):
            errs.append(f"retrait incomplet : {str(r.get('t'))[:50]}")
    return errs, f"{len(tools)} outils, {len(d.get('events') or [])} changements, {len(d.get('retirements') or [])} retraits"


CHECKS = {"data.json": check_data, "archive.json": check_archive, "versions.json": check_versions}


def main(paths):
    failed = []
    for path in paths:
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            errs, info = CHECKS[path](d, published(path))
        except Exception as e:
            errs, info = [f"illisible : {e}"], ""
        if errs:
            failed.append(path)
            print(f"✗ {path} refusé : " + " ; ".join(errs[:5]) + (f" (+{len(errs) - 5})" if len(errs) > 5 else ""), flush=True)
            subprocess.run(["git", "checkout", "HEAD", "--", path], capture_output=True)  # on garde la version publiée
        else:
            print(f"✓ {path} : {info}", flush=True)
    # data.json et archive.json vont ensemble : si l'un est refusé, on ne publie pas l'autre
    if "data.json" in failed and "archive.json" in paths and "archive.json" not in failed:
        subprocess.run(["git", "checkout", "HEAD", "--", "archive.json"], capture_output=True)
        print("  archive.json retenu aussi (va avec data.json)", flush=True)
    if "archive.json" in failed and "data.json" in paths and "data.json" not in failed:
        subprocess.run(["git", "checkout", "HEAD", "--", "data.json"], capture_output=True)
        print("  data.json retenu aussi (va avec archive.json)", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main([p for p in sys.argv[1:] if p in CHECKS])
