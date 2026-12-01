"""Choisit les recettes de la semaine selon la circulaire Metro et tes préférences,
puis génère docs/index.html et docs/menu.json. Aucune IA, aucun token.

Variables d'environnement optionnelles (pour un ajustement ponctuel) :
  ENVIES="poulet, epice"   PAS_ENVIE="poisson"
"""
import html
import json
import os
import random
import re
import tomllib
import unicodedata
from datetime import date, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
DOCS = RACINE  # la page est servie sur soaul.github.io/menu/

# Mots qui signalent un produit transformé : on ne veut pas que "poulet"
# matche "bouillon de poulet" ou "crème" matche "crème glacée".
SAUF_TOUS = ["glacee", "dessert", "biscuit", "craquelin", "bonbon", "chocolat", "croustille",
             "chips", "barre", "collation", "cereales", "boisson", "nourriture pour", "chat", "chien"]
SAUF_PRINCIPAL = ["bouillon", "soupe", "croquette", "nugget", "pizza", "pane", "pate au", "pates au",
                  "sandwich", "assaisonnement", "bouchee", "sauce", "trempette", "pret a manger", "cretons", "simili", "vegetal"]

SYNONYMES = {"vegetarien": "vege", "vegetarienne": "vege", "veggie": "vege", "boeufs": "boeuf",
             "oeuf": "oeufs", "poissons": "poisson", "mijotee": "mijote", "epicee": "epice",
             "reconfortant": "reconfort", "rapides": "rapide"}

PROTEINES = {"poulet": "Poulet", "boeuf": "Bœuf", "porc": "Porc", "poisson": "Poisson",
             "dinde": "Dinde", "oeufs": "Œufs", "vege": "Végé"}


def norm(texte: str) -> str:
    texte = texte.lower().replace("œ", "oe").replace("æ", "ae")
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = re.sub(r"[^a-z0-9]+", " ", texte)
    return " " + " ".join(texte.split()) + " "


def terme(t: str) -> str:
    t = norm(t).strip()
    return SYNONYMES.get(t, t)


def contient(texte_norm: str, cle: str) -> bool:
    """Match par mot entier, en tolérant un pluriel (s/x) sur chaque mot."""
    mots = cle.split()
    motif = r"\b" + r"\s+".join(re.escape(m) + r"[sx]?" for m in mots) + r"\b"
    return re.search(motif, texte_norm) is not None


def joli_nom(nom: str) -> str:
    fr = nom.split("|")[0].strip()
    return fr[:1].upper() + fr[1:].lower() if fr.isupper() else fr


def liste_env(nom: str):
    return [x.strip() for x in os.environ.get(nom, "").split(",") if x.strip()]


# ─────────────────────────────── Matching ───────────────────────────────

def trouver_special(ingredient: dict, items: list):
    cles = [terme(c) for c in ingredient.get("cles", [])]
    if not cles:
        return None
    sauf = [terme(s) for s in ingredient.get("sauf", [])] + SAUF_TOUS
    if ingredient.get("principal"):
        sauf += [s for s in SAUF_PRINCIPAL if not any(s in c for c in cles)]
    candidats = []
    for it in items:
        n = it["_norm"]
        if any(contient(n, s) for s in sauf):
            continue
        for rang, c in enumerate(cles):  # les premières clés sont les plus précises
            if contient(n, c):
                candidats.append((rang, it["prix"] if it["prix"] is not None else 999, it))
                break
    if not candidats:
        return None
    candidats.sort(key=lambda x: (x[0], x[1]))
    return candidats[0][2]


def correspond(recette: dict, t: str) -> bool:
    if t == recette["proteine"] or t in recette["tags"]:
        return True
    texte = norm(recette["nom"] + " " + " ".join(i["nom"] for i in recette["ingredients"]))
    return contient(texte, t)


# ─────────────────────────────── Sélection ───────────────────────────────

def choisir(recettes, items, prefs, historique, cle_semaine):
    envies = [terme(e) for e in prefs.get("envies", []) + liste_env("ENVIES")]
    pas_envie = [terme(e) for e in prefs.get("pas_envie", []) + liste_env("PAS_ENVIE")]
    budget = float(prefs.get("budget_max_portion", 4))
    n_sem = int(prefs.get("eviter_repetition_semaines", 3))
    recentes = set()
    for sem in sorted((k for k in historique if k != cle_semaine), reverse=True)[:n_sem]:
        recentes.update(historique[sem])

    rng = random.Random(cle_semaine)  # même semaine = même menu, semaine suivante = variété
    notees = []
    for r in recettes:
        if any(correspond(r, t) for t in pas_envie):
            continue
        specials = []
        for ing in r["ingredients"]:
            it = trouver_special(ing, items)
            if it:
                specials.append({"ingredient": ing["nom"], "produit": joli_nom(it["nom"]),
                                 "prix": it["prix"], "principal": bool(ing.get("principal"))})
        hits = [t for t in envies if correspond(r, t)]
        score = (10 * sum(s["principal"] for s in specials)
                 + 3 * sum(not s["principal"] for s in specials)
                 + 12 * len(hits)
                 - max(0, r["cout_portion"] - budget) * 8
                 - (25 if r["id"] in recentes else 0)
                 + rng.uniform(0, 5))
        notees.append({**r, "score": round(score, 1), "specials": specials, "envies_ok": hits})

    notees.sort(key=lambda r: r["score"], reverse=True)
    n = int(prefs.get("nb_recettes", 5))
    max_prot = int(prefs.get("max_par_proteine", 2))
    menu, compte = [], {}
    for r in notees:
        if len(menu) == n:
            break
        if compte.get(r["proteine"], 0) >= max_prot:
            continue
        menu.append(r)
        compte[r["proteine"]] = compte.get(r["proteine"], 0) + 1

    if prefs.get("au_moins_un_vege", True) and "vege" not in pas_envie \
            and menu and not any(r["proteine"] == "vege" for r in menu):
        vege = next((r for r in notees if r["proteine"] == "vege" and r not in menu), None)
        if vege:
            menu[-1] = vege
            menu.sort(key=lambda r: r["score"], reverse=True)

    plan_b = [r for r in notees if r not in menu][:4]
    return menu, plan_b, envies, pas_envie


# ─────────────────────────────── Rendu HTML ───────────────────────────────
# Même direction artistique qu'EnkiFlux : thème sombre fixe, texte ivoire,
# filets fins, un seul accent laiton, mise en page de quotidien.

COULEURS = {"poulet": "var(--fin)", "boeuf": "var(--sec)", "porc": "var(--ai)", "poisson": "var(--cloud)",
            "dinde": "var(--urgent)", "oeufs": "var(--brass)", "vege": "var(--it)"}
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def e(x) -> str:
    return html.escape(str(x))


def prix(p) -> str:
    return f"{p:.2f} $".replace(".", ",") if p is not None else "en spécial"


def jour(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {MOIS[d.month - 1]}"


def duree(m: int) -> str:
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d}".replace(" 00", "")


def carte(r: dict, i: int) -> str:
    ing_specials = {s["ingredient"]: s for s in r["specials"]}
    lignes_ing = []
    for ing in r["ingredients"]:
        s = ing_specials.get(ing["nom"])
        promo = f'<span class="promo">{e(s["produit"])} — {prix(s["prix"])}</span>' if s else ""
        lignes_ing.append(f'<li class="{"sp" if s else ""}">{e(ing["nom"])}{promo}</li>')
    etapes = "".join(f"<li>{e(x)}</li>" for x in r["etapes"])
    k_specials = f'<span class="k sp">{len(r["specials"])} en spécial</span>' if r["specials"] else ""
    k_envie = "".join(f'<span class="k ok">{e(t)}</span>' for t in r["envies_ok"])
    resume = ", ".join(s["produit"] for s in r["specials"][:3])
    return f"""
<details class="recette{' lead' if i == 0 else ''}" style="--c:{COULEURS[r['proteine']]}">
  <summary>
    <div class="kicker"><span class="tp">{PROTEINES[r["proteine"]]}</span>{k_specials}{k_envie}</div>
    <h2>{e(r["nom"])}</h2>
    {f'<p class="chapo">En spécial : {e(resume)}.</p>' if resume else ''}
    <div class="byline"><span><b>{duree(r["temps"])}</b></span><span>{r["portions"]} portions</span>
      <span>≈ {prix(r["cout_portion"])} / portion</span><span class="ouvrir">Voir la recette</span></div>
  </summary>
  <div class="corps">
    <div><h3 class="smallcaps">Ingrédients</h3><ul class="ing">{"".join(lignes_ing)}</ul></div>
    <div><h3 class="smallcaps">Préparation</h3><ol class="etapes">{etapes}</ol></div>
  </div>
</details>"""


def page(menu, plan_b, circ, envies, pas_envie, repo):
    epicerie, vus = [], set()
    for r in menu:
        for s in r["specials"]:
            if s["produit"] not in vus:
                vus.add(s["produit"])
                epicerie.append(s)
    total = sum(s["prix"] for s in epicerie if s["prix"])
    lien_prefs = f"https://github.com/{repo}/edit/main/menu/preferences.toml" if repo else "#"
    lien_run = f"https://github.com/{repo}/actions/workflows/menu.yml" if repo else "#"
    if circ.get("items"):
        periode = f'Circulaire {e(circ["magasin"])} du {jour(circ["debut"])} au {jour(circ["fin"])}'
        analyse = f'{len(circ["items"])} produits analysés'
    else:
        periode, analyse = "Circulaire indisponible", "Menu composé selon tes préférences seulement"
    filtres = "".join(f'<span class="chip ok">+ {e(x)}</span>' for x in envies) + \
        "".join(f'<span class="chip non">− {e(x)}</span>' for x in pas_envie)
    if not filtres:
        filtres = '<span class="chip">Aucune envie particulière cette semaine</span>'
    lignes_epicerie = "".join(
        f'<li><label><input type="checkbox"><span>{e(s["produit"])}</span></label><b>{prix(s["prix"])}</b></li>'
        for s in epicerie)
    plan_b_html = "".join(
        f'<li style="--c:{COULEURS[r["proteine"]]}"><span class="tp">{PROTEINES[r["proteine"]]}</span>'
        f'<span class="nom">{e(r["nom"])}</span><span class="when">{duree(r["temps"])} · '
        f'{len(r["specials"])} en spécial</span></li>'
        for r in plan_b)

    return f"""<!DOCTYPE html>
<html lang="fr-CA"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex">
<meta name="theme-color" content="#121212">
<title>Menu de la semaine — EnkiFlux</title>
<link rel="icon" href="../favicon.ico" sizes="16x16 32x32 48x48">
<link rel="icon" type="image/png" sizes="32x32" href="../icons/favicon-32.png">
<link rel="apple-touch-icon" href="../icons/apple-touch-icon.png">
<style>
:root{{color-scheme:dark;
  --bg:#121212;--paper:#181817;--ink:#ece9e3;--soft:#c9c5bd;--muted:#9a968e;--faint:#6f6b64;--rule:#34322f;--rule-strong:#57534d;
  --brass:#c9a85c;--urgent:#e0786e;--sec:#d98479;--cloud:#9db0c6;--ai:#b7a2d6;--it:#8fc3a0;--fin:#d4a95f;
  --f:"Segoe UI","Segoe UI Variable Text",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif}}
*{{box-sizing:border-box}}
html{{background:var(--bg)}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--f);font-variant-numeric:tabular-nums;
  padding:0 max(16px,env(safe-area-inset-right,0px)) 72px max(16px,env(safe-area-inset-left,0px))}}
.wrap{{max-width:980px;margin:0 auto}}
a{{color:inherit;text-decoration:none}}
a:focus-visible,summary:focus-visible,input:focus-visible{{outline:2px solid var(--brass);outline-offset:3px}}
.smallcaps{{font:500 11px var(--f);text-transform:uppercase;letter-spacing:.14em;color:var(--muted)}}

.mast{{padding-top:30px;text-align:center}}
.mast .top{{display:flex;justify-content:space-between;gap:12px;color:var(--muted);font-size:12px;border-bottom:1px solid var(--rule);padding-bottom:10px}}
.mast .top a:hover{{color:var(--brass)}}
.mast h1{{font-weight:700;font-size:clamp(38px,7.5vw,72px);line-height:1;letter-spacing:-.025em;margin:22px 0 8px}}
.mast .tagline{{font-size:16px;color:var(--soft);margin:0 0 18px}}
.dbl{{border-top:3px solid var(--ink);border-bottom:1px solid var(--ink);height:7px}}

nav.bar{{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;justify-content:space-between;padding:12px 0;border-bottom:1px solid var(--rule)}}
.chips{{display:flex;flex-wrap:wrap;gap:6px}}
.chip{{font:500 11px var(--f);text-transform:uppercase;letter-spacing:.1em;color:var(--muted);padding:3px 8px;border:1px solid var(--rule);border-radius:2px}}
.chip.ok{{color:var(--it);border-color:currentColor}} .chip.non{{color:var(--urgent);border-color:currentColor}}
.tools{{display:flex;gap:8px;flex-wrap:wrap}}
.btn{{font:500 12px var(--f);letter-spacing:.04em;color:var(--soft);border:1px solid var(--rule);padding:7px 11px;border-radius:3px;white-space:nowrap}}
.btn:hover{{border-color:var(--brass);color:var(--ink)}}
.btn.main{{border-color:var(--brass);color:var(--brass)}}

.label{{display:flex;align-items:center;gap:14px;color:var(--brass);margin:28px 0 4px}}
.label::after{{content:"";flex:1;border-top:1px solid var(--rule)}}

details.recette{{border-bottom:1px solid var(--rule)}}
details.recette summary{{list-style:none;cursor:pointer;padding:20px 0}}
details.recette summary::-webkit-details-marker{{display:none}}
.kicker{{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;font:500 11px var(--f);text-transform:uppercase;letter-spacing:.12em;color:var(--muted)}}
.kicker .tp,.tp{{color:var(--c)}}
.kicker .k{{padding:1px 7px;border:1px solid currentColor;border-radius:2px;letter-spacing:.08em}}
.kicker .k.sp{{color:var(--brass)}} .kicker .k.ok{{color:var(--it)}}
details.recette h2{{font-weight:600;font-size:24px;line-height:1.18;letter-spacing:-.01em;margin:6px 0 6px;text-wrap:balance}}
details.recette.lead h2{{font-weight:700;font-size:clamp(28px,4.2vw,40px);line-height:1.08;letter-spacing:-.018em}}
details.recette summary:hover h2{{text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:5px}}
.chapo{{margin:0 0 8px;color:var(--soft);font-size:15.5px;max-width:62ch}}
details.recette.lead .chapo{{font-size:17.5px}}
.byline{{font-size:12px;color:var(--faint);display:flex;flex-wrap:wrap;gap:2px 14px}}
.byline b{{font-weight:500;color:var(--muted)}}
.ouvrir{{color:var(--brass)}} .ouvrir::after{{content:" ↓"}}
details[open] .ouvrir::after{{content:" ↑"}}
.corps{{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:0 32px;padding:0 0 24px}}
.corps>div:first-child{{padding-right:32px;border-right:1px solid var(--rule)}}
.corps h3{{margin:0 0 8px}}
.ing{{list-style:none;padding:0;margin:0}}
.ing li{{padding:7px 0 7px 16px;border-top:1px solid var(--rule);position:relative;color:var(--soft)}}
.ing li:first-child{{border-top:0;padding-top:0}}
.ing li.sp::before{{content:"";position:absolute;left:0;top:.95em;width:6px;height:6px;border-radius:50%;background:var(--brass)}}
.ing li.sp:first-child::before{{top:.6em}}
.promo{{display:block;font-size:12px;color:var(--brass)}}
.etapes{{margin:0;padding-left:20px;color:var(--soft)}} .etapes li{{margin:0 0 10px;padding-left:4px}}
.etapes li::marker{{color:var(--muted);font-size:13px}}

section.topic{{margin-top:46px}}
.th{{display:flex;align-items:baseline;justify-content:space-between;gap:14px;flex-wrap:wrap;border-top:3px solid var(--c,var(--brass));padding-top:8px;margin-bottom:14px}}
.th h2{{font-weight:700;font-size:26px;letter-spacing:-.015em;margin:0}}
.th span{{color:var(--muted);font-size:12px}}
.cols{{display:grid;grid-template-columns:minmax(0,7fr) minmax(0,5fr);gap:0 32px}}
.cols>section:first-child{{padding-right:32px;border-right:1px solid var(--rule)}}
.cols section.topic{{margin-top:0}}
.epicerie{{list-style:none;padding:0;margin:0}}
.epicerie li{{display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-top:1px solid var(--rule)}}
.epicerie li:first-child{{border-top:0;padding-top:0}}
.epicerie label{{display:flex;gap:10px;align-items:baseline;cursor:pointer;color:var(--soft)}}
.epicerie input{{accent-color:var(--brass)}}
.epicerie input:checked+span{{text-decoration:line-through;color:var(--faint)}}
.epicerie b{{font-weight:500;white-space:nowrap}}
.total{{display:flex;justify-content:space-between;border-top:1px solid var(--rule-strong);margin-top:6px;padding-top:10px;font-weight:600}}
.planb{{list-style:none;padding:0;margin:0}}
.planb li{{display:grid;gap:2px;padding:11px 0;border-top:1px solid var(--rule)}}
.planb li:first-child{{border-top:0;padding-top:0}}
.planb .tp{{font:500 11px var(--f);text-transform:uppercase;letter-spacing:.12em}}
.planb .nom{{font-weight:600;font-size:17px;line-height:1.25}}
.planb .when{{font-size:12px;color:var(--faint)}}
.vide{{color:var(--muted)}}
footer{{margin-top:56px;padding-top:14px;border-top:3px double var(--rule-strong);color:var(--muted);font-size:13px;display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px 24px}}
footer a{{border-bottom:1px solid var(--rule-strong)}} footer a:hover{{color:var(--brass);border-color:var(--brass)}}
@media (max-width:760px){{
  .corps,.cols{{grid-template-columns:minmax(0,1fr)}}
  .corps>div:first-child,.cols>section:first-child{{padding-right:0;border-right:0;padding-bottom:18px;margin-bottom:18px;border-bottom:1px solid var(--rule)}}
  .cols>section:first-child{{border-bottom:0;margin-bottom:28px}}
  .mast .top{{flex-direction:column;gap:2px;text-align:left}}
}}
</style></head>
<body><div class="wrap">
<header class="mast">
  <div class="top"><a href="../">← EnkiFlux</a><span>{periode} · {analyse}</span></div>
  <h1>Le menu de la semaine</h1>
  <p class="tagline">Recettes économiques composées d'après les spéciaux de la circulaire Metro</p>
  <div class="dbl"></div>
</header>
<nav class="bar">
  <div class="chips">{filtres}</div>
  <div class="tools"><a class="btn main" href="{lien_run}">Changer mes envies</a><a class="btn" href="{lien_prefs}">Préférences</a></div>
</nav>
<div class="label smallcaps" style="color:var(--brass)">Au menu · {len(menu)} recettes</div>
{"".join(carte(r, i) for i, r in enumerate(menu))}
<div class="cols">
  <section class="topic" style="--c:var(--brass)">
    <div class="th"><h2>Liste d'épicerie</h2><span>Produits en spécial</span></div>
    <ul class="epicerie">{lignes_epicerie or '<li class="vide">Aucun produit en spécial trouvé cette semaine.</li>'}</ul>
    {f'<div class="total"><span>Total des spéciaux</span><span>≈ {prix(total)}</span></div>' if total else ""}
  </section>
  <section class="topic" style="--c:var(--rule-strong)">
    <div class="th"><h2>Plan B</h2><span>Si une recette ne te dit rien</span></div>
    <ul class="planb">{plan_b_html}</ul>
  </section>
</div>
<footer><p>Mis à jour automatiquement chaque jeudi. Prix tirés de la circulaire, à titre indicatif.</p><a href="../">EnkiFlux</a></footer>
</div></body></html>"""


def main():
    recettes = json.loads((DATA / "recettes.json").read_text(encoding="utf-8"))
    prefs = tomllib.loads((RACINE / "preferences.toml").read_text(encoding="utf-8"))
    chemin_circ = Path(os.environ.get("CIRCULAIRE_FICHIER", DATA / "circulaire.json"))
    circ = json.loads(chemin_circ.read_text(encoding="utf-8")) if chemin_circ.exists() else {"items": []}
    for it in circ["items"]:
        it["_norm"] = norm(it["nom"])

    lundi = date.today() - timedelta(days=date.today().weekday())
    cle_semaine = circ.get("debut") or lundi.isoformat()
    chemin_hist = DATA / "historique.json"
    historique = json.loads(chemin_hist.read_text(encoding="utf-8")) if chemin_hist.exists() else {}

    menu, plan_b, envies, pas_envie = choisir(recettes, circ["items"], prefs, historique, cle_semaine)

    historique[cle_semaine] = [r["id"] for r in menu]
    historique = dict(sorted(historique.items())[-26:])
    chemin_hist.write_text(json.dumps(historique, ensure_ascii=False, indent=1), encoding="utf-8")

    (DOCS / "index.html").write_text(
        page(menu, plan_b, circ, envies, pas_envie, os.environ.get("GITHUB_REPOSITORY", "")), encoding="utf-8")
    (DOCS / "menu.json").write_text(json.dumps(
        {"semaine": cle_semaine, "recettes": [{k: r[k] for k in ("id", "nom", "score", "specials")} for r in menu]},
        ensure_ascii=False, indent=1), encoding="utf-8")

    for r in menu:
        print(f"{r['score']:>6}  {r['nom']}  ({len(r['specials'])} en spécial)")


if __name__ == "__main__":
    main()
