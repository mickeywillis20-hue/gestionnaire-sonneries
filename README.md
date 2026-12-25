# Gestionnaire de sonneries

Script Python pour Termux (Android) qui gère les profils de sonnerie, les contacts (Super-VIP, VIP, Normal, Silencieux), le planning, le minuteur, le journal des appels et un tableau de bord web local.

## Mise à jour dans Termux

Dans Termux, tape ces commandes :

```bash
pkg install curl
curl -L https://raw.githubusercontent.com/mickeywillis20-hue/gestionnaire-sonneries/main/gestionnaire_sonneries.py -o ~/gestionnaire_sonneries.py
```

Pour lancer le script :

```bash
python ~/gestionnaire_sonneries.py
```

Tu peux garder ton nom actuel (gestionnaire_sonneries2.py) :

```bash
curl -L https://raw.githubusercontent.com/mickeywillis20-hue/gestionnaire-sonneries/main/gestionnaire_sonneries.py -o ~/gestionnaire_sonneries2.py
python ~/gestionnaire_sonneries2.py
```

## Commandes utiles

```bash
python ~/gestionnaire_sonneries.py test 0612345678   # mode test : simule un appel sans rien changer
python ~/gestionnaire_sonneries.py notif 0612345678  # évalue une notification (SONNE ou SILENCE)
python ~/gestionnaire_sonneries.py profil Normal     # change le profil tout de suite
python ~/gestionnaire_sonneries.py serveur           # tableau de bord web sur le port 8080 (ou 8081)
python ~/gestionnaire_sonneries.py planning          # lance le planning automatique une fois
```

Prérequis conseillés : `pkg install python termux-api` et l'application Termux:API, puis `termux-setup-storage`.

## Corrections apportées

1. Évaluation des notifications + commande `notif`.
2. Mode test (`test <numéro>`) qui simule un appel sans rien changer.
3. Contrôle des erreurs de `cmd audio set-ringer-mode`.
4. Arrêt du son d'alerte après 8 secondes.
5. Serveur web sur le port 8080, puis 8081 si le port est pris, avec un message.
6. Le profil choisi s'applique tout de suite au mode sonnerie du téléphone.

## Nouveautés

- Résumé au démarrage : profil actuel, prochain changement du planning, minuteur en cours, plage silencieuse.
- Plage silencieuse : de 22 h à 7 h, seul un contact Super-VIP peut faire sonner (appels et notifications).
  Elle est activée par défaut et se règle dans le menu « Options de notifications » (choix 4).
