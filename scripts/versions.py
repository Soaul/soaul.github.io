#!/usr/bin/env python3
"""EnkiFlux : suivi des versions IaC et des retraits Azure, sans IA (aucun token consommé).

Sources lues directement :
  - API GitHub Releases : Terraform, providers azurerm, azapi, azuread
  - Flux RSS officiel d'Azure Updates : retraits (catégorie « Retirements ») et changements cassants

Écrit versions.json :
  tools        dernière version stable de chaque outil, et début de la version majeure en cours
  events       changements à surveiller (version majeure, changement cassant, dépréciation,
               note de migration, nouvelle version d'API Azure dans un provider) — 180 jours gardés
  retirements  retraits Azure, avec échéance ; gardés jusqu'à 30 jours après l'échéance

Le flux Azure ne contient que les annonces récentes : les retraits s'accumulent d'un jour à l'autre
dans versions.json. Une source en panne n'efface rien : on garde les données de la veille.

Variables d'environnement :
  GITHUB_TOKEN  (optionnel) relève la limite de l'API GitHub ; fourni par la GitHub Action
"""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

OUT = "versions.json"
TODAY = datetime.now(ZoneInfo("America/Toronto")).date()
EVENT_DAYS = 180          # durée de conservation des changements
RETIRE_GRACE_DAYS = 30    # un retrait reste affiché 30 jours après son échéance
RETIRE_NODATE_DAYS = 365  # retrait sans échéance lisible : gardé un an après l'annonce
AZURE_RSS = "https://www.microsoft.com/releasecommunications/api/v2/azure/rss"

TOOLS = [
    {"id": "terraform", "label": "Terraform", "repo": "hashicorp/terraform",
     "guide": "https://developer.hashicorp.com/terraform/language/upgrade-guides"},
    {"id": "azurerm", "label": "azurerm", "repo": "hashicorp/terraform-provider-azurerm",
     "guide": "https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/guides"},
    {"id": "azapi", "label": "azapi", "repo": "Azure/terraform-provider-azapi",
     "guide": "https://registry.terraform.io/providers/Azure/azapi/latest/docs"},
    {"id": "azuread", "label": "azuread", "repo": "hashicorp/terraform-provider-azuread",
     "guide": "https://registry.terraform.io/providers/hashicorp/azuread/latest/docs"},
]

# Sections des notes de version qui demandent une action
SECTION_KIND = {
    "BREAKING CHANGES": "Changement cassant",
    "BREAKING CHANGE": "Changement cassant",
    "UPGRADE NOTES": "Note de migration",
    "UPGRADE NOTE": "Note de migration",
    "DEPRECATIONS": "Dépréciation",
    "DEPRECATION": "Dépréciation",
    "DEPRECATED": "Dépréciation",
}
KIND_RANK = {"Version majeure": 0, "Changement cassant": 1, "Dépréciation": 2, "Note de migration": 3,
             "Nouvelle version": 4, "Version d'API": 5}
MAX_NOTES = 8

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9
MON = r"(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\.?"


def get(url, accept="application/json"):
    headers = {"User-Agent": "enkiflux-versions", "Accept": accept}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = "Bearer " + token
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == 2:
                raise RuntimeError(f"{url} : {e}")
            time.sleep(5 * (attempt + 1))


# ---------- versions ----------

def semver(tag):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag.strip())
    return tuple(map(int, m.groups())) if m else None


def strip_md(s):
    s = re.sub(r"\s*\(\[#\d+\]\([^)]*\)\)", "", s)        # ([#123](lien))
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)        # [texte](lien)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    return s.strip()


def parse_notes(body):
    """Renvoie {genre: [lignes]} pour les sections à surveiller, et les mises à jour de version d'API."""
    found, api, section = {}, [], None
    for raw in (body or "").splitlines():
        line = raw.strip()
        # titre de section : « BREAKING CHANGES: », « ## Previous Releases »… (un titre inconnu ferme la section)
        head = re.fullmatch(r"#*\s*([A-Za-z][A-Za-z \-]+?)\s*:?", line)
        if head and len(line) < 40 and (line.startswith("#") or line.endswith(":")):
            section = head.group(1).strip().upper()
            continue
        if not re.match(r"[*-]\s", line):
            continue
        text = strip_md(re.sub(r"^[*-]\s+", "", line))
        if not text or re.fullmatch(r"v?\d+\.\d+(\.\d+)?\S*", text):  # liste de versions précédentes
            continue
        kind = SECTION_KIND.get(section or "")
        if not kind and re.search(r"\b(is|are|has been|have been|now|been) deprecated\b|\bdeprecated in favou?r\b", text, re.I):
            kind = "Dépréciation"
        if kind:
            found.setdefault(kind, []).append(text)
        if re.search(r"API version to\s*`?\d{4}-\d{2}-\d{2}", text):
            api.append(text)
    return found, api


def collect_tool(cfg):
    raw = json.loads(get(f"https://api.github.com/repos/{cfg['repo']}/releases?per_page=40"))
    rels = []
    for r in raw:
        v = semver(r.get("tag_name", ""))
        if not v or r.get("draft") or r.get("prerelease"):
            continue
        rels.append({"v": ".".join(map(str, v)), "sv": v, "d": (r.get("published_at") or "")[:10],
                     "u": r.get("html_url"), "body": r.get("body") or ""})
    if not rels:
        raise RuntimeError("aucune version stable")
    rels.sort(key=lambda r: r["sv"], reverse=True)
    latest = rels[0]
    major_start = next((r for r in reversed(rels) if r["sv"][0] == latest["sv"][0] and r["sv"][1:] == (0, 0)), None)
    tool = {"id": cfg["id"], "label": cfg["label"], "repo": cfg["repo"], "guide": cfg["guide"],
            "latest": {"v": latest["v"], "d": latest["d"], "u": latest["u"]}}
    if major_start:
        tool["major"] = {"v": major_start["v"], "d": major_start["d"], "u": major_start["u"]}

    events = []
    for r in rels:
        major, minor, patch = r["sv"]
        found, api = parse_notes(r["body"])
        base = {"tool": cfg["id"], "label": cfg["label"], "v": r["v"], "d": r["d"], "u": r["u"]}
        if minor == 0 and patch == 0:
            events.append({**base, "k": "Version majeure", "notes": [f"Nouvelle version majeure {major}.x : lire le guide de migration avant de mettre à jour la contrainte de version."], "guide": cfg["guide"]})
        elif cfg["id"] == "terraform" and patch == 0:
            # Terraform 1.x : chaque version mineure peut changer le comportement du CLI
            events.append({**base, "k": "Nouvelle version", "notes": [f"Terraform {major}.{minor} est disponible."]})
        for kind, lines in found.items():
            events.append({**base, "k": kind, "notes": lines[:MAX_NOTES], "more": max(0, len(lines) - MAX_NOTES)})
        if api:
            events.append({**base, "k": "Version d'API", "notes": api[:MAX_NOTES], "more": max(0, len(api) - MAX_NOTES)})
    return tool, events


# ---------- Azure Updates ----------

def parse_due(text):
    """Échéance d'un retrait lue dans le titre ou la description : AAAA-MM-JJ, AAAA-MM, ou None."""
    t = text.lower()
    m = re.search(MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)", t)
    if m:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(1)]:02d}-{int(m.group(2)):02d}"
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+" + MON + r",?\s+(20\d\d)", t)
    if m:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(2)]:02d}-{int(m.group(1)):02d}"
    m = re.search(MON + r",?\s+(20\d\d)", t)
    if m:
        return f"{int(m.group(2)):04d}-{MONTHS[m.group(1)]:02d}"
    return None


def clean_html(s, limit=260):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "…"


def collect_azure():
    root = ET.fromstring(get(AZURE_RSS, "application/rss+xml, application/xml"))
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        cats = [c.text.strip() for c in item.findall("category") if c.text]
        desc = item.findtext("description") or ""
        guid = (item.findtext("guid") or item.findtext("link") or title).strip()
        try:
            pub = parsedate_to_datetime(item.findtext("pubDate")).date().isoformat()
        except Exception:
            pub = TODAY.isoformat()
        is_retire = "Retirements" in cats or re.match(r"\[?retire", title, re.I)
        is_breaking = re.search(r"breaking change", title + " " + desc, re.I)
        if not (is_retire or is_breaking):
            continue
        clean_title = re.sub(r"^(\[[^\]]+\]\s*)?(Retirement( notice)?\s*:\s*)?", "", title, flags=re.I)
        out.append({
            "id": guid, "t": clean_title, "u": (item.findtext("link") or "").strip(), "d": pub,
            "due": parse_due(clean_title) or parse_due(clean_html(desc, 2000)),
            "k": "Retrait" if is_retire else "Changement cassant",
            "api": bool(re.search(r"\bAPI\b|api version|rest api|sdk", clean_title, re.I)),
            "x": clean_html(desc),
            "cats": [c for c in cats if c not in ("Retirements", "Launched", "In preview", "In development")][:4],
        })
    return out


# ---------- fusion ----------

def due_key(r):
    d = r.get("due")
    return d if d and len(d) == 10 else (d + "-28" if d else "9999-12-31")


def keep_retirement(r):
    d = r.get("due")
    if d:
        day = datetime.strptime(d if len(d) == 10 else d + "-28", "%Y-%m-%d").date()
        return (TODAY - day).days <= RETIRE_GRACE_DAYS
    return (TODAY - datetime.strptime(r["d"], "%Y-%m-%d").date()).days <= RETIRE_NODATE_DAYS


def main():
    try:
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)
    except FileNotFoundError:
        old = {"tools": [], "events": [], "retirements": []}
    old_tools = {t["id"]: t for t in old.get("tools", [])}
    tools, events, failures = [], [], []
    old_events = old.get("events", [])
    for cfg in TOOLS:
        try:
            tool, evs = collect_tool(cfg)
            tools.append(tool)
            events += evs
            print(f"[{cfg['id']}] {tool['latest']['v']} ({tool['latest']['d']}), {len(evs)} changements", flush=True)
        except Exception as e:
            print(f"[{cfg['id']}] ÉCHEC : {e} (données de la veille conservées)", flush=True)
            failures.append(cfg["id"])
            if cfg["id"] in old_tools:
                tools.append(old_tools[cfg["id"]])
            events += [e for e in old_events if e.get("tool") == cfg["id"]]
    # changements : 180 jours, clé (outil, version, genre) ; on garde le premier vu (date de détection)
    seen_first = {(e["tool"], e["v"], e["k"]): e.get("seen", e["d"]) for e in old_events}
    uniq = {}
    for e in events:
        key = (e["tool"], e["v"], e["k"])
        if key in uniq or (TODAY - datetime.strptime(e["d"], "%Y-%m-%d").date()).days > EVENT_DAYS:
            continue
        e["seen"] = seen_first.get(key, TODAY.isoformat())
        uniq[key] = e
    events = sorted(uniq.values(), key=lambda e: (e["d"], -KIND_RANK.get(e["k"], 9)), reverse=True)

    retire = {r["id"]: r for r in old.get("retirements", [])}
    try:
        fresh = collect_azure()
        for r in fresh:
            r["seen"] = retire.get(r["id"], {}).get("seen", TODAY.isoformat())
            retire[r["id"]] = r
        print(f"[azure] {len(fresh)} retraits ou changements cassants dans le flux", flush=True)
    except Exception as e:
        print(f"[azure] ÉCHEC : {e} (données de la veille conservées)", flush=True)
        failures.append("azure")
    retirements = sorted((r for r in retire.values() if keep_retirement(r)), key=due_key)

    if len(failures) == len(TOOLS) + 1:
        print("Toutes les sources ont échoué : versions.json non modifié.", flush=True)
        sys.exit(1)
    data = {"updated": TODAY.isoformat(), "tools": tools, "events": events, "retirements": retirements}
    text = json.dumps(data, ensure_ascii=False, indent=1)
    json.loads(text)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"versions.json : {len(tools)} outils, {len(events)} changements, {len(retirements)} retraits"
          + (f" ; sources en échec : {', '.join(failures)}" if failures else ""), flush=True)


if __name__ == "__main__":
    main()
