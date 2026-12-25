import os
import re
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
import urllib.parse
import threading
import time
import html
import shlex
import glob

CONFIG_FILE = os.environ.get("SONNERIES_CONFIG", "/sdcard/Download/config_sonneries.json")

# --- STYLE VISUEL (couleurs & mise en page) ---
LARGEUR = 48
RESET = "\033[0m"
GRAS = "\033[1m"
GRIS = "\033[90m"
ROUGE = "\033[91m"
VERT = "\033[92m"
JAUNE = "\033[93m"
MAGENTA = "\033[95m"
CYAN = "\033[96m"
# Palette B : titres bleu, chiffres orange doré, numéros de téléphone saumon
TITRE = "\033[38;5;69m"
CHIFFRE = "\033[38;5;214m"
TEL = "\033[38;5;210m"

COULEURS_MODES = {"Super-VIP": MAGENTA, "VIP": JAUNE, "Normal": VERT, "Silencieux": GRIS}
ICONES_MODES = {"Super-VIP": "👑", "VIP": "⭐", "Normal": "👤", "Silencieux": "🔇"}
COULEURS_PROFILS = {"Normal": VERT, "Au Boulot": JAUNE, "Ne Pas Déranger": ROUGE, "Vibreur": CYAN}
MODES_SONNERIE_PROFIL = {"Normal": 2, "Au Boulot": 2, "Ne Pas Déranger": 0, "Vibreur": 1}

def couleur(texte, code):
    return f"{code}{texte}{RESET}"

def badge_mode(mode):
    return couleur(f"{ICONES_MODES.get(mode, '•')} {mode}", COULEURS_MODES.get(mode, CYAN))

def etat(valeur):
    return couleur("● ACTIVÉ", VERT) if valeur else couleur("○ désactivé", GRIS)

def titre(texte, c=None):
    c = c or TITRE
    print()
    print(couleur("━" * LARGEUR, c))
    print(couleur(f"  {texte}", GRAS + c))
    print(couleur("━" * LARGEUR, c))

def section(texte):
    reste = max(3, LARGEUR - len(texte) - 4)
    print()
    print(couleur(f"── {texte} " + "─" * reste, GRAS + TITRE))

def ligne_choix(numero, texte, detail=""):
    print(f" {couleur(str(numero), GRAS + CHIFFRE)}  {texte}")
    if detail:
        print(couleur(f"      {detail}", GRIS))

_MESSAGES_EN_ATTENTE = []

def _afficher_message(prefixe, msg):
    ligne = prefixe + msg
    print(ligne)
    _MESSAGES_EN_ATTENTE.append(ligne)

def ok(msg):
    _afficher_message(couleur("✔ ", VERT), msg)

def erreur(msg):
    _afficher_message(couleur("✖ ", ROUGE), msg)

def info(msg):
    _afficher_message(couleur("ℹ ", CYAN), msg)

def nouvel_ecran():
    """Efface l'écran, puis réaffiche les derniers messages (succès / erreurs)"""
    messages = list(_MESSAGES_EN_ATTENTE)
    _MESSAGES_EN_ATTENTE.clear()
    print("\033[2J\033[H", end="")
    for m in messages:
        print(m)

def invite(texte):
    return couleur("➤ ", CYAN) + texte

# Thèmes : (nom affiché, couleur titres, couleur chiffres, couleur numéros)
THEMES = {
    "B": ("Palette B · bleu / orange / saumon", 69, 214, 210),
    "A": ("Palette A · orange / cyan / violet", 208, 51, 141),
    "Néon": ("Néon · rose / cyan / vert", 201, 51, 118),
    "Sombre": ("Sombre · gris discret", 245, 252, 109),
}

def appliquer_theme(cle):
    global TITRE, CHIFFRE, TEL
    _, t, c, p = THEMES.get(cle, THEMES["B"])
    TITRE, CHIFFRE, TEL = (f"\033[38;5;{n}m" for n in (t, c, p))

def afficher_banniere(anime=True):
    """Dessin de démarrage : gros VIP avec couronne, dégradé et ondes animées"""
    pause = 0.07 if anime else 0
    degrade = [213, 177, 141, 105, 69]
    logo = [
        r"   __     __  ___  ____",
        r"   \ \   / / |_ _||  _ \ ",
        r"    \ \ / /   | | | |_) |",
        r"     \ V /    | | |  __/",
        r"      \_/    |___||_|",
    ]
    print()
    gauche = ["   ", "  )", " ))", ")))"]
    droite = ["   ", "(  ", "(( ", "((("]
    frames = list(range(4)) * 2 if anime else [3]
    for n in frames:
        ligne = "        " + couleur(gauche[n], TEL) + couleur("♛", GRAS + CHIFFRE) + couleur(droite[n], TEL)
        print("\r" + ligne, end="", flush=True)
        time.sleep(pause * 1.5)
    print()
    for i, texte in enumerate(logo):
        print(f"\033[1m\033[38;5;{degrade[i]}m{texte}{RESET}")
        time.sleep(pause)
    print()
    print(couleur("   SONNERIES · APPELS · CONTACTS", GRAS + TEL))
    print()
    input(invite("Appuie sur Entrée pour démarrer "))

def config_par_defaut():
    return {
        "profil_actuel": "Normal",
        "regles_globales": {
            "inconnus_silencieux": True,
            "notifications_inconnues_silencieuses": True,
            "bloquer_toutes_notifications": False
        },
        "plage_silencieuse": {"actif": True, "debut": "22:00", "fin": "07:00"},
        "serveur_web": True,
        "contacts": {}
    }

def charger_config():
    """Charge la configuration (avec repli sur la copie de secours si le fichier est abîmé)"""
    for chemin in (CONFIG_FILE, CONFIG_FILE + ".bak"):
        if os.path.exists(chemin):
            try:
                with open(chemin, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                if chemin == CONFIG_FILE:
                    erreur("Fichier de config illisible : essai avec la copie de secours.")
    return config_par_defaut()

def sauvegarder_config(data):
    """Sauvegarde la configuration (copie de secours .bak + écriture sécurisée)"""
    try:
        # Copie de secours, uniquement si le fichier actuel est valide
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    json.load(f)
                shutil.copy2(CONFIG_FILE, CONFIG_FILE + ".bak")
            except Exception:
                pass
        # Écriture dans un fichier temporaire puis remplacement
        tmp = CONFIG_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        try:
            os.replace(tmp, CONFIG_FILE)
        except OSError:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    except (PermissionError, FileNotFoundError):
        erreur("Stockage inaccessible : lance 'termux-setup-storage' puis autorise l'accès.")
    except Exception as e:
        erreur(f"Erreur lors de la sauvegarde : {e}")
    return False

def verifier_stockage():
    """Prévient si le dossier de la config n'est pas accessible en écriture"""
    dossier = os.path.dirname(CONFIG_FILE)
    if not (os.path.isdir(dossier) and os.access(dossier, os.W_OK)):
        erreur(f"Dossier {dossier} inaccessible : lance 'termux-setup-storage'.")

def memes_numeros(a, b):
    """Compare deux numéros quel que soit le format (06 12..., +33 6 12..., 0033...)"""
    ca = re.sub(r"\D", "", a or "")
    cb = re.sub(r"\D", "", b or "")
    if not ca or not cb:
        return False
    if len(ca) >= 9 and len(cb) >= 9:
        return ca[-9:] == cb[-9:]
    return ca == cb

# --- COMMANDE ANDROID : MODE SONNERIE (avec contrôle des erreurs) ---
_AVERTISSEMENT_SONNERIE = False

def cmd_sonnerie(mode, verbeux=False):
    """Change le mode sonnerie du téléphone (2 = sonnerie, 1 = vibreur, 0 = silence).
    Retourne True si android a accepté, False sinon (et prévient une seule fois)."""
    global _AVERTISSEMENT_SONNERIE
    try:
        res = subprocess.run(["cmd", "audio", "set-ringer-mode", str(mode)],
                             check=False, capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            return True
        detail = (res.stderr or res.stdout or "").strip().splitlines()
        detail = detail[-1] if detail else f"code {res.returncode}"
    except Exception as e:
        detail = str(e)
    if verbeux or not _AVERTISSEMENT_SONNERIE:
        _AVERTISSEMENT_SONNERIE = True
        erreur(f"Android a refusé de changer le mode sonnerie ({detail}).")
        print(couleur("  Que faire :", GRIS))
        print(couleur("  1. Teste à la main : cmd audio set-ringer-mode 0", GRIS))
        print(couleur("  2. Autorise Termux dans les réglages Android (Notifications, Ne Pas Déranger).", GRIS))
        print(couleur("  3. Coupe l'optimisation batterie pour Termux.", GRIS))
        print(couleur("  Le reste du script continue de fonctionner.", GRIS))
    return False

def mode_sonnerie_pour_profil(profil):
    """Mode sonnerie à appliquer tout de suite quand on choisit un profil"""
    return MODES_SONNERIE_PROFIL.get(profil, 2)

# --- PLAGE SILENCIEUSE (NUIT) ---
PLAGE_SILENCIEUSE_DEFAUT = {"actif": True, "debut": "22:00", "fin": "07:00"}

def dans_intervalle_horaire(debut, fin, maintenant):
    """Vrai si l'heure de 'maintenant' est entre debut et fin (plage qui peut passer minuit)"""
    h = maintenant.strftime("%H:%M")
    if debut <= fin:
        return debut <= h < fin
    return h >= debut or h < fin

def plage_silencieuse_active(data=None, maintenant=None):
    """Vrai si la plage silencieuse est activée et que l'heure actuelle est dedans.
    Pendant cette plage, seul un contact Super-VIP peut faire sonner."""
    data = data if data is not None else charger_config()
    cfg = {**PLAGE_SILENCIEUSE_DEFAUT, **data.get("plage_silencieuse", {})}
    if not cfg.get("actif"):
        return False
    return dans_intervalle_horaire(cfg["debut"], cfg["fin"], maintenant or datetime.now())

def libelle_plage_silencieuse(data=None):
    """Texte court de la plage silencieuse, par exemple '22h-7h'"""
    data = data if data is not None else charger_config()
    cfg = {**PLAGE_SILENCIEUSE_DEFAUT, **data.get("plage_silencieuse", {})}
    def court(t):
        hh, mm = t.split(":")[:2]
        return f"{int(hh)}h{mm}" if mm != "00" else f"{int(hh)}h"
    return f"{court(cfg['debut'])}-{court(cfg['fin'])}"

def analyser_plage(saisie):
    """'22:00-07:00' -> ('22:00', '07:00'), sinon None"""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})\s*[-–>→]+\s*(\d{1,2}):(\d{2})", saisie.strip())
    if m and int(m.group(1)) < 24 and int(m.group(3)) < 24 and int(m.group(2)) < 60 and int(m.group(4)) < 60:
        return f"{int(m.group(1)):02d}:{m.group(2)}", f"{int(m.group(3)):02d}:{m.group(4)}"
    return None

def regler_plage_silencieuse(actif):
    """Active ou coupe la plage silencieuse et retourne le nouvel état"""
    data = charger_config()
    cfg = {**PLAGE_SILENCIEUSE_DEFAUT, **data.get("plage_silencieuse", {})}
    cfg["actif"] = bool(actif)
    data["plage_silencieuse"] = cfg
    sauvegarder_config(data)
    ok(f"Plage silencieuse ({cfg['debut']} → {cfg['fin']}) : {'activée' if cfg['actif'] else 'coupée'}")
    return cfg["actif"]

# --- PLANNING AUTOMATIQUE ---
PROFILS = ["Normal", "Au Boulot", "Ne Pas Déranger", "Vibreur"]
JOURS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]

def planning_par_defaut():
    return {
        "actif": False,
        "jours": [0, 1, 2, 3, 4],
        "debut": "09:00",
        "fin": "18:00",
        "profil_dans_plage": "Au Boulot",
        "profil_hors_plage": "Normal"
    }

def dans_la_plage(planning, maintenant):
    """Vrai si on est dans un jour et un horaire du planning"""
    if maintenant.weekday() not in planning.get("jours", []):
        return False
    h = maintenant.strftime("%H:%M")
    debut, fin = planning.get("debut", "09:00"), planning.get("fin", "18:00")
    if debut <= fin:
        return debut <= h < fin
    return h >= debut or h < fin  # plage qui passe minuit

def appliquer_planning(verbeux=True):
    """Bascule le profil uniquement quand on entre ou sort de la plage horaire
    (un changement manuel reste donc en place jusqu'à la prochaine bascule)"""
    data = charger_config()
    planning = {**planning_par_defaut(), **data.get("planning", {})}
    if not planning["actif"] or data.get("minuteur"):
        return False
    etat_plage = "dans" if dans_la_plage(planning, datetime.now()) else "hors"
    if data.get("planning_etat") == etat_plage:
        return False
    cible = planning["profil_dans_plage"] if etat_plage == "dans" else planning["profil_hors_plage"]
    ancien = data.get("profil_actuel", "Normal")
    data["planning_etat"] = etat_plage
    data["profil_actuel"] = cible
    sauvegarder_config(data)
    if ancien != cible:
        enregistrer_changement_profil(cible, "planning", ancien)
    cmd_sonnerie(mode_sonnerie_pour_profil(cible))
    maj_notification(data)
    if verbeux:
        info(f"Planning : profil basculé vers {cible}")
    return True

# --- NOYAU : chemins, journal, profils ---
def chemin_script():
    return os.path.abspath(__file__)

def chemin_journal():
    return os.path.join(os.path.dirname(CONFIG_FILE), "journal_sonneries.json")

def lire_journal():
    try:
        with open(chemin_journal(), "r", encoding="utf-8") as f:
            entrees = json.load(f)
        return entrees if isinstance(entrees, list) else []
    except Exception:
        return []

def ecrire_journal(entrees):
    try:
        tmp = chemin_journal() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(entrees[-300:], f, indent=1, ensure_ascii=False)
        os.replace(tmp, chemin_journal())
    except Exception:
        pass

def enregistrer_appel(numero, nom, mode, profil, decision, raison="profil", sms=False):
    entrees = lire_journal()
    entrees.append({
        "date": datetime.now().isoformat(timespec="seconds"),
        "numero": numero, "nom": nom, "mode": mode, "profil": profil,
        "decision": decision, "raison": raison, "sms": sms
    })
    ecrire_journal(entrees)

def statistiques_du_jour():
    aujourdhui = datetime.now().date().isoformat()
    jour = [e for e in lire_journal() if str(e.get("date", "")).startswith(aujourdhui)]
    return {
        "total": len(jour),
        "sonne": sum(1 for e in jour if e.get("decision") == "sonne"),
        "silence": sum(1 for e in jour if e.get("decision") in ("silence", "vibre")),
        "urgence": sum(1 for e in jour if e.get("raison") == "urgence"),
    }

def definir_profil(nom, verbeux=True, source="menu"):
    """Point d'entrée unique pour changer de profil (menu, web, raccourcis, notification)"""
    if nom not in PROFILS:
        erreur(f"Profil inconnu : {nom}")
        return False
    data = charger_config()
    ancien = data.get("profil_actuel", "Normal")
    data["profil_actuel"] = nom
    sauvegarder_config(data)
    if ancien != nom:
        enregistrer_changement_profil(nom, source, ancien)
    cmd_sonnerie(mode_sonnerie_pour_profil(nom))
    maj_notification(data)
    if verbeux:
        ok(f"Profil défini sur : {nom}")
    return True

# --- HISTORIQUE DES CHANGEMENTS DE PROFIL ---
def chemin_historique_profils():
    return os.path.join(os.path.dirname(CONFIG_FILE), "historique_profils.json")

def lire_historique_profils():
    try:
        with open(chemin_historique_profils(), "r", encoding="utf-8") as f:
            entrees = json.load(f)
        return entrees if isinstance(entrees, list) else []
    except Exception:
        return []

def enregistrer_changement_profil(profil, source="menu", ancien=None):
    """Ajoute une ligne à l'historique des changements de profil"""
    entrees = lire_historique_profils()
    entrees.append({
        "date": datetime.now().isoformat(timespec="seconds"),
        "profil": profil, "ancien": ancien, "source": source
    })
    try:
        tmp = chemin_historique_profils() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(entrees[-300:], f, indent=1, ensure_ascii=False)
        os.replace(tmp, chemin_historique_profils())
    except Exception:
        pass

# --- DIAGNOSTIC ---
def diagnostic():
    """Vérifie le stockage et les outils Termux. Retourne une liste (nom, ok, détail)"""
    resultats = []
    dossier = os.path.dirname(CONFIG_FILE)
    stockage = os.path.isdir(dossier) and os.access(dossier, os.W_OK)
    resultats.append(("Stockage (config)", stockage, dossier if stockage else "lance termux-setup-storage puis autorise l'accès"))
    outils = [
        ("Termux:API", "termux-notification", "pkg install termux-api"),
        ("Vibration", "termux-vibrate", "pkg install termux-api"),
        ("Son d'alerte", "termux-media-player", "pkg install termux-api"),
        ("Répertoire", "termux-contact-list", "pkg install termux-api"),
        ("Mode sonnerie", "cmd", "commande Android absente"),
    ]
    for nom, util, remede in outils:
        trouve = shutil.which(util) is not None
        resultats.append((nom, trouve, util if trouve else f"{util} absent : {remede}"))
    return resultats

def afficher_diagnostic():
    titre("🩺 DIAGNOSTIC")
    for nom, okk, detail in diagnostic():
        marque = etat(okk) if okk else couleur("○ absent", ROUGE)
        print(f"  {nom:<22} {marque}  {couleur(detail, GRIS)}")
    print()
    print(couleur("  Le script marche sans tout ; certaines fonctions sont simplement limitées.", GRIS))
    print()

# --- DÉMARRAGE AUTOMATIQUE (Termux:Boot) ---
def creer_script_demarrage():
    """Installe un script Termux:Boot : tick, veilleur du minuteur et serveur web au démarrage"""
    dossier = os.path.expanduser("~/.termux/boot")
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, "99-gestionnaire-sonneries.sh")
    commande = f"{shlex.quote(sys.executable)} {shlex.quote(chemin_script())} boot"
    contenu = (
        "#!/data/data/com.termux/files/usr/bin/sh\n"
        "termux-wake-lock\n"
        f"nohup {commande} >/dev/null 2>&1 &\n"
    )
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(contenu)
    os.chmod(chemin, 0o755)
    return chemin

def boot():
    """Commande 'boot' lancée par Termux:Boot au démarrage du téléphone"""
    verifier_minuteur(verbeux=False)
    appliquer_planning(verbeux=False)
    appliquer_wifi(verbeux=False)
    data = charger_config()
    if minuteur_actif(data):
        lancer_veilleur_minuteur()
    if data.get("serveur_web", True):
        lancer_serveur_web()

# --- NOTIFICATION PERMANENTE (Termux:API) ---
ID_NOTIFICATION = "gestionnaire_sonneries"

def maj_notification(data=None):
    data = data if data is not None else charger_config()
    if not data.get("notification_permanente"):
        return
    profil = data.get("profil_actuel", "Normal")
    contenu = "Touche un bouton pour changer de profil"
    minut = minuteur_actif(data)
    if minut:
        contenu = f"Minuteur jusqu'à {datetime.fromisoformat(minut['fin']):%H:%M}"
    commande = [
        "termux-notification", "--id", ID_NOTIFICATION, "--ongoing", "--alert-once",
        "--priority", "low", "--title", f"Profil : {profil}", "--content", contenu
    ]
    for i, autre in enumerate([x for x in PROFILS if x != profil][:3], 1):
        action = f"{shlex.quote(sys.executable)} {shlex.quote(chemin_script())} profil {shlex.quote(autre)}"
        commande += [f"--button{i}", autre, f"--button{i}-action", action]
    try:
        subprocess.run(commande, check=False, timeout=10, capture_output=True)
    except Exception:
        pass

def retirer_notification():
    try:
        subprocess.run(["termux-notification-remove", ID_NOTIFICATION], check=False, timeout=10, capture_output=True)
    except Exception:
        pass

# --- MINUTEUR ---
def minuteur_actif(data):
    m = data.get("minuteur")
    if not m:
        return None
    try:
        if datetime.now() < datetime.fromisoformat(m["fin"]):
            return m
    except Exception:
        pass
    return None

def texte_reste(fin):
    secondes = int((fin - datetime.now()).total_seconds())
    if secondes <= 0:
        return "terminé"
    h, m = divmod(secondes // 60, 60)
    return f"{h}h{m:02d}" if h else f"{max(1, m)} min"

def lancer_veilleur_minuteur():
    """Petit processus détaché qui restaure le profil pile à la fin du minuteur"""
    try:
        subprocess.Popen([sys.executable, chemin_script(), "veilleur"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        pass

def demarrer_minuteur(minutes, profil="Ne Pas Déranger", veilleur=True):
    data = charger_config()
    deja = data.get("minuteur")
    precedent = deja.get("precedent") if deja else data.get("profil_actuel", "Normal")
    fin = datetime.now() + timedelta(minutes=minutes)
    data["minuteur"] = {"fin": fin.isoformat(timespec="seconds"), "profil": profil, "precedent": precedent}
    data["profil_actuel"] = profil
    sauvegarder_config(data)
    if precedent != profil:
        enregistrer_changement_profil(profil, "minuteur", precedent)
    cmd_sonnerie(mode_sonnerie_pour_profil(profil))
    maj_notification(data)
    if veilleur:
        lancer_veilleur_minuteur()
    ok(f"Minuteur lancé : {profil} jusqu'à {fin:%H:%M}")

def terminer_minuteur(message):
    data = charger_config()
    m = data.pop("minuteur", None)
    if not m:
        return False
    retour = m.get("precedent", "Normal")
    if retour != m.get("profil"):
        enregistrer_changement_profil(retour, "minuteur", m.get("profil"))
    data["profil_actuel"] = retour
    planning = data.get("planning", {})
    if planning.get("actif"):
        data["planning_etat"] = None
    sauvegarder_config(data)
    appliquer_planning(verbeux=False)
    cmd_sonnerie(mode_sonnerie_pour_profil(charger_config().get("profil_actuel", "Normal")))
    maj_notification()
    info(f"{message} Retour au profil {charger_config().get('profil_actuel', 'Normal')}.")
    return True

def verifier_minuteur(verbeux=True):
    data = charger_config()
    if data.get("minuteur") and not minuteur_actif(data):
        return terminer_minuteur("Minuteur terminé.")
    return False

def arreter_minuteur():
    if not terminer_minuteur("Minuteur arrêté."):
        info("Aucun minuteur en cours.")

def veilleur():
    """Processus d'arrière-plan : attend la fin du minuteur puis restaure le profil"""
    while True:
        data = charger_config()
        m = data.get("minuteur")
        if not m:
            return
        try:
            reste = (datetime.fromisoformat(m["fin"]) - datetime.now()).total_seconds()
        except Exception:
            return
        if reste <= 0:
            verifier_minuteur(verbeux=False)
            return
        time.sleep(min(reste, 20))

# --- PROFIL SELON LE WI-FI (Termux:API) ---
def ssid_actuel():
    try:
        res = subprocess.run(["termux-wifi-connectioninfo"], capture_output=True, text=True, timeout=10)
        ssid = json.loads(res.stdout).get("ssid")
        if not ssid or "unknown" in ssid.lower():
            return None
        return ssid.strip('"')
    except Exception:
        return None

def appliquer_wifi(verbeux=True):
    data = charger_config()
    regles = data.get("wifi_regles", {})
    if not regles or data.get("minuteur"):
        return False
    ssid = ssid_actuel()
    etat_wifi = data.get("wifi_etat", {})
    dernier = etat_wifi.get("ssid")
    if ssid == dernier:
        return False
    ancien = data.get("profil_actuel", "Normal")
    if ssid in regles:
        precedent = etat_wifi.get("precedent") if dernier in regles else data.get("profil_actuel", "Normal")
        data["wifi_etat"] = {"ssid": ssid, "precedent": precedent}
        data["profil_actuel"] = regles[ssid]
        message = f"Wi-Fi {ssid} : profil basculé vers {regles[ssid]}"
    elif dernier in regles:
        retour = etat_wifi.get("precedent") or "Normal"
        data["wifi_etat"] = {"ssid": ssid, "precedent": None}
        data["profil_actuel"] = retour
        message = f"Wi-Fi {dernier} quitté : retour au profil {retour}"
    else:
        data["wifi_etat"] = {"ssid": ssid, "precedent": None}
        message = None
    sauvegarder_config(data)
    if message:
        if ancien != data.get("profil_actuel"):
            enregistrer_changement_profil(data.get("profil_actuel", "Normal"), "wifi", ancien)
        cmd_sonnerie(mode_sonnerie_pour_profil(data.get("profil_actuel", "Normal")))
    maj_notification(data)
    if message and verbeux:
        info(message)
    return message is not None

def tick(verbeux=True):
    """Vérifications périodiques : minuteur, planning, Wi-Fi"""
    verifier_minuteur(verbeux)
    appliquer_planning(verbeux)
    appliquer_wifi(verbeux)

# --- ANTI-URGENCE, SMS AUTO, VIBRATIONS ---
ANTI_URGENCE_DEFAUT = {"actif": False, "appels": 2, "minutes": 5}
SMS_AUTO_DEFAUT = {
    "actif": False,
    "message": "Je ne peux pas répondre pour le moment, je te rappelle dès que possible.",
    "categories": ["VIP", "Normal"],
    "inconnus": False,
    "delai_minutes": 30
}
VIBRATIONS = {"aucune": [], "courte": [300], "double": [300, 300], "longue": [1500]}

def anti_urgence_declenchee(data, numero):
    cfg = {**ANTI_URGENCE_DEFAUT, **data.get("anti_urgence", {})}
    if not cfg["actif"] or not numero:
        return False
    limite = datetime.now() - timedelta(minutes=cfg["minutes"])
    recents = 0
    for e in lire_journal():
        try:
            quand = datetime.fromisoformat(e["date"])
        except Exception:
            continue
        if quand >= limite and memes_numeros(e.get("numero", ""), numero):
            recents += 1
    return recents >= cfg["appels"] - 1

def sms_a_envoyer(data, numero, contact_trouve, mode_contact):
    cfg = {**SMS_AUTO_DEFAUT, **data.get("sms_auto", {})}
    if not cfg["actif"] or not numero:
        return None
    cible = (mode_contact in cfg["categories"]) if contact_trouve else cfg["inconnus"]
    if not cible:
        return None
    limite = datetime.now() - timedelta(minutes=cfg["delai_minutes"])
    for e in lire_journal():
        try:
            quand = datetime.fromisoformat(e["date"])
        except Exception:
            continue
        if e.get("sms") and quand >= limite and memes_numeros(e.get("numero", ""), numero):
            return None
    return cfg["message"]

def envoyer_sms(numero, message):
    try:
        subprocess.run(["termux-sms-send", "-n", numero, message], check=False, timeout=20)
        return True
    except Exception:
        return False

_MINUTEUR_SON = None

def arreter_son_apres(delai=8):
    """Coupe le son d'alerte lancé par termux-media-player après quelques secondes.
    Un nouvel appel annule l'arrêt prévu par l'appel précédent."""
    global _MINUTEUR_SON
    if _MINUTEUR_SON is not None:
        _MINUTEUR_SON.cancel()
    def _stop():
        global _MINUTEUR_SON
        _MINUTEUR_SON = None
        try:
            subprocess.run(["termux-media-player", "stop"], check=False, timeout=5, capture_output=True)
        except Exception:
            pass
    try:
        _MINUTEUR_SON = threading.Timer(delai, _stop)
        _MINUTEUR_SON.daemon = True
        _MINUTEUR_SON.start()
    except Exception:
        _MINUTEUR_SON = None

def jouer_personnalisation(data, categorie, infos_contact):
    """Vibration et son d'alerte propres à la catégorie (ou au contact)"""
    perso = data.get("personnalisation", {}).get(categorie or "", {})
    son = (infos_contact or {}).get("sonnerie_appel") or perso.get("son", "")
    try:
        for i, ms in enumerate(VIBRATIONS.get(perso.get("vibration", "aucune"), [])):
            if i:
                time.sleep(0.3)
            subprocess.run(["termux-vibrate", "-d", str(ms), "-f"], check=False, timeout=5)
        if son and os.path.exists(son):
            subprocess.Popen(["termux-media-player", "play", son],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            arreter_son_apres(8)
    except Exception:
        pass

# --- NOTIFICATIONS : ÉVALUATION ---
def eval_notification(expediteur, est_inconnu=False):
    """Décide si une notification (SMS, message...) doit sonner ou rester silencieuse.
    Retourne (decision, raison, message) avec decision = 'sonne' ou 'silence'."""
    data = charger_config()
    regles = data.get("regles_globales", {})
    contacts = data.get("contacts", {})

    if regles.get("bloquer_toutes_notifications", False):
        return "silence", "blocage_total", "Notification bloquée (blocage total actif)."

    nuit = plage_silencieuse_active(data)
    texte_nuit = libelle_plage_silencieuse(data)

    if est_inconnu:
        if nuit:
            return "silence", "plage_silencieuse", f"Notification silencieuse (plage silencieuse {texte_nuit}, sauf Super-VIP)."
        if regles.get("notifications_inconnues_silencieuses", True):
            return "silence", "inconnu", "Notification d'un inconnu rendue silencieuse."
        return "sonne", "inconnu_autorise", "Notification d'un inconnu autorisée."

    mode_contact = None
    nom_trouve = ""
    for nom, infos in contacts.items():
        if nom.lower() == str(expediteur).lower() or memes_numeros(infos.get("numero", ""), expediteur):
            mode_contact = infos.get("mode", "Normal")
            nom_trouve = nom
            break

    if mode_contact is None:
        if nuit:
            return "silence", "plage_silencieuse", f"Notification silencieuse (plage silencieuse {texte_nuit}, sauf Super-VIP)."
        if regles.get("notifications_inconnues_silencieuses", True):
            return "silence", "inconnu", "Notification d'un numéro non répertorié rendue silencieuse."
        return "sonne", "non_classe", "Notification autorisée (numéro non répertorié)."

    if mode_contact == "Super-VIP":
        return "sonne", "super-vip", f"Notification prioritaire autorisée pour {nom_trouve} (Super-VIP)."
    if nuit:
        return "silence", "plage_silencieuse", f"Notification de {nom_trouve} silencieuse (plage silencieuse {texte_nuit}, sauf Super-VIP)."
    if mode_contact == "Silencieux":
        return "silence", "silencieux", f"Notification de {nom_trouve} bloquée (contact en mode Silencieux)."
    if mode_contact == "VIP":
        return "sonne", "vip", f"Notification prioritaire autorisée pour {nom_trouve} (VIP)."
    return "sonne", "normal", f"Notification autorisée pour {nom_trouve}."

def evaluer_notification(expediteur, est_inconnu=False):
    """Ancienne interface : retourne True si la notification doit sonner"""
    decision, _, message = eval_notification(expediteur, est_inconnu)
    print(message)
    return decision == "sonne"

# --- TABLEAU DE BORD ---
JOURS_LONGS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]
MODES = ["Super-VIP", "VIP", "Normal", "Silencieux"]

def date_en_francais(dt):
    return f"{JOURS_LONGS[dt.weekday()]} {dt.day} {MOIS[dt.month - 1]} · {dt:%H:%M}"

def prochain_changement(planning, maintenant):
    """(date, profil) du prochain changement du planning, ou None"""
    if not planning.get("actif"):
        return None
    avant = dans_la_plage(planning, maintenant)
    t = maintenant.replace(second=0, microsecond=0)
    for _ in range(7 * 24 * 60):
        t += timedelta(minutes=1)
        if dans_la_plage(planning, t) != avant:
            cible = planning["profil_hors_plage"] if avant else planning["profil_dans_plage"]
            return t, cible
    return None

def barre(n, maximum, largeur=12):
    if n <= 0 or maximum <= 0:
        return ""
    return "▇" * max(1, round(n / maximum * largeur))

def afficher_tableau_de_bord(data):
    maintenant = datetime.now()
    profil = data.get("profil_actuel", "Normal")
    regles = data.get("regles_globales", {})
    couleur_profil = COULEURS_PROFILS.get(profil, CYAN)
    print(f"  🕐 {couleur(date_en_francais(maintenant), GRAS)}")
    print(f"  📌 Profil actuel        {couleur('[ ' + profil.upper() + ' ]', GRAS + couleur_profil)}")
    minut = minuteur_actif(data)
    if minut:
        fin = datetime.fromisoformat(minut["fin"])
        print(f"  ⏳ Minuteur             {couleur('reste ' + texte_reste(fin), GRAS + JAUNE)} (→ {minut.get('precedent', 'Normal')})")
    planning = {**planning_par_defaut(), **data.get("planning", {})}
    prochain = prochain_changement(planning, maintenant)
    if prochain and not minut:
        quand, cible = prochain
        jour = "" if quand.date() == maintenant.date() else f"{JOURS[quand.weekday()]} "
        print(f"  ⏭️  Prochain changement  {couleur(f'{jour}{quand:%H:%M}', GRAS)} → {couleur(cible, COULEURS_PROFILS.get(cible, CYAN))}")
    print(f"  🔒 Inconnus silencieux  {etat(regles.get('inconnus_silencieux', True))}")
    print(f"  🔕 Notifs inconnues     {etat(regles.get('notifications_inconnues_silencieuses', True))}")
    print(f"  🚫 Blocage total notifs {etat(regles.get('bloquer_toutes_notifications', False))}")
    cfg_nuit = {**PLAGE_SILENCIEUSE_DEFAUT, **data.get("plage_silencieuse", {})}
    print(f"  🌙 Plage silencieuse    {etat(cfg_nuit['actif'])} ({cfg_nuit['debut']} → {cfg_nuit['fin']}, sauf Super-VIP)")

    contacts = data.get("contacts", {})
    nombres = {m: sum(1 for i in contacts.values() if i.get("mode", "VIP") == m) for m in MODES}
    maximum = max(nombres.values()) if nombres else 0
    section(f"👥 CONTACTS ({len(contacts)})")
    for m in MODES:
        print(f"  {badge_mode(m):<22} {couleur(barre(nombres[m], maximum), COULEURS_MODES[m])} {nombres[m]}")
    st = statistiques_du_jour()
    print(f"\n  📞 Aujourd'hui : {couleur(str(st['total']), GRAS)} appels · "
          f"{st['sonne']} 🔔 · {st['silence']} 🔕 · {st['urgence']} 🚨")

def decider_sonnerie(profil_actuel, contact_trouve, mode_contact, regles, nom_contact):
    """Retourne (mode_sonnerie, message) : 2 = sonnerie, 1 = vibreur, 0 = silence"""
    if contact_trouve and mode_contact == "Super-VIP":
        return 2, f"[✔] Super-VIP reconnu : {nom_contact} ! Passage forcé en sonnerie."
    if profil_actuel == "Ne Pas Déranger":
        return 0, "[✔] Mode Ne Pas Déranger actif : Silencieux total."
    if profil_actuel == "Vibreur":
        return 1, "[✔] Mode Vibreur actif : Forcé en vibreur pour tout le monde."
    if contact_trouve:
        message = f"[✔] Contact reconnu : {nom_contact} (Mode: {mode_contact})"
        if profil_actuel == "Au Boulot":
            return (2 if mode_contact in ["Super-VIP", "VIP"] else 0), message
        return (0 if mode_contact == "Silencieux" else 2), message
    message = "[*] Numéro inconnu ou non répertorié."
    if profil_actuel == "Au Boulot" and regles.get("inconnus_silencieux", True):
        return 0, message
    return 2, message

def analyser_appel(numero_entrant, data=None):
    """Calcule ce qui se passerait pour un appel entrant, sans rien changer.
    Retourne un dict avec contact, mode, profil, mode_sonnerie, decision, raison, message."""
    data = data if data is not None else charger_config()
    profil_actuel = data.get("profil_actuel", "Normal")
    contacts = data.get("contacts", {})
    regles = data.get("regles_globales", {})

    contact_trouve = False
    mode_contact = "Normal"
    nom_contact = ""
    infos_contact = None
    for nom, infos in contacts.items():
        if memes_numeros(infos.get("numero", ""), numero_entrant):
            contact_trouve = True
            mode_contact = infos.get("mode", "VIP")
            nom_contact = nom
            infos_contact = infos
            break

    mode_sonnerie, message = decider_sonnerie(profil_actuel, contact_trouve, mode_contact, regles, nom_contact)
    raison = "profil"
    if plage_silencieuse_active(data) and not (contact_trouve and mode_contact == "Super-VIP"):
        mode_sonnerie, raison = 0, "plage_silencieuse"
        message += f"\n[🌙] Plage silencieuse ({libelle_plage_silencieuse(data)}) : seul un Super-VIP peut sonner."
    elif (mode_sonnerie != 2 and not (contact_trouve and mode_contact == "Silencieux")
            and anti_urgence_declenchee(data, numero_entrant)):
        mode_sonnerie, raison = 2, "urgence"
        message += "\n[🚨] Appel répété : sonnerie forcée (anti-urgence)."

    return {
        "numero": numero_entrant, "contact_trouve": contact_trouve, "nom": nom_contact,
        "mode_contact": mode_contact if contact_trouve else None, "infos_contact": infos_contact,
        "profil": profil_actuel, "mode_sonnerie": mode_sonnerie,
        "decision": {2: "sonne", 1: "vibre", 0: "silence"}[mode_sonnerie],
        "raison": raison, "message": message,
    }

def gerer_appel_entrant(numero_entrant):
    """Gère l'application des profils et des règles selon les niveaux (Super-VIP, VIP, Normal, Silencieux)"""
    verifier_minuteur(verbeux=False)
    appliquer_planning(verbeux=False)
    data = charger_config()

    print(f"[*] Profil actif : {data.get('profil_actuel', 'Normal')}")
    print(f"[*] Appel entrant de : {numero_entrant}")

    resultat = analyser_appel(numero_entrant, data)
    print(resultat["message"])
    mode_sonnerie = resultat["mode_sonnerie"]

    cmd_sonnerie(mode_sonnerie)

    # 4. VIBRATION / SON PERSONNALISÉS, OU SMS AUTOMATIQUE SI L'APPEL N'A PAS SONNÉ
    sms_envoye = False
    if mode_sonnerie == 2:
        jouer_personnalisation(data, resultat["mode_contact"], resultat["infos_contact"])
    else:
        texte_sms = sms_a_envoyer(data, numero_entrant, resultat["contact_trouve"], resultat["mode_contact"] or "Normal")
        if texte_sms:
            sms_envoye = envoyer_sms(numero_entrant, texte_sms)
            if sms_envoye:
                print("[✉] SMS automatique envoyé.")

    enregistrer_appel(numero_entrant, resultat["nom"], resultat["mode_contact"],
                      resultat["profil"], resultat["decision"], resultat["raison"], sms_envoye)

def mode_test(numero_entrant):
    """Affiche ce qui se passerait pour un numéro, sans rien modifier sur le téléphone"""
    data = charger_config()
    resultat = analyser_appel(numero_entrant, data)
    print()
    titre("🧪 TEST · AUCUN CHANGEMENT EFFECTUÉ")
    print(f"  Numéro testé        {couleur(numero_entrant, TEL)}")
    print(f"  Profil actif        {couleur(resultat['profil'], GRAS)}")
    if resultat["contact_trouve"]:
        print(f"  Contact             {couleur(resultat['nom'], GRAS)} · {badge_mode(resultat['mode_contact'])}")
    else:
        print(f"  Contact             {couleur('inconnu (non répertorié)', GRIS)}")
    suffixe = {"urgence": " (anti-urgence)", "plage_silencieuse": " (plage silencieuse)"}.get(resultat["raison"], "")
    print(f"  Décision            {couleur(resultat['decision'].upper(), GRAS)}{suffixe}")
    for ligne_message in resultat["message"].splitlines():
        print(f"  {ligne_message}")
    print()
    print(couleur("  Rien n'a été changé, rien n'a été enregistré dans le journal.", GRIS))
    print()

def lister_contacts_repertoire():
    """Retourne les contacts du téléphone triés par nom (None si lecture impossible)"""
    try:
        res = subprocess.run(
            ["termux-contact-list"],
            capture_output=True, text=True, timeout=20
        )
        contacts = json.loads(res.stdout)
    except Exception as e:
        erreur(f"Impossible de lire le répertoire : {e}")
        return None
    contacts = [c for c in contacts if c.get("name")]
    return sorted(contacts, key=lambda c: c["name"].lower())

def trouver_enregistre(contact, enregistres):
    """Retourne les infos enregistrées d'un contact du répertoire (par nom, sinon par numéro), ou None"""
    if contact["name"] in enregistres:
        return enregistres[contact["name"]]
    num = contact.get("number", "")
    if num:
        for infos in enregistres.values():
            if memes_numeros(infos.get("numero", ""), num):
                return infos
    return None

def categorie_du_contact(contact, enregistres):
    """Retourne la catégorie (mode) d'un contact du répertoire, ou None s'il n'est pas classé"""
    infos = trouver_enregistre(contact, enregistres)
    return infos.get("mode", "VIP") if infos else None

def groupe_du_contact(contact, enregistres):
    infos = trouver_enregistre(contact, enregistres)
    return infos.get("groupe", "") if infos else ""

GROUPES_PAR_DEFAUT = ["Famille", "Boulot", "Amis"]

def demander_groupe(data):
    """Propose de ranger les contacts dans un groupe. None = inchangé, '' = aucun groupe"""
    groupes = data.get("groupes", GROUPES_PAR_DEFAUT)
    if not groupes:
        return None
    section("🏷️ GROUPE")
    for i, g in enumerate(groupes, 1):
        ligne_choix(i, g)
    saisie = input(invite(f"Groupe (1-{len(groupes)}, 0 = aucun, vide = inchangé) : ")).strip()
    if saisie == "0":
        return ""
    if saisie.isdigit() and 1 <= int(saisie) <= len(groupes):
        return groupes[int(saisie) - 1]
    return None

TAILLE_PAGE = 15
FILTRES_CATEGORIE = {
    "super": "Super-VIP", "vip": "VIP", "normal": "Normal",
    "silencieux": "Silencieux", "non": "non classé"
}

def analyser_selection(saisie, maximum):
    """'3' ou '1,4,7' ou '2-5' -> liste de numéros valides, sinon None"""
    saisie = saisie.strip()
    if not re.fullmatch(r"[\d,\-\s]+", saisie) or not re.search(r"\d", saisie):
        return None
    indices = []
    for morceau in re.split(r"[,\s]+", saisie):
        if not morceau:
            continue
        if "-" in morceau:
            parties = morceau.split("-")
            if len(parties) != 2 or not all(x.isdigit() for x in parties):
                return None
            a, b = sorted((int(parties[0]), int(parties[1])))
            plage = range(a, b + 1)
        elif morceau.isdigit():
            plage = [int(morceau)]
        else:
            return None
        for i in plage:
            if not 1 <= i <= maximum:
                return None
            if i not in indices:
                indices.append(i)
    return indices or None

def choisir_contacts_repertoire(contacts, enregistres):
    """Répertoire paginé avec filtres. Retourne la liste des contacts choisis, ou None"""
    classes = [(c, categorie_du_contact(c, enregistres), groupe_du_contact(c, enregistres)) for c in contacts]
    filtre_texte = ""
    filtre_cat = None
    filtre_grp = ""
    page = 0
    while True:
        affiches = [
            (c, cat, grp) for c, cat, grp in classes
            if filtre_texte.lower() in c["name"].lower()
            and (filtre_cat is None
                 or (filtre_cat == "non classé" and cat is None)
                 or cat == filtre_cat)
            and (not filtre_grp or (grp and filtre_grp.lower() in grp.lower()))
        ]
        nb_pages = max(1, -(-len(affiches) // TAILLE_PAGE))
        page = max(0, min(page, nb_pages - 1))
        debut = page * TAILLE_PAGE

        nouvel_ecran()
        section(f"📇 RÉPERTOIRE ({len(affiches)})")
        actifs = []
        if filtre_texte:
            actifs.append(f"texte « {filtre_texte} »")
        if filtre_cat:
            actifs.append(f"catégorie {filtre_cat}")
        if filtre_grp:
            actifs.append(f"groupe {filtre_grp}")
        if actifs:
            print(couleur("  Filtre : " + " + ".join(actifs), GRIS))
        if not affiches:
            print(couleur("  Aucun contact ne correspond.", GRIS))
        for i, (c, cat, grp) in enumerate(affiches[debut:debut + TAILLE_PAGE], debut + 1):
            etiquette = badge_mode(cat) if cat else couleur("· non classé", GRIS)
            if grp:
                etiquette += couleur(f" #{grp}", GRIS)
            nom_court = c["name"][:12]
            numero_c = couleur(f"{c.get('number', '?'):<17}", TEL)
            print(f"{couleur(f'{i:>3}.', GRAS + CHIFFRE)} {nom_court:<12} {numero_c} {etiquette}")
        if nb_pages > 1:
            print(couleur(f"\n  Page {page + 1}/{nb_pages}", GRIS))
        print(couleur("\n  Numéros : 3 │ 1,4,7 │ 2-5", GRIS))
        print(couleur("  texte = filtrer │ /vip /super /normal", GRIS))
        print(couleur("  /silencieux /non /@groupe /tous", GRIS))
        print(couleur("  s = suivant │ p = précédent", GRIS))
        print(couleur("  vide = annuler", GRIS))
        saisie = input(invite("")).strip()

        if saisie == "":
            return None
        if saisie.lower() == "s":
            page += 1
        elif saisie.lower() == "p":
            page -= 1
        elif saisie.startswith("/"):
            cle = saisie[1:].lower().strip()
            page = 0
            if cle == "tous":
                filtre_cat, filtre_texte, filtre_grp = None, "", ""
            elif cle.startswith("@"):
                filtre_grp = cle[1:].strip()
            else:
                trouve = [v for k, v in FILTRES_CATEGORIE.items() if cle and k.startswith(cle)]
                if trouve:
                    filtre_cat = trouve[0]
                else:
                    erreur("Filtre inconnu (essaie /vip, /super, /normal, /silencieux, /non, /tous).")
        else:
            indices = analyser_selection(saisie, len(affiches))
            if indices:
                return [affiches[i - 1][0] for i in indices]
            filtre_texte = saisie
            page = 0

def sous_menu_contacts():
    """Sous-menu complet pour gérer les contacts, leurs numéros et leurs modes"""
    while True:
        data = charger_config()
        contacts = data.get("contacts", {})

        nouvel_ecran()
        titre("👥 GESTION DES CONTACTS & RÈGLES")
        if not contacts:
            print(couleur("  Aucun contact enregistré.", GRIS))
        else:
            for nom, infos in contacts.items():
                print(f"  {badge_mode(infos.get('mode', 'VIP')):<22} {couleur(nom, GRAS)} {couleur('(' + infos.get('numero', '') + ')', TEL)}{couleur(' #' + infos['groupe'], GRIS) if infos.get('groupe') else ''}")

        section("ACTIONS")
        ligne_choix(1, "Ajouter / Modifier un contact")
        ligne_choix(2, "Supprimer un contact")
        ligne_choix(3, "Rechercher un contact", "par nom ou par numéro")
        ligne_choix(4, "Retour au menu principal")
        print()

        choix = input(invite("Choix (1-4) : ")).strip()

        if choix == "1":
            repertoire = lister_contacts_repertoire()
            if repertoire:
                choisis = choisir_contacts_repertoire(repertoire, contacts) or []
            else:
                # Repli : saisie manuelle si le répertoire est inaccessible
                nom = input(invite("Nom du contact : ")).strip()
                numero = input(invite("Numéro : ")).strip() if nom else ""
                choisis = [{"name": nom, "number": numero}] if nom else []
            if choisis:
                if len(choisis) == 1:
                    nom = choisis[0]["name"]
                    numero = choisis[0].get("number", "")
                    actuel = categorie_du_contact({"name": nom, "number": numero}, contacts)
                    section("👤 CONTACT CHOISI")
                    print(f"  {couleur(nom, GRAS)} {couleur('(' + numero + ')', TEL)}")
                    print(f"  Catégorie actuelle : {badge_mode(actuel) if actuel else couleur('non classé', GRIS)}")
                else:
                    actuel = None
                    section(f"👥 {len(choisis)} CONTACTS CHOISIS")
                    for c in choisis:
                        cat = categorie_du_contact(c, contacts)
                        etiquette = badge_mode(cat) if cat else couleur("non classé", GRIS)
                        print(f"  {couleur(c['name'][:14], GRAS):<26} {couleur(c.get('number', ''), TEL)}  {etiquette}")
                modes = ["Super-VIP", "VIP", "Normal", "Silencieux"]
                section("🎚️ CHOISIR UN MODE")
                for i, m in enumerate(modes, 1):
                    repere = couleur("  ◄ actuel", GRIS) if m == actuel else ""
                    ligne_choix(i, f"{badge_mode(m)}{repere}")
                print()
                while True:
                    mode = input(invite("Mode (1-4) [Défaut VIP] : ")).strip()
                    if not mode:
                        mode = "VIP"
                        break
                    if mode.isdigit() and 1 <= int(mode) <= len(modes):
                        mode = modes[int(mode) - 1]
                        break
                    if mode in modes:
                        break
                    erreur("Choix invalide.")

                groupe_choisi = demander_groupe(data)
                if "contacts" not in data:
                    data["contacts"] = {}
                for c in choisis:
                    existant = data["contacts"].get(c["name"], {})
                    fiche = {"sonnerie_appel": "", **existant, "numero": c.get("number", ""), "mode": mode}
                    if groupe_choisi is not None:
                        if groupe_choisi:
                            fiche["groupe"] = groupe_choisi
                        else:
                            fiche.pop("groupe", None)
                    data["contacts"][c["name"]] = fiche
                sauvegarder_config(data)
                if len(choisis) == 1:
                    info(f"{choisis[0]['name']} ➔ {badge_mode(mode)}")
                    ok(f"Contact {choisis[0]['name']} enregistré avec succès en mode [{mode}] !")
                else:
                    info(f"{len(choisis)} contacts ➔ {badge_mode(mode)}")
                    ok(f"{len(choisis)} contacts enregistrés avec succès en mode [{mode}] !")
        elif choix == "2":
            nom = input(invite("Nom du contact à supprimer : ")).strip()
            if nom in contacts:
                del data["contacts"][nom]
                sauvegarder_config(data)
                ok(f"Contact {nom} supprimé.")
            else:
                erreur("Contact introuvable.")
        elif choix == "3":
            terme = input(invite("Nom ou numéro à chercher : ")).strip()
            if not terme:
                continue
            trouves = [(nom, infos) for nom, infos in contacts.items()
                       if terme.lower() in nom.lower() or terme in infos.get("numero", "")]
            nouvel_ecran()
            section(f"🔎 RÉSULTATS ({len(trouves)})")
            if not trouves:
                print(couleur("  Aucun contact trouvé.", GRIS))
            for nom, infos in trouves:
                grp = f" #{infos['groupe']}" if infos.get("groupe") else ""
                print(f"  {badge_mode(infos.get('mode', 'VIP')):<22} {couleur(nom, GRAS)} {couleur('(' + infos.get('numero', '') + ')', TEL)}{couleur(grp, GRIS)}")
            input(invite("Entrée pour revenir "))
        elif choix == "4":
            break
        else:
            erreur("Choix invalide.")

def sous_menu_notifications(regles, data):
    """Sous-menu dédié au paramétrage précis des notifications"""
    while True:
        cfg_nuit = {**PLAGE_SILENCIEUSE_DEFAUT, **data.get("plage_silencieuse", {})}
        nouvel_ecran()
        titre("🔔 GESTION DES NOTIFICATIONS")
        ligne_choix(1, f"Inconnus silencieux (Appels)    {etat(regles.get('inconnus_silencieux', True))}")
        ligne_choix(2, f"Notifs inconnues silencieuses   {etat(regles.get('notifications_inconnues_silencieuses', True))}")
        ligne_choix(3, f"Couper toutes les notifications {etat(regles.get('bloquer_toutes_notifications', False))}")
        ligne_choix(4, f"Plage silencieuse ({cfg_nuit['debut']} → {cfg_nuit['fin']}, sauf Super-VIP)   {etat(cfg_nuit['actif'])}")
        ligne_choix(5, "Régler les heures de la plage silencieuse", "ex : 22:00-07:00")
        ligne_choix(6, "Retour au menu principal")
        print(couleur("\n  (choisis 1 à 4 pour activer / désactiver)", GRIS))
        print(couleur("  Test : python script.py notif 0612345678", GRIS))
        print()

        choix = input(invite("Choix (1-6) : ")).strip()

        if choix == "1":
            regles["inconnus_silencieux"] = not regles.get("inconnus_silencieux", True)
            data["regles_globales"] = regles
            sauvegarder_config(data)
            ok(f"Inconnus silencieux (Appels) : {regles['inconnus_silencieux']}")
        elif choix == "2":
            regles["notifications_inconnues_silencieuses"] = not regles.get("notifications_inconnues_silencieuses", True)
            data["regles_globales"] = regles
            sauvegarder_config(data)
            ok(f"Notifications inconnues silencieuses : {regles['notifications_inconnues_silencieuses']}")
        elif choix == "3":
            regles["bloquer_toutes_notifications"] = not regles.get("bloquer_toutes_notifications", False)
            data["regles_globales"] = regles
            sauvegarder_config(data)
            ok(f"Bloquer toutes les notifications : {regles['bloquer_toutes_notifications']}")
        elif choix == "4":
            regler_plage_silencieuse(not cfg_nuit["actif"])
        elif choix == "5":
            saisie = input(invite("Plage (ex : 22:00-07:00) : ")).strip()
            horaires = analyser_plage(saisie)
            if horaires:
                cfg_nuit["debut"], cfg_nuit["fin"] = horaires
                data["plage_silencieuse"] = cfg_nuit
                sauvegarder_config(data)
                ok(f"Plage silencieuse : {cfg_nuit['debut']} → {cfg_nuit['fin']}")
            else:
                erreur("Format invalide (exemple : 22:00-07:00).")
        elif choix == "6":
            break
        else:
            erreur("Choix invalide.")

def choisir_profil(question):
    """Affiche les 4 profils et retourne celui choisi (ou None)"""
    for i, nom_profil in enumerate(PROFILS, 1):
        ligne_choix(i, couleur(nom_profil, COULEURS_PROFILS[nom_profil]))
    print()
    saisie = input(invite(question + " (1-4, vide = annuler) : ")).strip()
    if saisie.isdigit() and 1 <= int(saisie) <= len(PROFILS):
        return PROFILS[int(saisie) - 1]
    return None

def sous_menu_planning():
    """Sous-menu : bascule automatique des profils selon les jours et les horaires"""
    while True:
        data = charger_config()
        planning = {**planning_par_defaut(), **data.get("planning", {})}

        nouvel_ecran()
        titre("⏰ PLANNING AUTOMATIQUE")
        jours_txt = " ".join(JOURS[j] for j in sorted(planning["jours"])) or "aucun"
        print(f"  État                {etat(planning['actif'])}")
        print(f"  Jours               {couleur(jours_txt, GRAS)}")
        print(f"  Plage horaire       {couleur(planning['debut'] + ' → ' + planning['fin'], GRAS)}")
        pd, ph = planning["profil_dans_plage"], planning["profil_hors_plage"]
        print(f"  Pendant la plage    {couleur(pd, COULEURS_PROFILS.get(pd, CYAN))}")
        print(f"  Hors plage          {couleur(ph, COULEURS_PROFILS.get(ph, CYAN))}")

        section("ACTIONS")
        ligne_choix(1, "Activer / désactiver")
        ligne_choix(2, "Choisir les jours", "ex : 1-5 (lundi à vendredi) ou 1,3,6")
        ligne_choix(3, "Choisir la plage horaire", "ex : 09:00-18:00")
        ligne_choix(4, "Profil pendant la plage")
        ligne_choix(5, "Profil hors plage")
        ligne_choix(6, "Aide : lancer le planning automatiquement")
        ligne_choix(7, "Retour au menu principal")
        print()

        choix = input(invite("Choix (1-7) : ")).strip()
        modifie = False

        if choix == "1":
            planning["actif"] = not planning["actif"]
            modifie = True
        elif choix == "2":
            saisie = input(invite("Jours (1=Lun ... 7=Dim) : ")).strip()
            indices = analyser_selection(saisie, 7)
            if indices:
                planning["jours"] = sorted(i - 1 for i in indices)
                modifie = True
            else:
                erreur("Jours invalides (exemples : 1-5 ou 1,3,6).")
        elif choix == "3":
            saisie = input(invite("Plage (ex : 09:00-18:00) : ")).strip()
            m = re.fullmatch(r"(\d{1,2}):(\d{2})\s*[-–>→]+\s*(\d{1,2}):(\d{2})", saisie)
            if m and int(m.group(1)) < 24 and int(m.group(3)) < 24 and int(m.group(2)) < 60 and int(m.group(4)) < 60:
                planning["debut"] = f"{int(m.group(1)):02d}:{m.group(2)}"
                planning["fin"] = f"{int(m.group(3)):02d}:{m.group(4)}"
                modifie = True
            else:
                erreur("Format invalide (exemple : 09:00-18:00).")
        elif choix == "4":
            nouveau = choisir_profil("Profil pendant la plage")
            if nouveau:
                planning["profil_dans_plage"] = nouveau
                modifie = True
        elif choix == "5":
            nouveau = choisir_profil("Profil hors plage")
            if nouveau:
                planning["profil_hors_plage"] = nouveau
                modifie = True
        elif choix == "6":
            chemin = os.path.abspath(__file__)
            section("AIDE : EXÉCUTION AUTOMATIQUE")
            print("  Pour que le planning tourne même menu fermé :")
            print(f"  {couleur('1.', GRAS + CHIFFRE)} pkg install cronie termux-services")
            print(f"  {couleur('2.', GRAS + CHIFFRE)} sv-enable crond")
            print(f"  {couleur('3.', GRAS + CHIFFRE)} crontab -e  puis ajoute cette ligne :")
            print(couleur(f"     */5 * * * * python {chemin} planning", GRAS))
            print(couleur("  Désactive aussi l'optimisation batterie pour Termux.", GRIS))
            input(invite("Entrée pour revenir "))
        elif choix == "7":
            break
        else:
            erreur("Choix invalide.")

        if modifie:
            data["planning"] = planning
            data["planning_etat"] = None  # force une nouvelle application du planning
            sauvegarder_config(data)
            ok("Planning mis à jour.")
            appliquer_planning(verbeux=True)

# --- MENUS : OUTILS & EXTRAS ---
ICONES_DECISION = {"sonne": "🔔", "silence": "🔕", "vibre": "📳"}

def demander_nombre(question, mini, maxi):
    saisie = input(invite(question)).strip()
    if saisie.isdigit() and mini <= int(saisie) <= maxi:
        return int(saisie)
    return None

def sous_menu_minuteur():
    """Minuteur : profil temporaire puis retour automatique au profil précédent"""
    durees = {"1": 30, "2": 60, "3": 120, "4": 240}
    while True:
        data = charger_config()
        profil_minuteur = data.get("minuteur_profil", "Ne Pas Déranger")
        nouvel_ecran()
        titre("⏳ MINUTEUR")
        minut = minuteur_actif(data)
        if minut:
            fin = datetime.fromisoformat(minut["fin"])
            print(f"  En cours : {couleur(minut['profil'], GRAS)} jusqu'à {couleur(f'{fin:%H:%M}', GRAS)}")
            print(f"  Reste {couleur(texte_reste(fin), GRAS + JAUNE)} · retour au profil {minut.get('precedent', 'Normal')}")
        else:
            print(couleur("  Aucun minuteur en cours.", GRIS))
        print(f"  Profil du minuteur : {couleur(profil_minuteur, COULEURS_PROFILS.get(profil_minuteur, CYAN))}")
        section("DÉMARRER")
        ligne_choix(1, "30 minutes")
        ligne_choix(2, "1 heure")
        ligne_choix(3, "2 heures")
        ligne_choix(4, "4 heures")
        ligne_choix(5, "Durée personnalisée (minutes)")
        section("RÉGLAGES")
        ligne_choix(6, "Choisir le profil du minuteur")
        ligne_choix(7, "Arrêter le minuteur")
        ligne_choix(8, "Retour")
        print()
        choix = input(invite("Choix (1-8) : ")).strip()
        if choix in durees:
            demarrer_minuteur(durees[choix], profil_minuteur)
        elif choix == "5":
            minutes = demander_nombre("Durée en minutes (1-1440) : ", 1, 1440)
            if minutes:
                demarrer_minuteur(minutes, profil_minuteur)
            else:
                erreur("Durée invalide.")
        elif choix == "6":
            nouveau = choisir_profil("Profil du minuteur")
            if nouveau:
                data["minuteur_profil"] = nouveau
                sauvegarder_config(data)
                ok(f"Profil du minuteur : {nouveau}")
        elif choix == "7":
            arreter_minuteur()
        elif choix == "8":
            break
        else:
            erreur("Choix invalide.")

def exporter_journal_texte():
    """Écrit le journal des appels dans un fichier texte lisible"""
    entrees = lire_journal()
    cible = os.path.join(os.path.dirname(CONFIG_FILE), f"journal_sonneries_{datetime.now():%Y%m%d_%H%M}.txt")
    try:
        with open(cible, "w", encoding="utf-8") as f:
            f.write(f"Journal des appels - {date_en_francais(datetime.now())}\n\n")
            if not entrees:
                f.write("Aucun appel enregistré.\n")
            for e in reversed(entrees):
                quand = str(e.get("date", "")).replace("T", " ")[:16]
                nom = e.get("nom") or e.get("numero") or "Inconnu"
                num = e.get("numero") or ""
                mode = e.get("mode") or "inconnu"
                decision = e.get("decision") or "?"
                raison = e.get("raison") or ""
                sms = " + SMS auto" if e.get("sms") else ""
                f.write(f"{quand} | {nom} ({num}) | {mode} | {decision} ({raison}){sms}\n")
        ok(f"Journal exporté : {os.path.basename(cible)}")
    except Exception as e:
        erreur(f"Export impossible : {e}")

def sous_menu_journal():
    while True:
        entrees = lire_journal()
        nouvel_ecran()
        titre("📜 JOURNAL DES APPELS")
        st = statistiques_du_jour()
        print(f"  Aujourd'hui : {st['total']} appels · {st['sonne']} 🔔 · {st['silence']} 🔕 · {st['urgence']} 🚨")
        section("20 DERNIERS APPELS")
        if not entrees:
            print(couleur("  Aucun appel enregistré.", GRIS))
        for e in reversed(entrees[-20:]):
            try:
                quand = datetime.fromisoformat(e["date"]).strftime("%d/%m %H:%M")
            except Exception:
                quand = "??/?? ??:??"
            icone = "🚨" if e.get("raison") == "urgence" else ICONES_DECISION.get(e.get("decision"), "•")
            nom = e.get("nom") or e.get("numero") or "Inconnu"
            categorie = badge_mode(e["mode"]) if e.get("mode") else couleur("inconnu", GRIS)
            sms = " ✉" if e.get("sms") else ""
            print(f"  {couleur(quand, GRIS)} {icone} {nom[:16]:<16} {categorie}{sms}")
        section("DERNIERS CHANGEMENTS DE PROFIL")
        hist = lire_historique_profils()[-10:]
        if not hist:
            print(couleur("  Aucun changement enregistré.", GRIS))
        for h in reversed(hist):
            quand_h = str(h.get("date", "")).replace("T", " ")[5:16]
            ancien_h = f"{h.get('ancien')} → " if h.get("ancien") else ""
            print(f"  {couleur(quand_h, GRIS)} {ancien_h}{couleur(h.get('profil', '?'), GRAS)} {couleur('(' + str(h.get('source', '')) + ')', GRIS)}")
        section("ACTIONS")
        ligne_choix(1, "Vider le journal")
        ligne_choix(2, "Exporter le journal en texte", "fichier lisible dans le dossier de la config")
        ligne_choix(3, "Retour")
        print()
        choix = input(invite("Choix (1-3) : ")).strip()
        if choix == "1":
            ecrire_journal([])
            ok("Journal vidé.")
        elif choix == "2":
            exporter_journal_texte()
        elif choix == "3":
            break
        else:
            erreur("Choix invalide.")

def sous_menu_anti_urgence():
    while True:
        data = charger_config()
        cfg = {**ANTI_URGENCE_DEFAUT, **data.get("anti_urgence", {})}
        nouvel_ecran()
        titre("🚨 ANTI-URGENCE")
        print(f"  État   {etat(cfg['actif'])}")
        print(f"  Règle  {couleur(str(cfg['appels']), GRAS)} appels en {couleur(str(cfg['minutes']), GRAS)} minutes ➔ la sonnerie est forcée")
        print(couleur("  (les contacts « Silencieux » sont exclus)", GRIS))
        section("ACTIONS")
        ligne_choix(1, "Activer / désactiver")
        ligne_choix(2, "Nombre d'appels (2 à 5)")
        ligne_choix(3, "Durée en minutes (1 à 60)")
        ligne_choix(4, "Retour")
        print()
        choix = input(invite("Choix (1-4) : ")).strip()
        if choix == "1":
            cfg["actif"] = not cfg["actif"]
        elif choix == "2":
            n = demander_nombre("Nombre d'appels (2-5) : ", 2, 5)
            if n:
                cfg["appels"] = n
            else:
                erreur("Valeur invalide.")
                continue
        elif choix == "3":
            n = demander_nombre("Minutes (1-60) : ", 1, 60)
            if n:
                cfg["minutes"] = n
            else:
                erreur("Valeur invalide.")
                continue
        elif choix == "4":
            break
        else:
            erreur("Choix invalide.")
            continue
        data["anti_urgence"] = cfg
        sauvegarder_config(data)
        ok("Anti-urgence mise à jour.")

def sous_menu_sms():
    categories_possibles = ["VIP", "Normal", "Silencieux"]
    while True:
        data = charger_config()
        cfg = {**SMS_AUTO_DEFAUT, **data.get("sms_auto", {})}
        nouvel_ecran()
        titre("💬 SMS DE RÉPONSE AUTOMATIQUE")
        print(f"  État         {etat(cfg['actif'])}")
        print(f"  Message      {couleur(cfg['message'], GRAS)}")
        print(f"  Catégories   {', '.join(cfg['categories']) or 'aucune'}")
        print(f"  Inconnus     {etat(cfg['inconnus'])}")
        print(f"  Anti-spam    1 SMS max par numéro toutes les {cfg['delai_minutes']} min")
        print(couleur("  Envoyé quand un appel ne sonne pas (SMS éventuellement payant).", GRIS))
        section("ACTIONS")
        ligne_choix(1, "Activer / désactiver")
        ligne_choix(2, "Modifier le message")
        ligne_choix(3, "Choisir les catégories (VIP, Normal, Silencieux)")
        ligne_choix(4, "Inclure / exclure les numéros inconnus")
        ligne_choix(5, "Délai anti-spam (minutes)")
        ligne_choix(6, "Retour")
        print()
        choix = input(invite("Choix (1-6) : ")).strip()
        if choix == "1":
            cfg["actif"] = not cfg["actif"]
        elif choix == "2":
            texte = input(invite("Nouveau message : ")).strip()
            if not texte:
                continue
            cfg["message"] = texte
        elif choix == "3":
            for i, c in enumerate(categories_possibles, 1):
                ligne_choix(i, badge_mode(c))
            indices = analyser_selection(input(invite("Numéros (ex : 1,2) : ")), len(categories_possibles))
            if not indices:
                erreur("Sélection invalide.")
                continue
            cfg["categories"] = [categories_possibles[i - 1] for i in indices]
        elif choix == "4":
            cfg["inconnus"] = not cfg["inconnus"]
        elif choix == "5":
            n = demander_nombre("Minutes (1-1440) : ", 1, 1440)
            if not n:
                erreur("Valeur invalide.")
                continue
            cfg["delai_minutes"] = n
        elif choix == "6":
            break
        else:
            erreur("Choix invalide.")
            continue
        data["sms_auto"] = cfg
        sauvegarder_config(data)
        ok("SMS automatique mis à jour.")

def sous_menu_wifi():
    while True:
        data = charger_config()
        regles = data.get("wifi_regles", {})
        nouvel_ecran()
        titre("📶 PROFILS SELON LE WI-FI")
        ssid = ssid_actuel()
        print(f"  Wi-Fi actuel : {couleur(ssid, GRAS) if ssid else couleur('non détecté', GRIS)}")
        if not ssid:
            print(couleur("  (la détection demande Termux:API + autorisation de localisation)", GRIS))
        section("RÈGLES")
        if not regles:
            print(couleur("  Aucune règle.", GRIS))
        noms = list(regles)
        for i, nom in enumerate(noms, 1):
            prof = regles[nom]
            print(f"  {couleur(f'{i}.', GRAS + CHIFFRE)} {nom} ➔ {couleur(prof, COULEURS_PROFILS.get(prof, CYAN))}")
        section("ACTIONS")
        ligne_choix(1, "Ajouter une règle")
        ligne_choix(2, "Supprimer une règle")
        ligne_choix(3, "Retour")
        print()
        choix = input(invite("Choix (1-3) : ")).strip()
        if choix == "1":
            nom = input(invite("Nom du Wi-Fi (vide = Wi-Fi actuel) : ")).strip() or (ssid or "")
            if not nom:
                erreur("Aucun Wi-Fi détecté : saisis son nom.")
                continue
            prof = choisir_profil(f"Profil quand tu es sur « {nom} »")
            if prof:
                regles[nom] = prof
                data["wifi_regles"] = regles
                data["wifi_etat"] = {}
                sauvegarder_config(data)
                ok(f"Règle ajoutée : {nom} ➔ {prof}")
        elif choix == "2":
            n = demander_nombre("Numéro de la règle à supprimer : ", 1, len(noms)) if noms else None
            if n:
                del regles[noms[n - 1]]
                data["wifi_regles"] = regles
                sauvegarder_config(data)
                ok("Règle supprimée.")
            else:
                erreur("Numéro invalide.")
        elif choix == "3":
            break
        else:
            erreur("Choix invalide.")

def sous_menu_perso():
    """Vibration et son d'alerte par catégorie"""
    while True:
        data = charger_config()
        perso = data.get("personnalisation", {})
        nouvel_ecran()
        titre("🔊 SONNERIES & VIBRATIONS PAR CATÉGORIE")
        for i, m in enumerate(MODES, 1):
            cfg = perso.get(m, {})
            son = os.path.basename(cfg.get("son", "")) or "aucun"
            print(f"  {couleur(f'{i}.', GRAS + CHIFFRE)} {badge_mode(m):<22} vibration : {cfg.get('vibration', 'aucune')} │ son : {son}")
        print(couleur("\n  Android ne laisse pas Termux changer la sonnerie système :", GRIS))
        print(couleur("  la vibration et le son d'alerte s'ajoutent à la sonnerie.", GRIS))
        print(couleur("\n  Choisis une catégorie (1-4), 5 = retour", GRIS))
        choix = input(invite("")).strip()
        if choix == "5":
            break
        if not (choix.isdigit() and 1 <= int(choix) <= 4):
            erreur("Choix invalide.")
            continue
        m = MODES[int(choix) - 1]
        cfg = perso.get(m, {})
        section(f"VIBRATION · {m}")
        noms_vib = list(VIBRATIONS)
        for i, v in enumerate(noms_vib, 1):
            ligne_choix(i, v)
        n = demander_nombre(f"Vibration (1-{len(noms_vib)}, vide = inchangée) : ", 1, len(noms_vib))
        if n:
            cfg["vibration"] = noms_vib[n - 1]
        chemin = input(invite("Fichier son (ex : /sdcard/Ringtones/x.mp3, vide = inchangé, - = retirer) : ")).strip()
        if chemin == "-":
            cfg.pop("son", None)
        elif chemin:
            if os.path.exists(chemin):
                cfg["son"] = chemin
            else:
                erreur("Fichier introuvable : son non modifié.")
        perso[m] = cfg
        data["personnalisation"] = perso
        sauvegarder_config(data)
        ok(f"Réglages enregistrés pour {m}.")

def sous_menu_groupes():
    while True:
        data = charger_config()
        groupes = data.get("groupes", list(GROUPES_PAR_DEFAUT))
        contacts = data.get("contacts", {})
        nouvel_ecran()
        titre("🏷️ GROUPES DE CONTACTS")
        if not groupes:
            print(couleur("  Aucun groupe.", GRIS))
        for i, g in enumerate(groupes, 1):
            n = sum(1 for c in contacts.values() if c.get("groupe") == g)
            print(f"  {couleur(f'{i}.', GRAS + CHIFFRE)} {couleur(g, GRAS)} {couleur(f'({n} contacts)', GRIS)}")
        section("ACTIONS")
        ligne_choix(1, "Créer un groupe")
        ligne_choix(2, "Renommer un groupe")
        ligne_choix(3, "Supprimer un groupe")
        ligne_choix(4, "Changer le mode de tout un groupe")
        ligne_choix(5, "Retour")
        print(couleur("\n  (on attribue un groupe en ajoutant / modifiant un contact)", GRIS))
        print()
        choix = input(invite("Choix (1-5) : ")).strip()
        if choix == "1":
            nom = input(invite("Nom du nouveau groupe : ")).strip()
            if nom and nom not in groupes:
                groupes.append(nom)
                data["groupes"] = groupes
                sauvegarder_config(data)
                ok(f"Groupe « {nom} » créé.")
            else:
                erreur("Nom vide ou déjà utilisé.")
        elif choix in ("2", "3", "4"):
            n = demander_nombre("Numéro du groupe : ", 1, len(groupes)) if groupes else None
            if not n:
                erreur("Numéro invalide.")
                continue
            ancien = groupes[n - 1]
            if choix == "2":
                nouveau = input(invite(f"Nouveau nom pour « {ancien} » : ")).strip()
                if not nouveau or nouveau in groupes:
                    erreur("Nom vide ou déjà utilisé.")
                    continue
                groupes[n - 1] = nouveau
                for c in contacts.values():
                    if c.get("groupe") == ancien:
                        c["groupe"] = nouveau
                ok(f"Groupe renommé : {ancien} ➔ {nouveau}")
            elif choix == "3":
                del groupes[n - 1]
                for c in contacts.values():
                    if c.get("groupe") == ancien:
                        c.pop("groupe", None)
                ok(f"Groupe « {ancien} » supprimé (les contacts restent enregistrés).")
            else:
                for i, m in enumerate(MODES, 1):
                    ligne_choix(i, badge_mode(m))
                k = demander_nombre("Nouveau mode (1-4) : ", 1, 4)
                if not k:
                    erreur("Choix invalide.")
                    continue
                total = 0
                for c in contacts.values():
                    if c.get("groupe") == ancien:
                        c["mode"] = MODES[k - 1]
                        total += 1
                ok(f"{total} contacts du groupe « {ancien} » ➔ {MODES[k - 1]}")
            data["groupes"] = groupes
            data["contacts"] = contacts
            sauvegarder_config(data)
        elif choix == "5":
            break
        else:
            erreur("Choix invalide.")

def sous_menu_theme():
    while True:
        data = charger_config()
        courant = data.get("theme", "B")
        anime = data.get("animation", True)
        nouvel_ecran()
        titre("🎨 THÈMES & ANIMATION")
        cles = list(THEMES)
        for i, cle in enumerate(cles, 1):
            nom, t, c, tel = THEMES[cle]
            echantillon = (f"\033[38;5;{t}m■\033[0m \033[38;5;{c}m■\033[0m \033[38;5;{tel}m■\033[0m")
            repere = couleur("  ◄ actuel", GRIS) if cle == courant else ""
            ligne_choix(i, f"{echantillon}  {nom}{repere}")
        section("ANIMATION")
        ligne_choix(5, f"Bannière animée   {etat(anime)}")
        ligne_choix(6, "Retour")
        print()
        choix = input(invite("Choix (1-6) : ")).strip()
        if choix.isdigit() and 1 <= int(choix) <= len(cles):
            data["theme"] = cles[int(choix) - 1]
            sauvegarder_config(data)
            appliquer_theme(data["theme"])
            ok(f"Thème appliqué : {THEMES[data['theme']][0]}")
        elif choix == "5":
            data["animation"] = not anime
            sauvegarder_config(data)
        elif choix == "6":
            break
        else:
            erreur("Choix invalide.")

def creer_raccourcis():
    """Crée les raccourcis pour Termux:Widget (~/.shortcuts)"""
    dossier = os.path.expanduser("~/.shortcuts")
    os.makedirs(dossier, exist_ok=True)
    base = f"{shlex.quote(sys.executable)} {shlex.quote(chemin_script())}"
    raccourcis = {}
    for prof in PROFILS:
        raccourcis[f"Profil {prof}"] = f'{base} profil {shlex.quote(prof)}\ntermux-toast "Profil : {prof}"'
    raccourcis["Minuteur 1h"] = f'{base} minuteur 60\ntermux-toast "Minuteur 1h lancé"'
    raccourcis["Minuteur 2h"] = f'{base} minuteur 120\ntermux-toast "Minuteur 2h lancé"'
    raccourcis["Fin du minuteur"] = f'{base} minuteur-stop\ntermux-toast "Minuteur arrêté"'
    raccourcis["Plage silencieuse ON"] = f'{base} nuit on\ntermux-toast "Plage silencieuse activée"'
    raccourcis["Plage silencieuse OFF"] = f'{base} nuit off\ntermux-toast "Plage silencieuse coupée"'
    for nom, commande in raccourcis.items():
        chemin = os.path.join(dossier, nom.replace(" ", "_") + ".sh")
        with open(chemin, "w", encoding="utf-8") as f:
            f.write("#!/data/data/com.termux/files/usr/bin/bash\n" + commande + "\n")
        os.chmod(chemin, 0o755)
    return dossier, list(raccourcis)

def sous_menu_raccourcis():
    while True:
        data = charger_config()
        nouvel_ecran()
        titre("📲 RACCOURCIS & NOTIFICATION")
        print(f"  Notification permanente   {etat(data.get('notification_permanente', False))}")
        print(f"  Serveur web               {etat(data.get('serveur_web', True))}")
        section("ACTIONS")
        ligne_choix(1, "Créer les raccourcis pour l'écran d'accueil", "Widget Termux:Widget, 1 appui = 1 profil ou Nuit")
        ligne_choix(2, "Activer / désactiver la notification permanente", "Boutons de changement de profil dans le volet")
        ligne_choix(3, "Installer le démarrage automatique", "Termux:Boot : veilleur et serveur web au démarrage")
        ligne_choix(4, "Aide : brancher les vrais appels", "Tasker ou MacroDroid appelle le script à chaque appel")
        ligne_choix(5, "Aide : tableau de bord web", "Page dans le navigateur du téléphone")
        ligne_choix(6, "Retour")
        print()
        choix = input(invite("Choix (1-6) : ")).strip()
        if choix == "1":
            dossier, noms = creer_raccourcis()
            ok(f"{len(noms)} raccourcis créés dans {dossier}")
            print(couleur("  Ensuite : installe Termux:Widget, puis ajoute le widget Termux", GRIS))
            print(couleur("  sur ton écran d'accueil (appui long ➔ Widgets).", GRIS))
            input(invite("Entrée pour continuer "))
        elif choix == "2":
            data["notification_permanente"] = not data.get("notification_permanente", False)
            sauvegarder_config(data)
            if data["notification_permanente"]:
                maj_notification(data)
                ok("Notification activée (si elle n'apparaît pas : pkg install termux-api).")
            else:
                retirer_notification()
                ok("Notification retirée.")
        elif choix == "3":
            chemin_boot = creer_script_demarrage()
            ok(f"Démarrage automatique installé : {chemin_boot}")
            print(couleur("  Ensuite : installe Termux:Boot (F-Droid) et ouvre l'appli une fois.", GRIS))
            print(couleur("  Puis coupe l'optimisation batterie pour Termux.", GRIS))
            input(invite("Entrée pour continuer "))
        elif choix == "4":
            section("BRANCHER LES VRAIS APPELS")
            print("  Le script ne voit pas les appels tout seul. Une appli d'automatisation l'appelle :")
            print(couleur("  1. Installe Tasker + Termux:Tasker (ou MacroDroid avec un plugin Termux).", GRAS))
            print(couleur("  2. Déclencheur : Appel entrant.", GRAS))
            print(couleur("  3. Action : lancer cette commande Termux :", GRAS))
            print(couleur(f"     {shlex.quote(sys.executable)} {shlex.quote(chemin_script())} appel [numero]", GRAS + CYAN))
            print(couleur("     Remplace [numero] par la variable du numéro de l'appelant.", GRIS))
            print(couleur("  Pour les notifications (SMS, messages) :", GRAS))
            print(couleur(f"     {shlex.quote(sys.executable)} {shlex.quote(chemin_script())} notif [expediteur]", GRAS + CYAN))
            print(couleur("  Autorise Termux à être lancé en arrière-plan (batterie).", GRIS))
            input(invite("Entrée pour continuer "))
        elif choix == "5":
            section("TABLEAU DE BORD WEB")
            print("  Le menu ouvert le sert (si le serveur web est activé). Pour le garder actif menu fermé :")
            print(couleur(f"     termux-wake-lock && python {chemin_script()} serveur &", GRAS))
            print("  Puis ouvre dans le navigateur :")
            print(couleur("     http://127.0.0.1:8080 (ou 8081 si le port est pris)", GRAS + CYAN))
            input(invite("Entrée pour continuer "))
        elif choix == "6":
            break
        else:
            erreur("Choix invalide.")

def sous_menu_export():
    dossier = os.path.dirname(CONFIG_FILE)
    while True:
        nouvel_ecran()
        titre("💾 EXPORT / IMPORT")
        print(couleur(f"  Dossier : {dossier}", GRIS))
        section("ACTIONS")
        ligne_choix(1, "Exporter la configuration")
        ligne_choix(2, "Importer une configuration")
        ligne_choix(3, "Retour")
        print()
        choix = input(invite("Choix (1-3) : ")).strip()
        if choix == "1":
            cible = os.path.join(dossier, f"sonneries_export_{datetime.now():%Y%m%d_%H%M}.json")
            try:
                shutil.copy2(CONFIG_FILE, cible)
                ok(f"Exporté : {os.path.basename(cible)}")
            except Exception as e:
                erreur(f"Export impossible : {e}")
        elif choix == "2":
            fichiers = sorted(glob.glob(os.path.join(dossier, "sonneries_export_*.json")), reverse=True)
            if not fichiers:
                erreur("Aucun fichier sonneries_export_*.json trouvé.")
                continue
            for i, f in enumerate(fichiers[:10], 1):
                ligne_choix(i, os.path.basename(f))
            n = demander_nombre("Fichier à importer : ", 1, min(10, len(fichiers)))
            if not n:
                continue
            try:
                with open(fichiers[n - 1], "r", encoding="utf-8") as f:
                    nouvelle = json.load(f)
                if not isinstance(nouvelle, dict) or "profil_actuel" not in nouvelle:
                    raise ValueError("fichier non reconnu")
            except Exception as e:
                erreur(f"Import impossible : {e}")
                continue
            if input(invite("Remplacer la configuration actuelle ? (oui/non) : ")).strip().lower() == "oui":
                if sauvegarder_config(nouvelle):
                    maj_notification(nouvelle)
                    ok("Configuration importée (l'ancienne est conservée en .bak).")
        elif choix == "3":
            break
        else:
            erreur("Choix invalide.")

def sous_menu_outils():
    entrees = [
        ("⏳ Minuteur", "Ne pas déranger pendant 2 h, puis retour auto", sous_menu_minuteur),
        ("📜 Journal des appels", "Qui a appelé, sonné ou bloqué", sous_menu_journal),
        ("🚨 Anti-urgence", "Appels répétés = ça sonne", sous_menu_anti_urgence),
        ("💬 SMS de réponse automatique", "Message aux appels non sonnés", sous_menu_sms),
        ("📶 Profils selon le Wi-Fi", "Profil auto à la maison, au travail…", sous_menu_wifi),
        ("🔊 Sonneries & vibrations", "Par catégorie de contact", sous_menu_perso),
        ("🏷️ Groupes de contacts", "Famille, Boulot, Amis…", sous_menu_groupes),
        ("🎨 Thèmes & animation", "Couleurs de l'appli", sous_menu_theme),
        ("📲 Raccourcis & notification", "Widget écran d'accueil, volet Android", sous_menu_raccourcis),
        ("🌐 Serveur web", "Tableau de bord : activer, couper, port", sous_menu_serveur),
        ("💾 Export / import", "Sauvegarde et changement de téléphone", sous_menu_export),
    ]
    while True:
        nouvel_ecran()
        titre("🧰 OUTILS & EXTRAS")
        for i, (nom, detail, _) in enumerate(entrees, 1):
            ligne_choix(i, nom, detail)
        ligne_choix(len(entrees) + 1, "Retour au menu principal")
        print()
        choix = input(invite(f"Choix (1-{len(entrees) + 1}) : ")).strip()
        if choix.isdigit() and 1 <= int(choix) <= len(entrees):
            entrees[int(choix) - 1][2]()
        elif choix == str(len(entrees) + 1):
            break
        else:
            erreur("Choix invalide.")

# --- SERVEUR WEB LOCAL ---
PORT_DEFAUT = 8080
PORT_SECOURS = 8081

def page_tableau_de_bord():
    """Page HTML du tableau de bord (servie sur http://127.0.0.1:8080)"""
    data = charger_config()
    profil = data.get("profil_actuel", "Normal")
    icones = {"Normal": "🔔", "Au Boulot": "💼", "Ne Pas Déranger": "🌙", "Vibreur": "📳"}
    boutons = ""
    for i, nom in enumerate(PROFILS):
        actif = " actif" if nom == profil else ""
        lien = "/set-profil?profil=" + urllib.parse.quote(nom) + "&retour=1"
        boutons += f'<a class="btn p{i}{actif}" href="{lien}">{icones[nom]} {html.escape(nom)}</a>'
    minut = minuteur_actif(data)
    if minut:
        fin = datetime.fromisoformat(minut["fin"])
        bloc_minuteur = (f'<p>⏳ {html.escape(minut["profil"])} jusqu\'à {fin:%H:%M} (reste {texte_reste(fin)})</p>'
                         '<a class="btn petit" href="/minuteur-stop">Arrêter le minuteur</a>')
    else:
        bloc_minuteur = ('<a class="btn petit" href="/minuteur?minutes=30">30 min</a>'
                         '<a class="btn petit" href="/minuteur?minutes=60">1 h</a>'
                         '<a class="btn petit" href="/minuteur?minutes=120">2 h</a>')
    st = statistiques_du_jour()
    lignes = ""
    for e in reversed(lire_journal()[-8:]):
        icone = "🚨" if e.get("raison") == "urgence" else ICONES_DECISION.get(e.get("decision"), "•")
        quand = str(e.get("date", ""))[5:16].replace("T", " ")
        nom = html.escape(e.get("nom") or e.get("numero") or "Inconnu")
        lignes += f"<li><span>{quand}</span> {icone} {nom}</li>"
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>Gestionnaire de sonneries</title>
<style>
:root {{ color-scheme: dark; }}
body {{ margin:0; padding:18px; background:#0b0b10; color:#eee; font-family:system-ui,sans-serif; }}
h1 {{ font-size:20px; margin:0 0 4px; }} h2 {{ font-size:14px; color:#9aa; margin:22px 0 8px; font-weight:600; }}
.actuel {{ font-size:15px; color:#9aa; margin-bottom:14px; }} .actuel b {{ color:#ffaf00; }}
.btn {{ display:block; padding:18px; margin:10px 0; border-radius:14px; text-decoration:none; color:#fff;
       font-size:18px; background:#1d1d29; border:2px solid #333; text-align:center; }}
.btn.actif {{ border-color:#5f87ff; background:#1f2a52; }}
.p0.actif {{ border-color:#5fff5f; }} .p1.actif {{ border-color:#ffff5f; }} .p2.actif {{ border-color:#ff5f5f; }} .p3.actif {{ border-color:#5fd7ff; }}
.petit {{ display:inline-block; padding:12px 18px; font-size:15px; margin:4px 6px 4px 0; }}
ul {{ list-style:none; padding:0; margin:0; }} li {{ padding:7px 0; border-bottom:1px solid #222; }} li span {{ color:#789; font-size:13px; margin-right:6px; }}
</style></head><body>
<h1>📞 Gestionnaire de sonneries</h1>
<div class="actuel">Profil actuel : <b>{html.escape(profil)}</b></div>
{boutons}
<h2>⏳ Minuteur</h2>{bloc_minuteur}
<h2>📊 Aujourd'hui</h2>
<p>{st['total']} appels · {st['sonne']} 🔔 · {st['silence']} 🔕 · {st['urgence']} 🚨</p>
<h2>📜 Derniers appels</h2><ul>{lignes or '<li>Aucun appel enregistré</li>'}</ul>
</body></html>"""

class ServerHandler(BaseHTTPRequestHandler):
    def _repondre(self, code, contenu, type_mime="text/plain; charset=utf-8"):
        corps = contenu.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", type_mime)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def _retour(self):
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(url.query)
        if url.path == "/":
            self._repondre(200, page_tableau_de_bord(), "text/html; charset=utf-8")
        elif url.path == "/status":
            data = charger_config()
            self._repondre(200, json.dumps({"profil": data.get("profil_actuel", "Normal"),
                                            "minuteur": minuteur_actif(data),
                                            "aujourdhui": statistiques_du_jour()}, ensure_ascii=False),
                           "application/json; charset=utf-8")
        elif url.path.startswith("/set-profil"):
            nouveau_profil = params.get("profil", ["Normal"])[0]
            if nouveau_profil not in PROFILS:
                self._repondre(400, "Profil inconnu")
                return
            definir_profil(nouveau_profil, verbeux=False, source="web")
            print(f"\n[🌐 API] Profil basculé à distance vers : {nouveau_profil}")
            if params.get("retour"):
                self._retour()
            else:
                self._repondre(200, "OK")
        elif url.path == "/minuteur":
            try:
                minutes = max(1, min(1440, int(params.get("minutes", ["60"])[0])))
            except ValueError:
                self._repondre(400, "Durée invalide")
                return
            profil = charger_config().get("minuteur_profil", "Ne Pas Déranger")
            demarrer_minuteur(minutes, profil)
            self._retour()
        elif url.path == "/minuteur-stop":
            arreter_minuteur()
            self._retour()
        else:
            self._repondre(404, "Introuvable")

    def log_message(self, format, *args):
        return

def demarrer_serveur(verbeux=False):
    """Démarre le serveur sur 8080, sinon 8081. Retourne (httpd, port) ou (None, None)."""
    derniere_erreur = None
    for port in (PORT_DEFAUT, PORT_SECOURS):
        try:
            httpd = HTTPServer(("127.0.0.1", port), ServerHandler)
            if verbeux:
                print(f"Tableau de bord : http://127.0.0.1:{port}")
            return httpd, port
        except OSError as e:
            derniere_erreur = e
    if verbeux:
        print(f"Impossible de démarrer le serveur (ports {PORT_DEFAUT} et {PORT_SECOURS}) : {derniere_erreur}")
    return None, None

_SERVEUR_HTTPD = None

def lancer_serveur_web():
    """Lance le serveur HTTP en arrière-plan (thread)"""
    global _SERVEUR_HTTPD
    httpd, port = demarrer_serveur(verbeux=False)
    if httpd:
        _SERVEUR_HTTPD = httpd
        if port != PORT_DEFAUT:
            info(f"Port {PORT_DEFAUT} occupé : tableau de bord sur http://127.0.0.1:{port}")
        try:
            httpd.serve_forever()
        finally:
            if _SERVEUR_HTTPD is httpd:
                _SERVEUR_HTTPD = None

def arreter_serveur_web():
    """Coupe le serveur web lancé par le menu (s'il tourne)"""
    global _SERVEUR_HTTPD
    if _SERVEUR_HTTPD is None:
        return False
    try:
        _SERVEUR_HTTPD.shutdown()
        _SERVEUR_HTTPD.server_close()
    except Exception:
        pass
    _SERVEUR_HTTPD = None
    return True

def sous_menu_serveur():
    while True:
        data = charger_config()
        actif = data.get("serveur_web", True)
        en_marche = _SERVEUR_HTTPD is not None
        nouvel_ecran()
        titre("🌐 SERVEUR WEB (TABLEAU DE BORD)")
        print(f"  Au démarrage du menu   {etat(actif)}")
        print(f"  En marche maintenant   {etat(en_marche)}")
        print(f"  Adresse                {couleur('http://127.0.0.1:8080 (ou 8081 si le port est pris)', GRAS)}")
        print(couleur("  Hors menu : python script.py serveur", GRIS))
        section("ACTIONS")
        ligne_choix(1, "Activer / désactiver le serveur web")
        ligne_choix(2, "Retour")
        print()
        choix = input(invite("Choix (1-2) : ")).strip()
        if choix == "1":
            actif = not actif
            data["serveur_web"] = actif
            sauvegarder_config(data)
            if actif:
                if en_marche:
                    ok("Serveur web : activé.")
                else:
                    threading.Thread(target=lancer_serveur_web, daemon=True).start()
                    ok("Serveur web : activé et démarré.")
            else:
                if arreter_serveur_web():
                    ok("Serveur web : coupé.")
                else:
                    ok("Serveur web : désactivé au prochain démarrage.")
        elif choix == "2":
            break
        else:
            erreur("Choix invalide.")

def afficher_resume_demarrage(data=None):
    """Résumé affiché au démarrage : profil, prochain changement du planning, minuteur"""
    data = data if data is not None else charger_config()
    maintenant = datetime.now()
    profil = data.get("profil_actuel", "Normal")
    titre("📋 RÉSUMÉ DE DÉMARRAGE")
    print(f"  Profil actuel        {couleur(profil, GRAS + COULEURS_PROFILS.get(profil, CYAN))}")
    minut = minuteur_actif(data)
    if minut:
        fin = datetime.fromisoformat(minut["fin"])
        print(f"  Minuteur en cours    {couleur(minut.get('profil', 'Ne Pas Déranger'), GRAS)} jusqu'à {fin:%H:%M} (reste {texte_reste(fin)}, retour à {minut.get('precedent', 'Normal')})")
    else:
        print(f"  Minuteur en cours    {couleur('aucun', GRIS)}")
    planning = {**planning_par_defaut(), **data.get("planning", {})}
    prochain = prochain_changement(planning, maintenant)
    if prochain:
        quand, cible = prochain
        jour = "" if quand.date() == maintenant.date() else f"{JOURS[quand.weekday()]} "
        print(f"  Prochain changement  {couleur(f'{jour}{quand:%H:%M}', GRAS)} → {couleur(cible, COULEURS_PROFILS.get(cible, CYAN))}")
    else:
        print(f"  Prochain changement  {couleur('aucun (planning désactivé)', GRIS)}")
    cfg_nuit = {**PLAGE_SILENCIEUSE_DEFAUT, **data.get("plage_silencieuse", {})}
    print(f"  Plage silencieuse    {etat(cfg_nuit['actif'])} ({cfg_nuit['debut']} → {cfg_nuit['fin']}, sauf Super-VIP)")
    manquants = [nom for nom, okk, _ in diagnostic() if not okk]
    if manquants:
        print(f"  Diagnostic           {couleur('⚠ à vérifier : ' + ', '.join(manquants), JAUNE)}")
        print(couleur("     Détail : python script.py diagnostic", GRIS))
    else:
        print(f"  Diagnostic           {couleur('✔ tout est prêt', VERT)}")
    print()

def menu():
    """Menu interactif principal"""
    config_depart = charger_config()
    appliquer_theme(config_depart.get("theme", "B"))
    verifier_stockage()
    if config_depart.get("serveur_web", True):
        threading.Thread(target=lancer_serveur_web, daemon=True).start()
    afficher_banniere(anime=config_depart.get("animation", True))
    maj_notification(config_depart)
    afficher_resume_demarrage(config_depart)
    input(invite("Appuie sur Entrée pour ouvrir le menu "))

    while True:
        tick(verbeux=True)
        data = charger_config()
        profil = data.get('profil_actuel', 'Normal')
        regles = data.get('regles_globales', {})

        nouvel_ecran()
        couleur_profil = COULEURS_PROFILS.get(profil, CYAN)
        titre("🏢 GESTIONNAIRE GLOBAL · APPELS & NOTIFS", couleur_profil)
        afficher_tableau_de_bord(data)

        section("🎛️ CHOISIR UN PROFIL")
        profils_affiches = [
            (1, "Normal", "Sonneries VIP et Normales actives."),
            (2, "Au Boulot", "Seuls les Super-VIP et VIP sonnent."),
            (3, "Ne Pas Déranger", "Silencieux total - Sauf Super-VIP."),
            (4, "Vibreur", "Mode vibreur pour tous - Sauf Super-VIP."),
        ]
        for num, nom_profil, description in profils_affiches:
            repere = couleur("  ◄ ACTIF", VERT) if nom_profil == profil else ""
            ligne_choix(num, couleur(nom_profil, COULEURS_PROFILS[nom_profil]) + repere, description)

        section("⚙️ CONTACTS & OPTIONS")
        ligne_choix(5, "Gérer les contacts", "Super-VIP, VIP, Normal, Silencieux")
        ligne_choix(6, "Options de notifications")
        ligne_choix(7, "Planning automatique", "Profils selon les jours et les horaires")
        ligne_choix(8, "Outils & extras", "Minuteur, journal, Wi-Fi, SMS, groupes, thèmes…")
        ligne_choix(9, "Quitter")
        print()

        choix = input(invite("Choisis une option (1-9) : ")).strip()

        if choix in ("1", "2", "3", "4"):
            definir_profil(PROFILS[int(choix) - 1])
        elif choix == "5":
            sous_menu_contacts()
        elif choix == "6":
            sous_menu_notifications(regles, data)
        elif choix == "7":
            sous_menu_planning()
        elif choix == "8":
            sous_menu_outils()
        elif choix == "9":
            info("À bientôt !")
            break
        else:
            erreur("Option invalide.")

def serveur_au_premier_plan():
    """Serveur web seul (sans menu) : http://127.0.0.1:8080"""
    httpd, port = demarrer_serveur(verbeux=True)
    if not httpd:
        return
    print(f"Tableau de bord sur http://127.0.0.1:{port} (Ctrl+C pour arrêter)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    args = sys.argv[1:]
    commande = args[0] if args else ""
    if commande == "appel" and len(args) > 1:
        gerer_appel_entrant(args[1])
    elif commande == "notif" and len(args) > 1:
        inconnu = len(args) > 2 and args[2].lower() in ("inconnu", "inconnue", "1", "true")
        print("SONNE" if evaluer_notification(args[1], inconnu) else "SILENCE")
    elif commande == "test" and len(args) > 1:
        mode_test(args[1])
    elif commande in ("planning", "tick"):
        tick(verbeux=True)
    elif commande == "profil" and len(args) > 1:
        definir_profil(" ".join(args[1:]), source="commande")
    elif commande == "nuit":
        if len(args) > 1 and args[1].lower() in ("on", "off"):
            regler_plage_silencieuse(args[1].lower() == "on")
        else:
            cfg_nuit = {**PLAGE_SILENCIEUSE_DEFAUT, **charger_config().get("plage_silencieuse", {})}
            regler_plage_silencieuse(not cfg_nuit["actif"])
    elif commande == "diagnostic":
        afficher_diagnostic()
    elif commande == "boot":
        boot()
    elif commande == "minuteur" and len(args) > 1 and args[1].isdigit():
        profil_min = " ".join(args[2:]) or charger_config().get("minuteur_profil", "Ne Pas Déranger")
        demarrer_minuteur(int(args[1]), profil_min if profil_min in PROFILS else "Ne Pas Déranger")
    elif commande == "minuteur-stop":
        arreter_minuteur()
    elif commande == "veilleur":
        veilleur()
    elif commande == "serveur":
        serveur_au_premier_plan()
    else:
        menu()
