# Gestionnaire de sonneries

Script Python pour Termux (Android) qui gère les profils de sonnerie, les contacts (Super-VIP, VIP, Normal, Silencieux), le planning, le minuteur, la plage silencieuse, le journal des appels et un tableau de bord web local.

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

Le script reste volontairement dans un seul fichier : la mise à jour tient en une commande `curl`.

## Commandes utiles

```bash
python ~/gestionnaire_sonneries.py test 0612345678   # mode test : simule un appel sans rien changer
python ~/gestionnaire_sonneries.py notif 0612345678  # évalue une notification (SONNE ou SILENCE)
python ~/gestionnaire_sonneries.py profil Normal     # change le profil tout de suite
python ~/gestionnaire_sonneries.py nuit on           # active la plage silencieuse (sans argument : bascule)
python ~/gestionnaire_sonneries.py nuit off          # coupe la plage silencieuse
python ~/gestionnaire_sonneries.py diagnostic        # vérifie stockage et outils Termux
python ~/gestionnaire_sonneries.py boot              # démarrage auto (appelé par Termux:Boot)
python ~/gestionnaire_sonneries.py serveur           # tableau de bord web sur le port 8080 (ou 8081)
python ~/gestionnaire_sonneries.py planning          # lance le planning automatique une fois
```

Prérequis conseillés : `pkg install python termux-api` et l'application Termux:API, puis `termux-setup-storage`.

## Brancher les vrais appels

Le script ne voit pas les appels tout seul. Une appli d'automatisation l'appelle à chaque appel entrant :

- Tasker + Termux:Tasker, ou MacroDroid avec un plugin Termux.
- Déclencheur : appel entrant.
- Action : lancer cette commande Termux en remplaçant `[numero]` par la variable du numéro de l'appelant :

```bash
python ~/gestionnaire_sonneries.py appel [numero]
```

Pour les notifications (SMS, messages) :

```bash
python ~/gestionnaire_sonneries.py notif [expediteur]
```

Le menu « Outils & extras ➔ Raccourcis & notification » donne aussi ces explications.

## Démarrage automatique (Termux:Boot)

Dans le menu « Outils & extras ➔ Raccourcis & notification ➔ Installer le démarrage automatique », ou avec le choix 3 de ce menu. Le script crée `~/.termux/boot/99-gestionnaire-sonneries.sh`. Il faut installer Termux:Boot (F-Droid), ouvrir l'appli une fois, et couper l'optimisation batterie pour Termux. Au démarrage du téléphone : vérifications (minuteur, planning, Wi-Fi), veilleur du minuteur, et serveur web si activé.

## Corrections apportées

1. Évaluation des notifications + commande `notif`.
2. Mode test (`test <numéro>`) qui simule un appel sans rien changer.
3. Contrôle des erreurs de `cmd audio set-ringer-mode`.
4. Arrêt du son d'alerte après 8 secondes.
5. Serveur web sur le port 8080, puis 8081 si le port est pris, avec un message.
6. Le profil choisi s'applique tout de suite au mode sonnerie du téléphone.

## Nouveautés

- Résumé au démarrage : profil actuel, minuteur en cours, prochain changement du planning, plage silencieuse, diagnostic.
- Plage silencieuse : de 22 h à 7 h (heures modifiables), seul un contact Super-VIP peut faire sonner (appels et notifications). Activée par défaut, réglable dans « Options de notifications » (choix 4 et 5).
- Un nouvel appel annule l'arrêt du son prévu par l'appel précédent.
- Message d'aide clair quand Android refuse de changer le mode sonnerie.
- Diagnostic au lancement et commande `diagnostic`.
- Démarrage automatique via Termux:Boot.
- Raccourcis « Plage silencieuse ON / OFF » pour le widget.
- Recherche d'un contact par nom ou par numéro.
- Historique des changements de profil (menu, web, planning, Wi-Fi, minuteur) et export du journal en fichier texte.
- Serveur web activable / désactivable depuis le menu.

## Tests

Sur un PC, sans téléphone :

```bash
python3 tests/test_sonneries.py
```
