"""Récupère la circulaire Metro en cours via l'API publique de Flipp.

Écrit data/circulaire.json : {"debut", "fin", "magasin", "items": [{"nom", "prix"}]}
Usage : python scripts/circulaire.py [CODE_POSTAL]
"""
import json
import random
import sys
import tomllib
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BASE = "https://flyers-ng.flippback.com/api/flipp"
MARCHAND = "metro"  # comparé en minuscules au champ "merchant"


def sid() -> str:
    return "".join(str(random.randint(0, 9)) for _ in range(16))


def get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (metro-recettes)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def circulaires_metro(code_postal: str):
    data = get_json(f"{BASE}/data?locale=fr&postal_code={code_postal}&sid={sid()}")
    maintenant = datetime.now(timezone.utc)
    retenues = []
    for f in data.get("flyers", []):
        if (f.get("merchant") or "").strip().lower() != MARCHAND:
            continue
        cats = f.get("categories") or []
        if isinstance(cats, str):
            cats = [c.strip() for c in cats.split(",")]
        if "Groceries" not in cats:
            continue
        debut = datetime.fromisoformat(f["valid_from"])
        fin = datetime.fromisoformat(f["valid_to"])
        if debut <= maintenant <= fin:
            retenues.append(f)
    return retenues


def main():
    prefs = tomllib.loads((RACINE / "preferences.toml").read_text(encoding="utf-8"))
    code_postal = (sys.argv[1] if len(sys.argv) > 1 else prefs.get("code_postal", "H1W1A1")).replace(" ", "")

    flyers = circulaires_metro(code_postal)
    if not flyers:
        print("Aucune circulaire Metro active trouvée — on garde l'ancienne.", file=sys.stderr)
        sys.exit(1)

    items, vus = [], set()
    for f in flyers:
        for it in get_json(f"{BASE}/flyers/{f['id']}/flyer_items?locale=fr&sid={sid()}"):
            nom = (it.get("name") or "").strip()
            if not nom or nom in vus:
                continue
            vus.add(nom)
            try:
                prix = float(it.get("price")) if it.get("price") else None
            except ValueError:
                prix = None
            items.append({"nom": nom, "prix": prix})

    sortie = {
        "magasin": "Metro",
        "debut": min(f["valid_from"] for f in flyers)[:10],
        "fin": max(f["valid_to"] for f in flyers)[:10],
        "items": items,
    }
    (RACINE / "data" / "circulaire.json").write_text(
        json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"{len(items)} produits récupérés ({len(flyers)} circulaire(s), {sortie['debut']} → {sortie['fin']})")


if __name__ == "__main__":
    main()
