"""Tests simples du gestionnaire de sonneries.

À lancer sur PC (pas besoin de Termux) :
    python3 tests/test_sonneries.py
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
TMP = tempfile.mkdtemp(prefix="sonneries_test_")
os.environ["SONNERIES_CONFIG"] = os.path.join(TMP, "config.json")

import gestionnaire_sonneries as g


class Base(unittest.TestCase):
    def setUp(self):
        g.CONFIG_FILE = os.path.join(TMP, "config.json")
        for f in os.listdir(TMP):
            os.remove(os.path.join(TMP, f))
        self.donnees = {
            "profil_actuel": "Normal",
            "regles_globales": {},
            "contacts": {
                "Maman": {"numero": "0611111111", "mode": "Super-VIP"},
                "Bob": {"numero": "0622222222", "mode": "VIP"},
                "Sil": {"numero": "0633333333", "mode": "Silencieux"},
                "Nor": {"numero": "0644444444", "mode": "Normal"},
            },
        }
        with open(g.CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(self.donnees, f)
        self._nuit_originale = g.plage_silencieuse_active

    def tearDown(self):
        g.plage_silencieuse_active = self._nuit_originale

    def nuit(self, valeur):
        g.plage_silencieuse_active = lambda data=None, maintenant=None: valeur


class TestsPlage(Base):
    def test_intervalle_nuit(self):
        self.assertFalse(g.dans_intervalle_horaire("22:00", "07:00", datetime(2026, 1, 1, 21, 59)))
        self.assertTrue(g.dans_intervalle_horaire("22:00", "07:00", datetime(2026, 1, 1, 22, 0)))
        self.assertTrue(g.dans_intervalle_horaire("22:00", "07:00", datetime(2026, 1, 1, 3, 30)))
        self.assertFalse(g.dans_intervalle_horaire("22:00", "07:00", datetime(2026, 1, 1, 7, 0)))

    def test_analyser_plage(self):
        self.assertEqual(g.analyser_plage("22:00-07:00"), ("22:00", "07:00"))
        self.assertEqual(g.analyser_plage("23:30 → 6:05"), ("23:30", "06:05"))
        self.assertIsNone(g.analyser_plage("25:00-07:00"))
        self.assertIsNone(g.analyser_plage("n'importe quoi"))

    def test_plage_par_defaut(self):
        cfg = g.charger_config()
        self.assertTrue(g.plage_silencieuse_active(cfg, datetime(2026, 1, 1, 23, 0)))
        self.assertFalse(g.plage_silencieuse_active(cfg, datetime(2026, 1, 1, 12, 0)))


class TestsAppels(Base):
    def test_nuit_super_vip_sonne(self):
        self.nuit(True)
        self.assertEqual(g.analyser_appel("0611111111")["mode_sonnerie"], 2)

    def test_nuit_autres_silencieux(self):
        self.nuit(True)
        for numero in ("0622222222", "0633333333", "0644444444", "0699999999"):
            resultat = g.analyser_appel(numero)
            self.assertEqual(resultat["mode_sonnerie"], 0, numero)
            self.assertEqual(resultat["raison"], "plage_silencieuse", numero)

    def test_jour_comportement_normal(self):
        self.nuit(False)
        self.assertEqual(g.analyser_appel("0622222222")["mode_sonnerie"], 2)
        self.assertEqual(g.analyser_appel("0644444444")["mode_sonnerie"], 2)
        self.assertEqual(g.analyser_appel("0633333333")["mode_sonnerie"], 0)

    def test_profil_ne_pas_deranger(self):
        self.nuit(False)
        data = g.charger_config()
        data["profil_actuel"] = "Ne Pas Déranger"
        self.assertEqual(g.analyser_appel("0622222222", data)["mode_sonnerie"], 0)
        self.assertEqual(g.analyser_appel("0611111111", data)["mode_sonnerie"], 2)

    def test_memes_numeros(self):
        self.assertTrue(g.memes_numeros("06 11 11 11 11", "+33 6 11 11 11 11"))
        self.assertFalse(g.memes_numeros("0611111111", "0622222222"))


class TestsNotifications(Base):
    def test_nuit(self):
        self.nuit(True)
        self.assertEqual(g.eval_notification("Maman")[0], "sonne")
        self.assertEqual(g.eval_notification("Bob")[0], "silence")
        self.assertEqual(g.eval_notification("inconnu", True)[0], "silence")

    def test_jour(self):
        self.nuit(False)
        self.assertEqual(g.eval_notification("Maman")[0], "sonne")
        self.assertEqual(g.eval_notification("Bob")[0], "sonne")
        self.assertEqual(g.eval_notification("Sil")[0], "silence")
        self.assertEqual(g.eval_notification("Nor")[0], "sonne")
        self.assertEqual(g.eval_notification("inconnu", True)[0], "silence")


class TestsHistorique(Base):
    def test_changement_profil_enregistre(self):
        g.definir_profil("Vibreur", verbeux=False, source="test")
        hist = g.lire_historique_profils()
        self.assertEqual(hist[-1]["profil"], "Vibreur")
        self.assertEqual(hist[-1]["ancien"], "Normal")
        self.assertEqual(hist[-1]["source"], "test")

    def test_export_journal(self):
        g.enregistrer_appel("0611111111", "Maman", "Super-VIP", "Normal", "sonne", "profil")
        g.exporter_journal_texte()
        fichiers = [f for f in os.listdir(TMP) if f.startswith("journal_sonneries_") and f.endswith(".txt")]
        self.assertEqual(len(fichiers), 1)
        with open(os.path.join(TMP, fichiers[0]), encoding="utf-8") as f:
            self.assertIn("Maman", f.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
