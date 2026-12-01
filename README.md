# EnkiFlux

EnkiFlux est une application de veille technologique centrée sur le cloud, la sécurité, l'IA, les TI, la finance et la politique autour de l'informatique.
L'outil parfait pour rester à jour.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | La page (site statique publié par GitHub Pages). |
| `data.json` | Les articles du jour, par rubrique (15 au plus par rubrique, de 10 jours au plus). |
| `archive.json` | Les articles sortis de la sélection (plus de 10 jours, ou remplacés). Rien n'en est retiré. Affichés en bas de page dans « Archives ». |
| `scripts/update.py` | La collecte : une requête à l'API Anthropic (recherche web) par rubrique. |
| `.github/workflows/enkiflux.yml` | La tâche quotidienne. |

## Mise à jour quotidienne

Du lundi au vendredi, dès 7 h (heure de Montréal), le workflow GitHub Actions `EnkiFlux mise à jour` lance `scripts/update.py`, puis commite `data.json` et `archive.json`. Le push republie automatiquement le site sur GitHub Pages.

GitHub retarde souvent les tâches planifiées, parfois de plusieurs heures. Le workflow est donc planifié quatre fois par jour ouvrable (11 h 07, 12 h 07, 14 h 37 et 18 h 37 UTC). Une vérification légère, sans checkout ni Python, ne lance la collecte que s'il est 7 h passées à Montréal et qu'aucune collecte n'a encore été faite ce jour-là. On a donc une seule collecte par jour, même quand GitHub est en retard. Il peut aussi être lancé à la main (onglet Actions, « Run workflow »).

Configuration du dépôt :
- secret `ANTHROPIC_API_KEY` (obligatoire) ;
- variable `ANTHROPIC_MODEL` (facultative, `claude-sonnet-5-5` par défaut).

## Tri et mise en avant

- Dans chaque rubrique, les articles sont classés du plus récent au moins récent.
- « À la une » et l'article vedette de chaque rubrique sont choisis selon l'importance (failles exploitées, décisions réglementaires, annonces majeures).

## Maîtrise du coût

- Le modèle reçoit les URL déjà connues et ne recherche que ce qui est paru depuis la dernière collecte.
- 10 recherches web au plus par rubrique, avec filtrage des résultats avant lecture par le modèle.
- Le journal de chaque exécution affiche les tokens consommés, le nombre de recherches et le coût estimé.

## Autres pages

| Dossier | Page | Rôle |
|---|---|---|
| `menu/` | `/menu/` | Menu de la semaine : recettes économiques choisies d'après la circulaire Metro. Autonome (scripts, données et préférences dans le dossier), sans appel à l'API Anthropic. Voir `menu/README.md`. |

Le workflow `.github/workflows/menu.yml` tourne le jeudi vers 5 h (heure de Montréal), avant la mise à jour EnkiFlux, et ne touche qu'au dossier `menu/`.
