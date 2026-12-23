# AI Crypto Trader — version smartphone (simulation)

## Ce que fait cette version
- Récupère les cours publics BTC/USDT et ETH/USDT sur Binance.
- Calcule EMA 20, EMA 50 et RSI 14.
- Affiche un signal de démonstration et un graphique.
- Ne passe aucun ordre réel et ne demande aucune clé API.

**Attention :** ce prototype n'est pas une IA entraînée. Il utilise des règles explicables qui serviront de base aux tests. Les signaux ne garantissent aucun bénéfice.

## Installation simple depuis un smartphone avec Replit
1. Ouvre https://replit.com/ dans le navigateur de ton téléphone et crée un compte.
2. Crée un nouveau Repl / projet Python.
3. Téléverse `main.py` et `requirements.txt` dans le projet (ou copie leur contenu dans les fichiers portant ces noms).
4. Dans la console Shell de Replit, exécute :
   `pip install -r requirements.txt`
5. Lance l'application :
   `streamlit run main.py --server.address 0.0.0.0 --server.port 3000`
6. Ouvre le lien Webview / aperçu fourni par Replit.

Les intitulés des menus Replit peuvent évoluer. Si le projet ne démarre pas, vérifie que la commande de lancement est exactement celle ci-dessus.

## Utilisation
- Choisis BTC/USDT ou ETH/USDT.
- Choisis une unité de temps.
- Modifie le capital virtuel et le risque théorique.
- Appuie sur « Actualiser les données ».

## Sécurité
- N'entre jamais une clé API Binance dans ce prototype.
- Ne partage jamais de clé API, secret, mot de passe ou code 2FA dans ChatGPT.
- Ne donne pas de permission de retrait à une clé API.
- Ne passe pas en réel avant des tests historiques, un backtest réaliste (frais et glissement inclus), du paper trading prolongé et une revue des protections.

## Limites actuelles
- La simulation ne conserve pas encore un historique d'ordres virtuels.
- Pas de modèle de machine learning entraîné.
- Pas d'exécution automatique réelle.
- Replit et les hébergeurs cloud peuvent avoir des limites de disponibilité ou de veille selon leur offre.
