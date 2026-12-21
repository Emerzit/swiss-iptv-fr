# Swiss IPTV FR

Catalogue et vérification de chaînes francophones pour une réception personnelle en Suisse, avec une URL M3U fixe sur GitHub Pages. Le code original est sous MIT. Les droits des programmes, marques, logos, guides et données de tiers restent à leurs titulaires (voir [NOTICE.md](NOTICE.md)).

## Centre de contrôle local · version 1.0.0

Sur un PC déjà configuré, ouvrir **Ouvrir_Swiss_IPTV.cmd**. L’interface écoute sur [127.0.0.1:8765](http://127.0.0.1:8765). Sur une installation neuve, conserver le dépôt complet et suivre le [guide d’installation et de gestion](docs/interface.md). Sous Windows, **Installer_Swiss_IPTV.cmd** crée un environnement Python isolé et installe les dépendances. Sous Linux, lancer l’application depuis le dépôt avec Python 3.11 ou plus récent.

- **Accueil** distingue la génération locale, l’envoi Git et la vérification des fichiers sur Pages. Le bilan du dernier cycle reste accessible après un autre envoi.
- **Mes chaînes** permet la recherche, le masquage, la remise en service, le classement au clavier, l’annulation du classement et l’aperçu audiovisuel. Le filtre Sans guide signale les lacunes XMLTV.
- **Découverte** regroupe catalogue, sources, import M3U, recherches, vérifications, guides et exports. Les candidatures restent séparées des liens validés.
- **Planification** propose quatre périodicités, la pause et le rattrapage après extinction. **Historique** permet de filtrer les exécutions et les lectures par texte ou date.
- **Paramètres** regroupe sauvegardes locales, restauration en pause, contrôle de version, alertes Windows et entretien du stockage.

Le lecteur Kodi reçoit les fichiers statiques publiés. Aucune interface d’administration n’est exposée sur le réseau. [Journal des versions](CHANGELOG.md) · [Contrôles et limites](docs/automatisation.md)

## Utilisation dans Kodi

Configurer une seule fois **Client IPTV Simple** avec cette liste M3U distante :

```text
https://emerzit.github.io/swiss-iptv-fr/swiss-fr-internet.m3u
```

Activer son actualisation périodique, par exemple chaque heure. Le lien du guide est intégré dans le M3U. Si Kodi possède déjà un autre guide imposé, le remplacer par :

```text
https://epgshare01.online/epgshare01/epg_ripper_CH1.xml.gz
```

Les mises à jour de la playlist sont ensuite récupérées à la même URL. [Instructions Kodi](docs/kodi-sunrise.md) · [Site et fichiers](https://emerzit.github.io/swiss-iptv-fr/) · [Dépôt](https://github.com/Emerzit/swiss-iptv-fr).

La sélection initiale de 54 chaînes a été élargie automatiquement : les nombres actuels et les résolutions réellement décodées figurent sur le [site publié](https://emerzit.github.io/swiss-iptv-fr/) et dans son [rapport JSON](https://emerzit.github.io/swiss-iptv-fr/status.json). Les tests sont réalisés sur le PC Sunrise en Suisse. RTS 1/2, TF1 Suisse, France 2–5, M6 Suisse et ARTE sont conservées dans l’ordre romand. France 24 a été améliorée de 640 × 360 à 1920 × 1080. Le guide couvre au moins les 45 correspondances de la sélection initiale quand son contrôle reste valide. Ces essais courts ne garantissent pas la disponibilité continue ou tous les programmes.

## Mise à jour et publication

Le planificateur natif exécute les horaires enregistrés dans **Planification**. Le réglage initial est une **mise à jour quotidienne à 12 h**, avec rattrapage d’une échéance manquée lorsque le PC redevient disponible. Le PC doit être allumé, connecté et la session ouverte. L’interface, Kodi et Codex peuvent être fermés. Les flux Kodi arrivent directement aux lecteurs depuis les diffuseurs ou distributeurs ; l’aperçu du centre de contrôle est uniquement local.

```text
PC Sunrise : observer CH → actualiser les sources mondiales et leurs preuves
           → vérifier les chaînes et les meilleures variantes → explorer les candidates
           → appliquer les règles de provenance et d’accès → contrôler XMLTV
           → générer les fichiers → pousser la branche gh-pages
GitHub Pages : publier automatiquement la branche → Kodi relit la même URL
```

Un contrôle depuis un runner GitHub étranger n’est pas étiqueté CH. Le programme n’installe pas de runner permanent sur le PC. Il s’exécute localement pendant la mise à jour, puis se termine. Le démarrage de la tâche permet de rattraper un PC éteint à l’heure habituelle. La version déjà publiée reste accessible quand le PC est éteint.

Pour lancer aussi une mise à jour à la demande : **`Mettre_a_jour.cmd`**, ou :

```powershell
python tools/update.py
```

La tâche **Swiss IPTV FR - Planificateur** appelle brièvement `tools/scheduler_tick.py` chaque minute et à l’ouverture de session. Si une échéance est due, un processus de travail exécute la file puis se termine. L’installation depuis l’interface remplace uniquement l’ancienne tâche de cette installation. Les journaux sont accessibles dans **Historique** et conservés dans `data/logs/`. Le résultat d’une mise à jour complète figure aussi dans `output/audit/update.json`, et le reçu de publication dans `data/publication-state.json`. L’ancien lanceur CLI et `tools/scheduled_update.py` restent disponibles pour compatibilité.

[Installation et architecture de publication](docs/publication-github.md).

## Fichiers proposés

| Playlist | Contenu |
|---|---|
| `swiss-fr.m3u` | Une source éligible par chaîne |
| `swiss-fr-internet.m3u` | Sources Internet retenues |
| `swiss-fr-multicast.m3u` | Sources multicast validées sur leur réseau opérateur (actuellement aucune) |
| `swiss-fr-regional.m3u` | Télévisions régionales suisses |
| `swiss-fr-news.m3u` | Chaînes d’information |

Le profil de `config.yaml` place RTS 1/2, TF1 Suisse et les grandes généralistes en tête, puis les autres familles, dans un ordre inspiré de la référence transmise. Les identifiants restent stables, les variantes CH sont préférées par emplacement, les numéros `tvg-chno` et les noms sont personnalisables. Les logos restent des références externes ; ils ne sont pas réhébergés.

## Installation du programme

Python 3.11+, Git, PyYAML et FFmpeg. SQLite est fourni avec Python. FFprobe n’est pas requis : FFmpeg analyse les flux et décode la vidéo et l’audio.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install .
# Fournir FFmpeg dans le PATH ; autre solution :
python -m pip install imageio-ffmpeg
```

Sous Debian/Raspberry Pi OS, si l’on souhaite exécuter les scripts ailleurs : installer `python3-venv`, `git` et `ffmpeg`, créer un environnement virtuel et exécuter `python -m pip install .`. Dans l’installation décrite ici, **tous les tests sont effectués sur le PC et le Raspberry Pi sert uniquement de lecteur Kodi**.

Le catalogue initial est reproductible depuis `data/curated-sources.yaml`. Les décisions éditoriales sont séparées dans `data/public-reviews.yaml`. La tâche importe aussi les listes francophones mondiales iptv-org, Free-TV et plusieurs listes iptv-ch, puis visite progressivement les sites des diffuseurs francophones présents dans les métadonnées. Les entrées `discovery.inputs` sont extensibles ; aucun pays étranger n’est exclu. Une nouvelle installation effectue ses propres lectures avant de générer une playlist exploitable.

Pour activer un dépôt personnel avec l’authentification Git déjà enregistrée :

```powershell
Copy-Item data/local-profile.example.yaml data/local-profile.yaml
# Adapter isp au fournisseur réel avant les tests.
python tools/github_setup.py --owner VOTRE_COMPTE --name swiss-iptv-fr
python tools/update.py
python tools/github_setup.py --owner VOTRE_COMPTE --name swiss-iptv-fr --pages
python -m swiss_iptv ui
# Dans Planification, cliquer sur Activer le planificateur.
```

Le propriétaire doit correspondre au compte authentifié. Aucun jeton n’est écrit dans les scripts ou fichiers YAML ; Git utilise son gestionnaire d’identifiants. Le réglage local `data/github.local.yaml` est ignoré par Git. Configurer ensuite Kodi avec l’URL du nouveau compte.

## Contrôles et périmètre

La validation essaie les meilleures variantes HLS et représentations DASH, décode réellement la vidéo et l’audio, puis se rabat sur une variante inférieure en cas d’échec technique. Elle préfère l’audio français lorsqu’il est annoncé. Les sources éligibles sont comparées sur la résolution décodée, la cadence et le débit déclaré ; une promesse « HD » dans un M3U ne constitue pas une preuve. Les lecteurs conservent leurs possibilités d’adaptation. Les ressources DRM, les clés HLS et les URL d’authentification copiées ne sont pas traitées. Les entrées publiques stables peuvent suivre les redirections normales du CDN, sans fabrication de jeton.

Trois tentatives sont prévues, dans une enveloppe de temps bornée, avant de conclure à certaines indisponibilités. Un 403 reste un refus de cause indéterminée, un timeout ne prouve pas une panne générale et le multicast exige le réseau opérateur correspondant. La sélection Internet ne nécessite pas les flux multicast Sunrise qui ont échoué aux essais.

La publication exige une provenance, une décision positive pour le périmètre public et une lecture CH récente. Les nouveaux liens peuvent être ajoutés automatiquement après application des règles documentées : référence exacte dans un lecteur officiel, ou remplacement au sein du même service d’une chaîne déjà examinée ; flux linéaire clair, image et audio décodés en Suisse, aucun compte ni contournement. Un domaine ressemblant à celui d’un diffuseur ou une playlist communautaire ne suffit pas. Une identité ambiguë, une langue explicitement différente ou des droits non établis restent en attente. Les décisions de refus priment sur l’automatisation.

Les décisions expirent après 90 jours, les lectures après 48 h et les contrôles EPG après 24 h. Les décisions automatiques sont réévaluées sur des preuves actuelles ; la date n’est pas simplement repoussée. Une décision éditoriale publique arrivée à échéance ne peut être renouvelée que si elle satisfait à nouveau les mêmes contrôles de provenance et d’accès. La revue concerne un annuaire de liens externes, sans licence des programmes ni permission écrite de chaque titulaire. [Règles, rotation et limites](docs/automatisation.md).

La couverture actuelle du guide CH1 d’[EPGSHARE01](https://epgshare01.online/) est indiquée sur le site et dans `status.json`. Il reste fourni par ce tiers, sans copie des grilles sur GitHub. XMLTV.ch (HTTP 503) et XMLTV.fr (certificat TLS non conforme) restent des replis non fonctionnels au dernier contrôle. Aucune vérification TLS n’est désactivée.

## Développement et audit

```sh
python -m unittest discover -s tests -v
python -m swiss_iptv sync
python tools/acquire.py
python -m swiss_iptv bootstrap
python -m swiss_iptv discover
python -m swiss_iptv epg-check
python -m swiss_iptv inventory
python -m swiss_iptv report
```

La collecte élargie du 15 novembre a porté le catalogue à plus de 1 300 identités candidates. Il contient des variantes historiques, des chaînes sans flux trouvé et des droits non établis ; il ne représente pas une offre fonctionnelle de 1 300 chaînes. Le catalogue SQLite, les documents de preuve et les rapports détaillés restent locaux.

84 tests automatisés couvrent notamment les vrais décodages HLS/DASH à plusieurs résolutions, le repli après échec de la variante supérieure, l’audio séparé, la provenance, les décisions de publication autonome, le cache conditionnel, les ambiguïtés EPG, les lignes malformées d’une référence, les feeds multilingues sans piste française établie et les restrictions de compte connues. Les tests de l’interface couvrent aussi ses API HTTP réelles, la persistance de la sélection, la sauvegarde, la file de processus, son annulation et les horaires ; le cas de changement d’heure est exécuté sous Linux. Les workflows Windows/Linux exécutent les tests. Un audit Internet quotidien GitHub garde son pays inconnu et ne publie aucune validation CH.

La comparaison avec `tvopenchfr.m3u` est recalculée à chaque génération et affichée sur le site, chaîne par chaîne. Un total supérieur ne signifie pas que toutes les chaînes de la référence sont couvertes. Les dimensions décodées sont distinguées des simples mentions HD/FHD ; une égalité de qualité globale n’est pas annoncée sans mesure des flux de référence. [Résultats de la comparaison](docs/comparaison-tvopenchfr.md).

Voir les [sources supplémentaires examinées](docs/sources-supplementaires.md), l’[audit initial](docs/audit-phase1.md), les [résultats avant publication](docs/resultats-et-limites.md) et l’[architecture de publication](docs/publication-github.md). Le chargement de l’interface Kodi cible n’a pas été observé à distance. L’exhaustivité, l’identité de toutes les émissions et la disponibilité continue restent des limites des échantillons courts.
