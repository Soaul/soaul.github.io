# EnkiFlux

EnkiFlux est une application de veille technologique centrée sur le cloud, la sécurité, l'IA, les TI, la finance et la politique autour de l'informatique.
L'outil parfait pour rester à jour.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | La page (site statique publié par GitHub Pages). |
| `data.json` | Les articles du jour, par rubrique (15 au plus par rubrique, de 10 jours au plus). |
| `archive.json` | Les articles sortis de la sélection (plus de 10 jours, ou remplacés). Rien n'en est retiré. Affichés en bas de page dans « Archives ». |
| `iac.html`, `iac.js` | La page IaC et Azure et la logique du radar de l'accueil. |
| `versions.json` | Versions de Terraform et des providers Azure, changements cassants, retraits Azure. |
| `scripts/update.py` | La collecte des articles : une requête à l'API Anthropic (recherche web) par rubrique. |
| `scripts/versions.py` | La collecte IaC et Azure, sans IA : API GitHub Releases et flux Azure Updates. |
| `scripts/verify.py` | Les contrôles avant publication. |
| `.github/workflows/enkiflux.yml` | Le pipeline quotidien unique (collecte, vérification, publication). |

## Mise à jour quotidienne

Un seul pipeline GitHub Actions, `EnkiFlux mise à jour du site`, met à jour tout le site chaque matin :

1. **Planifier** : regarde ce qui est déjà publié aujourd'hui (quelques secondes, sans checkout).
2. **Collecter**, en parallèle : les versions IaC et Azure (`scripts/versions.py`, gratuit, tous les jours) et les articles (`scripts/update.py`, API Claude, du lundi au vendredi).
3. **Vérifier et publier** : `scripts/verify.py` contrôle chaque fichier (format, dates, nombre d'articles, aucune perte dans les archives). Les fichiers valides partent en un seul commit, avec un push réessayé en cas d'erreur passagère. Un fichier refusé n'est pas publié, les autres le sont quand même, et le run passe en rouge (GitHub envoie un courriel).

Le pipeline est idempotent : le relancer dans la journée ne refait et ne paie rien de ce qui est déjà publié. Après 2 échecs dans la journée, il ne relance plus la collecte d'articles avant le lendemain. Une case « force » permet de tout refaire depuis l'onglet Actions (« Run workflow »).

### Déclenchement fiable le matin

GitHub retarde souvent ses tâches planifiées de plusieurs heures, et en saute. Le déclencheur principal est donc un cron externe (par exemple cron-job.org) qui appelle chaque matin l'API GitHub :

```
POST https://api.github.com/repos/Soaul/soaul.github.io/actions/workflows/enkiflux.yml/dispatches
Authorization: Bearer <jeton>
Accept: application/vnd.github+json
Content-Type: application/json

{"ref":"main"}
```

Le jeton est un *fine-grained personal access token* limité à ce dépôt, avec la seule permission « Actions : lecture et écriture ». Le cron GitHub du workflow (chaque heure de 5 h 17 à 10 h 17, heure de Montréal en hiver) reste en filet de sécurité.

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
