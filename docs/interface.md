# Centre de contrôle Swiss IPTV FR 1.0

## Installer ou mettre à niveau

Conserver l’ensemble du dépôt, y compris `config.yaml`, `tools/` et les fichiers initiaux dans `data/`. La distribution Python seule ne contient pas ces fichiers. Utiliser Python 3.11 ou plus récent. Git est nécessaire pour publier.

**Installation Windows neuve**. Décompresser le projet dans un dossier accessible en écriture. Exécuter `Installer_Swiss_IPTV.cmd`, puis `Ouvrir_Swiss_IPTV.cmd`. Le programme crée un environnement `.venv` et installe PyYAML et un FFmpeg portable. Il ne crée aucune tâche système et ne configure aucun compte GitHub à l’installation.

**Installation Linux**. Dans le dépôt, avec Python, le module venv et FFmpeg disponibles, exécuter les commandes suivantes.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
python -m swiss_iptv ui
```

**Premier cycle**. Copier `data/local-profile.example.yaml` vers `data/local-profile.yaml` et indiquer le fournisseur réel dans `isp`. Depuis la connexion suisse, ouvrir **Accueil → Mettre à jour**. Une installation neuve commence avec un catalogue vide. Les premières lectures alimentent la sélection. La [destination personnelle sur GitHub](../README.md) est facultative pour les essais locaux. Pour automatiser, ouvrir **Planification**, choisir l’horaire et activer le planificateur.

**Installation existante**. Créer un point de restauration, attendre la fin des traitements et arrêter l’interface. Mettre à jour le code dans le même répertoire en conservant les données locales, puis rouvrir l’interface. Réinstaller le planificateur depuis **Paramètres** en cas de déplacement ou de changement d’interpréteur. La vérification de version signale les mises à jour sans installer de code distant.

**Ouverture quotidienne**. Le lanceur Windows retrouve le serveur existant ou ouvre [le centre local](http://127.0.0.1:8765). La commande `python -m swiss_iptv ui --port 8766` permet de choisir un autre port.

L’application écoute uniquement sur la boucle locale. Elle n’est pas exposée au réseau domestique ou à Internet. Le navigateur affiche l’interface. Les recherches fonctionnent dans des processus Python indépendants. Fermer l’onglet ne les arrête pas. **Paramètres → Arrêter l’interface** termine le serveur local et conserve le planificateur et les tâches.

## Usage quotidien

**Accueil** distingue le fichier local, l’envoi Git et le contrôle en ligne des sept fichiers. Le dernier bilan complet conserve les échecs de guides ou de collections, même après une publication manuelle. Consulter les détails pour distinguer les lectures de ce cycle des validations récentes réutilisées. Le nombre de candidates ne constitue pas un nombre de chaînes fonctionnelles.

**Catalogue** permet de chercher un nom et de filtrer par pays, catégorie, état ou favoris. Ouvrir une chaîne donne ses sources, leur origine datée et hachée, les résultats de lecture, la résolution, les codecs et l’état de la revue d’accès. Les favoris servent à retrouver une chaîne. Ils ne remplacent pas l’activation dans la sélection.

**Mes chaînes** propose les filtres **Masquées** et **Sans guide**. Déplacer une chaîne avec les flèches, ou saisir une position et valider avec Entrée. **Annuler le classement** rétablit l’ordre précédent pendant la session. Retirer les filtres avant de changer l’ordre global. **Ordre suisse** rétablit la disposition du YAML. Le réglage est conservé dans SQLite et n’est pas écrasé par un nouvel import. Une chaîne activée reste absente si elle ne satisfait pas les contrôles d’accès et de lecture.

Après modification de la sélection, **Générer** actualise les fichiers locaux. **Publier** régénère puis pousse les cinq M3U et le rapport statique sur GitHub Pages. Les identifiants, logos, catégories et correspondances EPG sont conservés. L’URL configurée dans Kodi reste fixe.

## Aperçu vidéo

Le bouton lecture est disponible pour un flux Internet HLS ou DASH disposant d’une validation récente. L’interface lit ce flux avec FFmpeg et l’adapte localement au format WebM du navigateur, avec vidéo et audio. L’aperçu est volontairement allégé à 960 × 540 maximum, 20 images/s, limité à trois minutes et à un seul lecteur simultané. Le son est coupé au démarrage. Les contrôles permettent de l’activer.

Ces adaptations concernent uniquement l’aperçu. Kodi lit le manifeste original et garde ses possibilités de meilleure qualité. Le bouton **Télécharger pour VLC ou Kodi** télécharge une petite playlist pour un lecteur installé. Aucun enregistrement de programme n’est conservé. Fermer le lecteur termine son décodeur.

Un diffuseur peut modifier son accès entre le test et la lecture. Si l’aperçu échoue, relancer une vérification. Les flux sans accès confirmé ne sont pas forcés dans le lecteur.

## Recherches et exécutions

| Action | Fonctionnement |
|---|---|
| Mise à jour complète | Importe les collections, vérifie les chaînes, explore d’autres pistes, contrôle les guides, génère et publie si l’option automatique est active. |
| Recherche de nouvelles chaînes | Actualise les collections et explore un lot de sites officiels et de flux. Génère les résultats localement. |
| Vérification de lecture | Teste les flux de la dernière playlist ou les cibles choisies dans le catalogue, puis régénère les fichiers. |
| Actualisation des guides | Vérifie XMLTV et actualise les associations EPG des fichiers locaux. |
| Génération | Applique l’état actuel des validations et de la sélection aux fichiers locaux. |
| Publication | Régénère et publie explicitement les fichiers revus sur GitHub. |

Un seul processus traite la file. Cinq tâches au maximum peuvent être actives ou en attente. **Historique → Exécutions** contient les journaux, leur durée et leur résultat. L’annulation arrête le processus et ses descendants. Les contrôles déjà terminés restent enregistrés. Une interruption du processus de travail est identifiée lors de son prochain démarrage. **Tests de lecture** conserve aussi les essais antérieurs à l’installation de l’interface.

La progression est indiquée comme un traitement en cours, avec un journal réel. Un faux pourcentage d’avancement n’est pas annoncé pour une recherche dont la durée est inconnue.

## Planifier

Dans **Planification**, nommer la règle et choisir l’action, la date et l’heure de départ. Choisir une exécution unique, quotidienne, hebdomadaire sur les jours voulus ou à intervalle de 15 minutes à 30 jours. Le formulaire refuse une heure de départ inexistante. Le planning signale les échéances simultanées. Les heures utilisent le fuseau local du PC. Une heure inexistante au passage à l’heure d’été est sautée. Une heure répétée en automne est exécutée une seule fois. Les intervalles correspondent à une durée écoulée.

**Activer le planificateur** installe une tâche Windows sous l’utilisateur courant, sans compte administrateur, ou une entrée cron sous Linux si `crontab` est disponible. Sous Windows, l’ancienne tâche de cette installation est désactivée uniquement après enregistrement du remplacement. La tâche native vérifie les échéances chaque minute et quitte aussitôt si rien n’est dû. Sous Windows, une seconde tâche à la demande, « Swiss IPTV FR - Traitement », exécute la file dans un groupe de processus distinct : la fin du déclencheur court ne coupe pas une recherche longue. L’interface n’a pas besoin de rester ouverte.

Le PC doit être allumé, connecté et la session ouverte. Une échéance passée pendant une extinction est rattrapée une fois au prochain passage. Une recherche planifiée déjà active ne se double pas. Le badge du planificateur repose sur son dernier signal, et non seulement sur une option enregistrée.

## Sources et réglages

**Découverte → Sources** permet d’ajouter une collection publique, d’activer ou retirer un import, et d’en voir le dernier résultat. Les trois référentiels d’identité iptv-org sont conservés pour la déduplication. Les sites officiels du catalogue continuent d’être visités au-delà des collections. L’import manuel M3U exige une URL de provenance. Les nouvelles entrées restent en attente de validation.

**Paramètres** règle le budget d’exploration, les pages examinées par passage, le délai de nouvel essai, le cache et les délais des vérificateurs. Les changements sont stockés dans `data/app-settings.json`, sans réécrire le YAML audité. L’option de publication automatique concerne la mise à jour complète. Les autres actions n’envoient rien sur GitHub sans publication explicite.

La destination GitHub utilise la configuration existante dans `data/github.local.yaml` et le gestionnaire d’identifiants Git du PC. Une nouvelle installation configure son dépôt avec `tools/github_setup.py`, comme décrit dans le guide de publication. L’interface n’acquiert pas de nouveaux droits d’accès et ne collecte aucun jeton.

## Sauvegarde et maintenance

Le bouton **Télécharger une sauvegarde ZIP** télécharge un ZIP contenant des copies SQLite cohérentes du catalogue et de l’historique, la configuration, les préférences, les horaires et le profil local. Les identifiants GitHub et les médias sont exclus. Le ZIP contient les instructions de restauration manuelle, application et tâches arrêtées. La configuration de destination GitHub doit être conservée séparément lors d’un déplacement vers un autre PC.

**Créer un point de restauration** conserve un ZIP local avec son empreinte. **Restaurer** vérifie l’archive et l’intégrité SQLite puis crée un point de sécurité. Les règles horaires et la publication automatique restent en pause. Les refus actuels sont conservés pour les sources présentes. Les validations publiques et les lectures doivent être renouvelées. Effectuer une mise à jour complète, examiner la sélection puis réactiver les règles souhaitées. Les fichiers déjà servis par Pages restent inchangés. Les justificatifs externes, journaux détaillés et tâches système doivent être conservés séparément.

**Analyser le stockage** estime l’espace récupérable avant suppression. Le nettoyage automatique est désactivé par défaut. Une fois activé, il intervient après une mise à jour complète et respecte le délai choisi, 90 jours par défaut. Seules les preuves d’exploration non référencées sont candidates. Les notifications Windows peuvent signaler un échec planifié ou une baisse de qualité ou de disponibilité d’un favori après publication confirmée.

Les erreurs de l’interface sont consignées dans `data/logs/interface.log`, celles du planificateur dans `data/logs/scheduler.log` et celles des exécutions dans les journaux consultables à l’écran.

L’interface applique une restriction d’origine, un contrôle de l’hôte et un jeton anti-CSRF pour ses actions. Elle sert uniquement ses fichiers d’interface et les exports autorisés. Les protections existantes de provenance, de chiffrement et de lecture en Suisse restent dans le moteur de publication. GitHub Pages ne reçoit aucune interface d’administration ni base de données.
