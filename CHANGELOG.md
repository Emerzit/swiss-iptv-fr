# Journal des versions

## 1.0.0 — 21 décembre 2026

- Réparation des annulations de formulaires et de la relance du lecteur. Recherche dans les aperçus, interface compacte et navigation clavier.
- Classement avec positions uniques, annulation du dernier classement, chaînes masquées récupérables, suivi XMLTV et sélection du guide valide le plus couvrant.
- Validation audio et vidéo, prise en compte de la stabilité sur 7 et 30 jours, essais ciblés et alternatives. La vérification globale de l’interface parcourt toute la sélection.
- File persistante avec rattrapage, détection des interruptions et des conflits horaires. Contrôle des pertes et comparaison des sept fichiers déployés avec les exports.
- Historique filtrable, alertes Windows, points de restauration et entretien configurable. Installation Windows depuis le dépôt et tests Chromium sur données isolées.
- Migration depuis 0.3 dans le même dossier. Conserver la base existante, arrêter puis rouvrir le centre. Voir le [guide](docs/interface.md).

## 0.3.0 — 21 décembre 2026

- Centre de contrôle local en français, avec thèmes clair/sombre et affichage adaptatif.
- Catalogue filtrable, détails des sources et des contrôles, favoris, masquage et ordre personnalisé.
- Aperçu vidéo/audio HLS et DASH dans le navigateur, limité et allégé, sans modifier les URL Kodi.
- File de tâches persistante avec lancement, annulation, journaux et reprise après interruption.
- Planifications ponctuelles, quotidiennes, hebdomadaires et à intervalle ; exécution native Windows ou cron.
- Gestion des collections, import M3U avec provenance, réglages validés et sauvegarde SQLite/ZIP.
- Publication GitHub depuis l’interface avec reçu local ; maintien des cinq playlists, des guides et de l’ordre suisse.
- 84 tests, dont API HTTP réelle, annulation de processus, persistance des préférences et changements d’heure sous Linux.
