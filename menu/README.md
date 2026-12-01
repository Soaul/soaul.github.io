# 🥘 Menu de la semaine (Metro)

Chaque jeudi, un menu de recettes pas chères construit à partir des spéciaux de la circulaire Metro de ton secteur. **Aucune IA à l'exécution, donc zéro token** : un script Python et une GitHub Action gratuite.

## Comment ça marche

1. **`scripts/circulaire.py`** récupère la circulaire Metro en cours (API publique de Flipp) et la réduit dans `data/circulaire.json`.
2. **`scripts/menu.py`** donne un score à chacune des 42 recettes de `data/recettes.json` :
   - +10 par ingrédient principal en spécial, +3 par ingrédient secondaire
   - +12 par envie correspondante, exclusion totale si « pas envie »
   - pénalité si la recette dépasse ton budget ou a été faite récemment
   - au plus 2 recettes par protéine, au moins une végé
3. La page `menu/index.html` est publiée sur https://soaul.github.io/menu/. Elle contient les recettes, la liste d'épicerie des spéciaux et un plan B.

## Dire ce dont tu as envie

- **Pour cette semaine seulement :** onglet *Actions* → *Menu de la semaine* → *Run workflow*, puis remplis « J'ai envie de… » ou « Pas envie de… » (ça marche aussi depuis l'app GitHub). Le bouton **🔄 Changer mes envies** de la page y mène directement.
- **De façon permanente :** modifie `menu/preferences.toml` (bouton **⚙️ Préférences**). Le menu se régénère à chaque modification.

Mots reconnus : `poulet`, `boeuf`, `porc`, `poisson`, `dinde`, `oeufs`, `vege`, `rapide`, `mijote`, `mijoteuse`, `reconfort`, `monde`, `epice`, `four`, `lunch`, `quebecois`, `vegetalien`, `anti-gaspi`, ou n'importe quel ingrédient (`courge`, `saumon`, `champignons`…).

## Emplacement

Ce dossier vit dans le dépôt `soaul.github.io`, à côté d'EnkiFlux. Le workflow est `.github/workflows/menu.yml` et tourne le jeudi vers 5 h, avant la mise à jour EnkiFlux de 7 h.

## Ajouter une recette

Ajoute un objet dans `data/recettes.json`. Les `cles` sont les mots cherchés dans la circulaire (sans accents) et `sauf` sert à exclure les faux positifs. Marque l'ingrédient vedette avec `"principal": true`.
