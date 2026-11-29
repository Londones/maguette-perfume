# Chez Maguette — Boutique de parfums

Application web mobile-first (100 % en français) pour présenter le stock de parfums disponibles, enregistrer les réservations clients sans paiement en ligne et gérer les commandes, prix de vente et stocks depuis `/admin`.

## Fonctionnement

- **Boutique publique (`/`)** : affiche les parfums et leur disponibilité en temps réel **sans afficher de prix**. Les clients ajoutent des flacons au panier et laissent leurs coordonnées, ce qui bloque temporairement le stock (48 h par défaut).
- **Espace gestion (`/admin`)** : protégé par identifiant et mot de passe issus des variables d'environnement. Permet de :
  - Suivre le chiffre d'affaires, le coût d'achat, le bénéfice net et les réservations en attente.
  - Ajuster le prix de vente unitaire de chaque article d'une commande (ou appliquer un tarif unique en un clic) avant ou après confirmation de paiement.
  - Contacter directement le client sur WhatsApp ou par téléphone en un tap.
  - Confirmer le paiement (déduit définitivement le stock) ou annuler (remet les flacons en stock).
  - Gérer le catalogue (ajout, modification, photo, filtres par marque/genre/stock, boutons `-1` / `+1`).

## Alertes gratuites sur le téléphone de Maguette

1. Sur le téléphone de Maguette, ouvrez `https://maguette.awain.tech/admin` et connectez-vous.
2. Ajoutez le site à l'écran d'accueil (**Installer l'application** sur Android Chrome, ou **Partager > Sur l'écran d'accueil** sur iPhone Safari).
3. Ouvrez l'application installée depuis l'écran d'accueil puis touchez **Activer les alertes** et **Envoyer un test**.
4. Optionnel : renseignez `MOM_WHATSAPP_NUMBER` (ex. `33612345678`) pour proposer aux clients un bouton WhatsApp pré-rempli après leur réservation, et `NTFY_URL` / `SMTP_*` en sauvegarde gratuite.

## Déploiement sur ZaneOps & déploiement automatique sur `git push`

1. Dans **ZaneOps**, créez un service **Git / Dockerfile** relié à votre dépôt privé GitHub (`Londones/maguette-perfume`, branche `main`).
2. Port exposé : `8000` (healthcheck sur `/health`), domaine : `maguette.awain.tech`.
3. **Volume persistant obligatoire** : montez un volume sur `/data` (contient `maguette.db`, les images importées dans `/data/uploads` et `vapid.json`).
4. **Variables d'environnement** dans ZaneOps (voir `.env.example`) :
   - `ADMIN_USERNAME`
   - `ADMIN_PASSWORD`
   - `SECRET_KEY` (`openssl rand -hex 32`)
   - `SITE_URL=https://maguette.awain.tech`
   - `RESERVATION_HOURS=48`
   - `MOM_WHATSAPP_NUMBER=336...`
5. **Déploiement automatique à chaque `git push` sur `main`** :
   - Le workflow [deploy.yml](.github/workflows/deploy.yml) exécute `pytest -v` puis déclenche ZaneOps via `PUT`.
   - Dans **ZaneOps > Service > Settings**, copiez la **Deployment Webhook URL**.
   - Dans **GitHub > Settings > Secrets and variables > Actions**, ajoutez le secret **`DEPLOY_WEBHOOK_URL`** avec cette URL.
   - *(Optionnel : si vous avez activé le webhook natif GitHub App dans ZaneOps, ce secret reste facultatif.)*

## Développement & Tests locaux (Docker)

```bash
docker build -t maguette-perfume .
docker run --rm maguette-perfume pytest -v
```
