<!-- =============================================================================
HYDRA-UMC-OS - Platform layer for a CM5 node on Raspberry Pi OS
Copyright (C) JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
GPL-3.0-or-later - see LICENSE
============================================================================= -->

<p align="center">
  <img src="images/HYDRA_UMC_BANNER.svg" alt="HYDRA-UMC-OS banner" width="100%">
</p>

# 🖥️ HYDRA-UMC-OS

<p align="center"><a href="README.md">🇺🇸 English</a> | <a href="README_spa.md">🇪🇸 Español</a> | 🇫🇷 <b>Français</b> | <a href="README_ita.md">🇮🇹 Italiano</a> | <a href="README_deu.md">🇩🇪 Deutsch</a> | <a href="README_zho.md">🇨🇳 简体中文</a> | <a href="README_jpn.md">🇯🇵 日本語</a> | <a href="README_por.md">🇵🇹 Português</a></p>

### La couche plateforme reproductible d'un nœud HYDRA-UMC sur Raspberry Pi OS

<p align="center">
  <img src="https://img.shields.io/badge/License-GPL%203.0--or--later-blue.svg" alt="GPL 3.0 or later">
  <img src="https://img.shields.io/badge/Platform-Raspberry%20Pi%20OS%20%7C%20CM5-red.svg" alt="Platform">
  <img src="https://img.shields.io/badge/Services-systemd%20%7C%20udev-orange.svg" alt="Services">
  <img src="https://img.shields.io/badge/Stack-Debian%20%7C%20Python%20%7C%20Shell-blueviolet.svg" alt="Stack">
  <img src="https://img.shields.io/badge/Tests-270%20passing-2ea44f.svg" alt="Tests">
  <img src="https://img.shields.io/badge/Version-0.7.3-0f6cbd.svg" alt="Version">
  <img src="https://img.shields.io/badge/Maturity-functional-0F6CBD.svg" alt="Maturity">
</p>

---

> **État de la sûreté et de la cybersécurité :** cet écosystème n'est pas un système de sécurité certifié. Il n'existe pas encore de chaîne d'E-STOP matérielle, ni de limites ou de verrouillages imposés par le firmware; des commandes de mouvement n'ont déplacé de vraies machines que sur une imprimante 3D et une machine de placement (pick and place), pas sur une CNC ni un laser, et aucun arrêt ici n'est une fonction de sécurité ; les images de firmware sont contrôlées par CRC-32 et une signature Ed25519, et une compilation de version refuse les clés de développement publiées (les chargeurs d'URTC derrière le relais n'utilisent plus de clé partagée : la carte principale vérifie un enregistrement Ed25519 contre une table de clés publiques, et une carte d'extension n'installe une image que si la carte principale lui a confirmé cette image exacte) ; TLS et TLS mutuel sont optionnels et désactivés par défaut ; aucune carte propre n'a encore été assemblée ni testée. Lisez la [base de sécurité](https://github.com/JuanenRac/HYDRA-UMC-DOCS/blob/main/docs/SECURITY_BASELINE.md) et le [modèle de menaces](https://github.com/JuanenRac/HYDRA-UMC-DOCS/blob/main/docs/THREAT_MODEL.md) avant de vous fier à une affirmation d'ici pour la sécurité d'une personne.

> **Relevé de banc :** le mainteneur a essayé ce projet sur son banc avec du matériel réel ; les détails du montage ne sont pas publiés. Ce n'est ni une validation de la carte propre à cette conception, qui n'a pas encore été assemblée, ni une certification.

---

## 📋 En un coup d'œil

| | |
|---|---|
| Version | `0.7.3` |
| Maturité | Fonctionnel |
| Tests | 270 (`python -m unittest discover -s agent/tests`) |
| Technologie | Raspberry Pi OS ARM64 / Debian/apt / systemd / udev / NetworkManager |
| Cible | Le Raspberry Pi CM5 d'une cellule HYDRA-UMC |
| Sur matériel réel | Exécuté sur un banc d'essai : la vérification d'honnêteté de ce README indique quelles parties ont tourné sur du matériel réel |

**Aller à :** [Présentation](#-présentation) · [Architecture](#-architecture) · [Démarrage rapide](#-démarrage-rapide) · [Tests](#-tests) · [Structure du dépôt](#-structure-du-dépôt) · [Projets liés](#-projets-liés)

## 🚦 État du projet

Chaque ligne est une partie de ce dépôt et le feu dit où elle en est aujourd'hui. Elle est écrite d'après ce que le dépôt peut montrer (tests, compilations, exécutions), pas d'après ce qui est prévu.

🟢 Fait et vérifié · 🟡 Fonctionne, avec des limites connues · 🟠 À moitié fait ou pas encore vérifié · 🔴 Pas fait ou ne fonctionne pas

| Domaine | État | Ce que cela veut dire ici |
|---|---|---|
| Logiciel | 🟡 | Fonctionne pour son usage principal ; la vérification d'honnêteté de ce README liste ce qui manque encore |
| Tests | 🟢 | 270 tests automatiques, exécutés à chaque modification |
| Matériel réel | 🟡 | Exécuté sur un banc d'essai : la vérification d'honnêteté de ce README indique quelles parties ont tourné sur du matériel réel |
| Intégration | 🟡 | Ses messages et ses routes sont vérifiés par rapport aux contrats partagés du SDK ; il n'a pas fonctionné avec l'équipement réel |
| Sécurité | 🟠 | Quelques protections existent (un jeton, des limites sur ce qu'il accepte) mais elles ne sont pas toutes couvertes par des tests ; personne hors du projet ne les a relues |
| Déploiement | 🟠 | Le paquet .deb publié est réellement utilisé ; une image construite avec HYDRA-UMC-OS-REBUILDER n'a pas été utilisée |
| Exploitation | 🟠 | Il écrit des journaux ; il n'a pas encore de point de métriques ni de santé |
| Documentation | 🟢 | README en huit langues, vérifié par rapport au manifeste à chaque modification |

## 🎯 Présentation

HYDRA-UMC-OS est la couche de plate-forme installable pour un nœud HYDRA-UMC CM5.
Il est construit sur Raspberry Pi OS ARM64 ; il ne remplace pas Linux, le
Noyau Raspberry Pi, systemd, NetworkManager, libcamera ou SDK du fournisseur.

Sa responsabilité est de fournir un profil reproductible du dispositif HYDRA-UMC :
configuration, cycle de vie du service, identité locale, diagnostics,
la marque visuelle et les mises à jour coordonnées des composants HYDRA-UMC.

**Vérification d'honnêteté - ce qui fonctionne réellement aujourd'hui :** l'agent de dispositif en lecture seule (`agent/src/hydra_umc_os/agent.py` : `DeviceDescriptor`/`HealthReport`, vérifications de température/stockage/réseau, chargement du profil de configuration) est réel et testé (270 tests unitaires, `agent/tests/test_agent.py`, `python -m unittest discover`). `provisioning/preflight_cm5.py` est vérifié comme idempotent et sans effet de bord par un test réel qui l'exécute deux fois et compare la sortie (`tools/verify_preflight_idempotent.py`), plus 5 vérifications réelles de cas négatifs (`tools/verify_preflight_negative.py`) ; le mécanisme de sauvegarde/restauration de `provisioning/rollback.py` est vérifié par 10 vérifications réelles, y compris un scénario d'échec partiel authentique (`tools/verify_rollback.py`) ; la machine à états de repli en mode AP de `provisioning/wifi_provision.py` est vérifiée par 46 vérifications réelles contre un NetworkManager factice, dont un véritable aller-retour HTTP de bout en bout sur un socket loopback réel (`tools/verify_wifi_provision.py`) - aucune des trois n'a besoin des droits root ni d'une CM5 physique pour être vérifiée. Ce qui n'a jamais été testé : du matériel CM5 réel. `image-builder/` n'est que de la documentation (un README de notes de reproductibilité, pas encore de code d'assemblage d'image) ; `packages/debian/` contient les scripts du mainteneur et le fichier de copyright du paquet `hydra-umc-platform-base`, que `tools/build_deb.py` construit en un vrai `.deb` (Python pur, sans dpkg, les mêmes octets à chaque fois) et que `tools/verify_deb_package.py` relit ; il n'a pas été installé sur une vraie CM5. Voir `CHANGELOG.md` pour ce qui a déjà été livré exactement, et `docs/CM5_SOFTWARE_READINESS.md` pour la limite exacte entre ce qui est vérifié ici et ce qui nécessite encore du matériel physique.

**Un seul écran local à la fois :** le réglage `HYDRA_LOCAL_SCREEN` (`hdmi` par défaut, `dsi` ou `none` ; enregistré avec `provisioning/install_kiosk.sh --screen <valeur>` dans `/etc/hydra-umc/local-screen.conf`) décide qui possède `tty1` : le kiosque HDMI de ce dépôt, l'application de HYDRA-UMC-DSI ou personne, de sorte que les deux kiosques ne réclament jamais la console en même temps. Voir `docs/CM5_PROVISIONING.md`. Testé avec des simulations ; non exécuté sur un vrai CM5.

## 🧩 Rôle dans HYDRA-UMC

**HYDRA-UMC-OS** est la couche plateforme d'un nœud CM5 : configuration, cycle de vie des services, identité locale, diagnostic, habillage visuel et mises à jour coordonnées sur Raspberry Pi OS, avec un agent d'appareil en lecture seule. Il ne remplace ni Linux, ni systemd, ni les SDK des fabricants ; l'image est construite par `HYDRA-UMC-OS-REBUILDER`. Cette image est celle du banc pilote CM5 ; la plateforme visée par HYDRA-UMC est un NVIDIA Jetson Orin NX 16 Go (JetPack ou Debian), dont l'image n'est pas encore définie et n'a été ni construite ni testée.

## 🏛️ Architecture

<p align="center">
  <img src="images/architecture.svg" alt="HYDRA-UMC-OS architecture" width="100%">
</p>

## 🖼️ Captures d'écran

Capturées sur un banc d'essai avec des données d'exemple fictives et sans installation réelle derrière.

<p align="center">
  <img src="images/screenshots/splash.png" alt="Écran de démarrage du kiosque" width="100%">
</p>

<p align="center"><em>`splash.html`, la page affichée par le kiosque pendant le démarrage du serveur, rendue dans un navigateur avec son image animée à côté, comme l'installateur la laisse.</em></p>

## 🚀 Démarrage rapide

Les tests de l'agent n'exigent que Python 3.11 ou plus récent ; l'image elle-même est construite par `HYDRA-UMC-OS-REBUILDER`.

```bash
PYTHONPATH=agent/src python3 -m unittest discover -s agent/tests
./build-test.sh  # non-mutating build check (build-test.bat on Windows)
```

## 🧪 Tests

270 tests automatiques s'exécutent avec `python -m unittest discover -s agent/tests`. Ils n'ont besoin ni de matériel ni de rien en dehors de cette machine.

La CI exécute `HYDRA_UMC_CI=1 python tools/ci_validate.py`, qui vérifie le manifeste, les documents, les huit README et les images.

## 🏗️ Compilation et publication

Utilisez la vérification de compilation sans versionnement avant une compilation de publication :

| Action | Windows | Linux / macOS |
|---|---|---|
| Vérification de compilation (sans modifier la version ni le CHANGELOG) | `build-test.bat` | `./build-test.sh` |
| Exécution / développement (si disponible) | `run*.bat` ou `dev*.bat` | `./run*.sh` ou `./dev*.sh` |

`build-test.bat` et `build-test.sh` compilent ou valident la pile du projet sans incrémenter `hydra-umc.project.json` ni modifier `CHANGELOG.md`. Ils peuvent uniquement créer les sorties normales du compilateur. Les scripts existants `build*.bat`, `build*.sh`, `run*` et `dev*` conservent leur comportement spécifique de versionnement ou d'exécution ; utilisez-les lorsque ce comportement est requis.

## 📂 Structure du dépôt

<p align="center">
  <img src="images/repository-structure.svg" alt="Repository structure of HYDRA-UMC-OS" width="100%">
</p>

<details>
<summary>Version texte de l'arborescence</summary>

```text
HYDRA-UMC-OS/
├── docs/                      Spécifications d’architecture, d’installation, de service et de mise à jour.
├── image-builder/             Notes officielles sur les limites d’assemblage d’images et la reproductibilité du système d’exploitation Raspberry Pi.
├── packages/                  Scripts du mainteneur et copyright du paquet Debian `hydra-umc-platform-base` (construit par `tools/build_deb.py`).
├── agent/                     Descripteur de périphérique Python en lecture seule et agent d'intégrité avec tests unitaires.
├── systemd/                   Unités de cycle de vie renforcées `hydra-umc-agent.service` et `hydra-umc-wifi-provision.service`.
├── config/                    Schémas par défaut et configuration non secrète.
├── provisioning/              Installateurs de la CM5 (un par service, générés à partir de la table des installateurs, avec un crochet de compilation pour ce qui doit être compilé ou téléchargé), premier démarrage, diagnostic, récupération, sauvegarde et restauration des réglages, pare-feu, TLS pour MQTT, kiosque et écran de démarrage, règles polkit et les vérifications d'une installation.
├── tools/                     Outils de paquet et de version (`build_deb.py`, `package_component.py`), les vérifications `verify_*.py` des scripts de provisionnement et les vérifications de CI partagées.
├── .github/                   workflow de CI et modèles de tickets
├── images/                    Bannière et captures du README
├── CHANGELOG.md               ce qui a changé à chaque version
├── build-test.sh              vérification de build sans modification
├── build.sh                   construit et vérifie ; ne change jamais la version
├── bump_manifest_version.py   synchronise la version du manifeste
├── bump_version.py            montée de version explicite
├── hydra-umc.project.json     manifeste : version, maturité, famille
├── run.sh                     démarre le programme
└── test.sh                    lance les tests
```

</details>

## 🗺️ Feuille de route et limites connues

**Limites connues aujourd'hui**

**Limites connues aujourd'hui**

### Statut

L'agent de base, sa configuration non secrète validée, une unité systemd
renforcée et des tests côté hôte sont implémentés. L'agent est délibérément
lecture seule : l'assemblage de l'image de production et la validation matérielle CM5 restent
portes de dégagement séparées.

Le preflight d'installation (`provisioning/preflight_cm5.py`) s'avère
idempotent et sans effet de bord grâce à un test réel - deux exécutions
consécutives produisent une sortie identique octet pour octet et ne
touchent aucun fichier dans ce dépôt - et un mécanisme réel de
sauvegarde/restauration (rollback), indépendant de l'hôte
(`provisioning/rollback.py`), protège l'unique fichier système que
`install_local_agent.sh` écrase inconditionnellement à chaque exécution.
Les deux sont vérifiés sans root ni CM5 - voir
`tools/verify_preflight_idempotent.py` et `tools/verify_rollback.py`.

**Le provisionnement WiFi de premier contact est réel lui aussi**
(`provisioning/wifi_provision.py` / `hydra-umc-wifi-provision.service`) :
un vrai repli en mode point d'accès NetworkManager pour un CM5 headless
sans réseau connu - il active un vrai point d'accès (`nmcli device wifi
hotspot`) auquel le téléphone/ordinateur portable d'un opérateur peut se
connecter pour soumettre le vrai SSID/mot de passe cible via un petit
formulaire HTTP local, désactive le point d'accès et rejoint le vrai
réseau en cas de succès, le restaure en cas d'échec afin que l'appareil
ne reste jamais bloqué. La machine à états est entièrement testée
unitairement contre un faux NetworkManager, y compris un véritable
aller-retour HTTP de bout en bout sur un vrai socket loopback - voir
`tools/verify_wifi_provision.py`. Installé par `install_cm5_base.sh`
mais délibérément non activé automatiquement, car il ne doit tourner que sur un appareil qui en a vraiment besoin : le mot de passe de son point d'accès et un code d'installation à usage unique sont générés pour chaque appareil au premier démarrage et lus une seule fois dans le journal - voir la section 3 de `provisioning/CM5_DEPLOYMENT_SEQUENCE.md`.

**Les installateurs sont générés à partir des manifestes.** Les `install_*.sh` des programmes sont écrits par `provisioning/generate_installers.py` à partir de la table `provisioning/install_plan.json` (elle-même lue dans les manifestes et le registre des services), afin que les étapes communes (gardes, utilisateur du service, dossier du programme, fichiers d'unité, manifeste du projet, contrat de déploiement) ne dérivent pas d'un programme à l'autre. Ce dont un programme a besoin en plus (compiler, télécharger une chaîne d'outils, créer son fichier de réglages) se trouve dans `provisioning/build_hooks/<nom>.sh`, que le script généré charge ; `tools/verify_installer_generation.py` échoue lorsqu'un programme qui a besoin d'un crochet n'en a pas ou qu'un installateur diffère de ce que écrit le générateur. Pour modifier un installateur, on modifie la table ou son crochet et on lance `python provisioning/generate_installers.py --replace` ; un programme trop peu décrit dans la table garde son propre script.

**Les secrets sont générés par appareil, jamais repris d'un modèle.** `install_server.sh` et `install_voice_ui.sh` créent leurs fichiers env à partir de l'exemple lorsqu'ils manquent et remplacent chaque valeur d'exemple (`JWT_SECRET`, le mot de passe de l'administrateur initial, le jeton du relais vocal) par une valeur aléatoire de cet appareil (`provisioning/generate_secrets.py` ; ce que l'opérateur a déjà choisi est conservé, et le mot de passe administrateur va dans un fichier lisible seulement par root, `/etc/hydra-umc/credentials/server-admin.txt`, dont le chemin est affiché à la place de la valeur sauf si le réglage `print_once` est activé, ce qu'il n'est pas par défaut), puis refusent de continuer s'il reste une valeur d'exemple ou un secret trop court ; `preflight_cm5.py` refuse un `/etc/hydra-umc/*.env` qui en porte encore. `install_industrial_gateway.sh` écrit les secrets de la pile dans `/etc/hydra-umc/gateway.env` (root seul, hors du checkout de l'utilisateur, lu par compose avec `--env-file` ; un `.env` laissé dans le checkout par une version antérieure y est déplacé) (`provisioning/gateway_env.py` : le secret de la passerelle, ainsi qu'un identifiant MQTT et une règle d'ACL par bridge de machine ; les mots de passe des bridges vont dans `/etc/hydra-umc/credentials/gateway-bridges.txt`, root seul, et aucun mot de passe n'est affiché sauf si le réglage `print_once` est activé, désactivé par défaut). Le réseau Wi-Fi de configuration n'a plus de mot de passe dans le code source : chaque appareil génère le sien et un code de configuration à usage unique à son premier démarrage (conservés dans un fichier que seul root peut lire et dont le journal indique le chemin ; à lire avec `sudo cat` pour les écrire sur l'étiquette), le formulaire demande le code (verrouillé une minute après cinq erreurs), le réseau de configuration n'est ouvert que 30 minutes après chaque démarrage et le formulaire refuse les requêtes trop volumineuses. Vérifié par `tools/verify_generate_secrets.py`, `tools/verify_gateway_env.py` et `tools/verify_wifi_provision.py`. Le nom d'hôte et le nom du réseau de configuration se terminent aussi par six caractères tirés de l'appareil (le numéro de série du Raspberry Pi, sinon l'adresse MAC), si bien que deux appareils flashés avec la même image ne partagent plus le même nom (`provisioning/device_identity.py`, vérifié par `tools/verify_device_identity.py`) ; `HYDRA_UMC_DEVICE_SUFFIX=off` conserve les noms fixes et un nom que vous choisissez vous-même n'est jamais modifié.

**Clés de signature, distribuées par l'installateur.** La clé avec laquelle la Voice UI signe le résultat d'une confirmation (`HYDRA_UMC_VOICE_UI_RESULT_KEY`) est générée une seule fois pour l'appareil par `install_server.sh` ou `install_voice_ui.sh`, celui qui s'exécute en premier, et écrite dans `/etc/hydra-umc/server.env` et `/etc/hydra-umc/voice-ui.env` (un fichier issu d'un ancien modèle reçoit la ligne), avec `HYDRA_UMC_VOICE_CONFIRM_REQUIRE_SIGNATURE=1` pour le serveur et `HYDRA_UMC_VOICE_UI_REQUIRE_SUBJECT=1` pour la Voice UI (`generate_secrets.py --ensure` ; une ligne que l'opérateur a déjà, avec n'importe quelle valeur, n'est jamais modifiée). `install_local_technician.sh` crée la clé qui signe le résultat de chaque outil dans `/etc/hydra-umc-local-technician/result.key` (`provisioning/make_result_key.py` : 64 caractères hexadécimaux aléatoires, mode 0600 dès le premier octet, root seul, jamais affichée, jamais remplacée une fois créée, jamais suivie à travers un lien symbolique) et y fait pointer le fichier de réglages ; `--no-signing` (ou `HYDRA_UMC_LOCAL_TECHNICIAN_SIGNING=off`) laisse la ligne de côté. Aucune clé n'est jamais dans l'image ni dans le dépôt, et deux appareils n'en partagent jamais une. Vérifié par `tools/verify_result_keys.py`.

**Journaux d'audit, activés par défaut.** `install_local_technician.sh` active le journal d'audit du technicien (en ajout seul, chaîné par hachage) et `install_node_healing.sh` le journal du veilleur (tous deux tournent à 5 Mio et gardent 5 fichiers) : ce qu'on a demandé au technicien et ce que le veilleur a décidé d'un nœud sont les preuves qui comptent après une panne, donc les installateurs écrivent le réglage actif dans un fichier de réglages documenté (`/etc/hydra-umc-local-technician/local-technician.env`, `/etc/hydra-umc-node-healing/journal.env`). `--no-audit` / `--no-journal` (ou `HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT=off`, `HYDRA_UMC_NODE_HEALING_JOURNAL=off`) laisse un journal éteint et commente une ligne active, sans jamais supprimer ce qui a été enregistré ; un fichier de réglages existant n'est jamais écrasé. `tools/verify_optional_journals.py` vérifie statiquement les options et les noms ; rien n'a encore été installé avec eux sur une vraie CM5.

**Un Go figé pour les services Go.** Le répartiteur de tâches, le veilleur de nœuds et le collecteur de télémétrie sont compilés sur l'appareil, et leur `go.mod` demande un Go plus récent que le `golang-go` de l'archive Debian, qui ne pouvait pas les compiler. Leurs installateurs chargent maintenant `provisioning/go_toolchain.sh` : une version de go.dev, vérifiée par rapport à son SHA-256 figé avant d'être décompressée dans `/usr/local/go-<version>` (le Go du système n'est pas touché). `tools/verify_go_toolchain.py` exécute l'aide avec un téléchargement simulé (une archive correcte, une corrompue, une déjà installée) et compare la version figée au `go.mod` des projets frères ; rien n'a encore été installé avec lui sur une vraie CM5.

**Le compilateur Rust est vérifié avant la compilation.** Les programmes Rust sont compilés sur l'appareil avec le `cargo` de l'archive Debian. Leurs crochets chargent `provisioning/rust_toolchain.sh`, qui compare `rust-version` du programme à `rustc --version` et, si le compilateur est trop ancien, s'arrête avant de compiler et indique les deux versions. `tools/verify_rust_toolchain.py` le vérifie avec un compilateur factice ; il n'a pas encore tourné sur une vraie CM5.

**Un seul registre de services.** Le port, la route de santé et l'unité systemd de chaque service viennent de `provisioning/ports.yaml` (copie du `contracts/ports.yaml` du SDK, généré à partir des manifestes des projets). Chaque installateur d'un service se termine en disant où regarder une fois qu'il tourne, et `verify_cm5_runtime.sh --with-services` sonde la route de santé de chaque service en marche (lecture seule ; ce qui ne tourne pas est ignoré). `tools/verify_service_registry.py` vérifie l'aide, les installateurs et la vérification d'exécution avec des simulacres ; rien n'a encore été installé avec cela sur un vrai CM5.

### Première étape

Terminée, selon la section État ci-dessus (code réel, tests réels, pas
encore vérifiée contre du matériel CM5 physique) :

1. ✅ Créez un profil Raspberry Pi OS ARM64 pour CM5.
2. ✅ Installez `hydra-umc-platform-base` et `hydra-umc-agent`.
3. ✅ Détectez les interfaces CM5 et signalez un `DeviceDescriptor` et un `HealthReport`.
4. ✅ Démarrez uniquement les services activés via systemd.
5. ✅ Affichez localement PRÊT, DÉGRADÉ ou DÉFAUT.

## 🌍 Langues

Ce README et les documents du dépôt existent en huit langues : anglais, espagnol, allemand, français, italien, japonais, chinois et portugais (Portugal). Ils sont écrits ensemble et la CI vérifie que les huit fichiers ont les mêmes sections et les mêmes liens. Ce dépôt n'a ni écran ni catalogue de messages propre, il n'y a donc aucune chaîne d'interface à traduire.

## 🔗 Projets liés

Ce projet fait partie de l'écosystème robotique HYDRA-UMC du même auteur (JuanenRac / Electro Hobby 3D). Bon à savoir, car une demande pourrait en réalité concerner l'un de ceux-ci plutôt que ce dépôt.

**Projets Enfants**
- **[HYDRA-UMC-SDK](https://github.com/JuanenRac/HYDRA-UMC-SDK)** — le contrat JSON-Schema partagé et la barrière logicielle de contrôle des jobs contre laquelle chaque bridge valide ses commandes (pas une fonction de sécurité certifiée) ; contrats versionnés, clients légers et fixtures de conformité utilisés par le propre agent d'appareil de ce système d'exploitation.
- **[HYDRA-UMC-OS-REBUILDER](https://github.com/JuanenRac/HYDRA-UMC-OS-REBUILDER)** — outil de bureau Windows/Linux qui construit une image de ce système d'exploitation prête à graver pour la CM5, préchargée avec les versions les plus actuelles de l'écosystème et une configuration de premier démarrage façon Raspberry Pi Imager.

**Directement Liés**
- **[HYDRA-UMC](https://github.com/JuanenRac/HYDRA-UMC)** — la conception de la carte mère du bras robotique : hôte NVIDIA Jetson Orin NX + STM32H757 double cœur (la CM5 reste le banc pilote), destinée à coordonner jusqu'à 8 bras-outils via CAN-OTA/SPI-OTA (firmware à un stade précoce ; aucune carte assemblée pour l'instant) ; la plateforme matérielle et firmware CM5/MCU que cette couche système configure et supervise.
- **[HYDRA-UMC-SERVER](https://github.com/JuanenRac/HYDRA-UMC-SERVER)** — le vrai backend headless (REST/WebSocket) auquel parle réellement chaque client de contrôle ; la frontière de service authentifiée pour les intégrations gérées de ce nœud.
- **[URTC](https://github.com/JuanenRac/URTC)** — firmware pour la carte physique Universal Robot Tool Controller, plus de 25 profils d'outil sur bus CAN ; une plateforme de contrôleur d'outils indépendante intégrée via des adaptateurs explicites et versionnés.
- **[HYDRA-UMC-UPDATER](https://github.com/JuanenRac/HYDRA-UMC-UPDATER)** — outil administratif de bureau qui découvre, clone et met à jour chaque dépôt de cet écosystème ; son registre d'artefacts, ses métadonnées de compatibilité et son flux de mise à jour coordonné.
- **[HYDRA-UMC-CONNECTOR-HUB](https://github.com/JuanenRac/HYDRA-UMC-CONNECTOR-HUB)** — registre déclaratif et validateur de manifestes d'adaptateur pour les connecteurs de machines externes ; étend la propre idée de contrat du SDK aux machines externes sans remplacer les projets de passerelle industrielle.
- **[HYDRA-UMC-OPS-AGENT](https://github.com/JuanenRac/HYDRA-UMC-OPS-AGENT)** — coordinateur d'incidents de maintenance : un rôle edge à faible privilège collecte un instantané d'inventaire/santé assaini, un rôle control-plane le rend en lecture seule et demande à un fournisseur d'IA de suggérer un diagnostic - n'applique jamais de correctif ni ne déploie rien.
- **[HYDRA-UMC-DEV-SERVER](https://github.com/JuanenRac/HYDRA-UMC-DEV-SERVER)** — hôte de développement reproductible (Raspberry Pi 5 / CM5) qui héberge le code source de l'écosystème et exécute des tâches de compilation/test délimitées via une file d'attente durable ; un rôle de développement dédié, explicitement distinct d'un CM5 opérationnel.

**Fait Également Partie de l'Écosystème**

*Backend Central & Clients*
- **[HYDRA-UMC-STUDIO](https://github.com/JuanenRac/HYDRA-UMC-STUDIO)** — tableau de bord de contrôle web avec visualisation 3D multi-robot en temps réel.
- **[HYDRA-UMC-SUITE](https://github.com/JuanenRac/HYDRA-UMC-SUITE)** — centre de commande d'essaim de bureau (PySide6) pour plusieurs serveurs à la fois, empaqueté en exécutable autonome.
- **[HYDRA-UMC-ANDROID-CONTROL](https://github.com/JuanenRac/HYDRA-UMC-ANDROID-CONTROL)** — application de contrôle Android native avec connexion biométrique et un compagnon Wear OS jumelé.
- **[HYDRA-UMC-IOS-CONTROL](https://github.com/JuanenRac/HYDRA-UMC-IOS-CONTROL)** — application de contrôle iOS/iPadOS (SwiftUI) avec synchronisation WebSocket en temps réel.
- **[HYDRA-UMC-DSI](https://github.com/JuanenRac/HYDRA-UMC-DSI)** — interface tactile native pour l'écran tactile DSI 7" embarqué, intégrée directement sur le CM5.
- **[HYDRA-UMC-EDITOR-URDF](https://github.com/JuanenRac/HYDRA-UMC-EDITOR-URDF)** — créateur/éditeur graphique de bureau pour URDF qui envoie les modèles terminés vers le propre catalogue de STUDIO.
- **[HYDRA-UMC-EDITOR-STL](https://github.com/JuanenRac/HYDRA-UMC-EDITOR-STL)** — éditeur de bureau de modèles STL, transformant/remplaçant/retirant/ajoutant de vraies pièces dans le même catalogue de modèles qu'édite aussi HYDRA-UMC-EDITOR-URDF.
- **[HYDRA-UMC-BRIDGE-AMR](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-AMR)** — frontière de coordination pour les flottes AGV/AMR via un éditeur MQTT VDA 5050 (testé uniquement contre une flotte émulée).
- **[HYDRA-UMC-BRIDGE-CNC](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-CNC)** — coordinateur haut niveau pour cellules CNC avec accès au statut/octets de contrôle GRBL (testé uniquement contre un émulateur).
- **[HYDRA-UMC-BRIDGE-DROIDS](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-DROIDS)** — frontière de coordination pour droïdes à pattes/humanoïdes, avec un émetteur de commandes Boston Dynamics Spot (testé uniquement contre un émulateur).
- **[HYDRA-UMC-BRIDGE-LASER](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-LASER)** — coordinateur de cellules laser lisant 3 signaux GPIO de clé/enceinte/verrouillage (testé uniquement contre une puce simulée ; il ne peut ni armer ni tirer un laser).
- **[HYDRA-UMC-BRIDGE-OPENPNP](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-OPENPNP)** — coordinateur haut niveau sûr pour le flux de cartes du pick-and-place OpenPnP.
- **[HYDRA-UMC-BRIDGE-PRINTER3D](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-PRINTER3D)** — frontière de coordination sûre pour imprimantes 3D Moonraker/Klipper, avec de vraies commandes de tâche contrôlées.
- **[HYDRA-UMC-BRIDGE-ROS2](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-ROS2)** — coordinateur avec un transport ROS 2 rclpy à importation paresseuse (pas encore exécuté contre une installation ROS 2).
- **[HYDRA-UMC-BRIDGE-UAV](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-UAV)** — frontière de coordination pour UAV équipés de caméra, avec un émetteur de commandes MAVLink (testé uniquement contre un émulateur).

*Plateforme d'Outils URTC*
- **[URTC-FLASHER](https://github.com/JuanenRac/URTC-FLASHER)** — outil de bureau à interface graphique pour flasher les cartes URTC, CAN-OTA plus SWD/JTAG puce complète.
- **[URTC-TESTER](https://github.com/JuanenRac/URTC-TESTER)** — outil de bureau de diagnostic CAN-bus en direct pour cartes URTC, un panneau par profil d'outil.
- **[URTC-WEB-STUDIO](https://github.com/JuanenRac/URTC-WEB-STUDIO)** — alternative basée navigateur à URTC-TESTER via la Web Serial API, sans installation locale.
- **[URTC-GATEWAY](https://github.com/JuanenRac/URTC-GATEWAY)** — passerelle devant le bus CAN d'URTC : liste d'identifiants autorisés, limite de débit et clé de session ; logiciel testé sur ordinateur, pas encore sur un bus réel.

*Nœud IA de Vision (Hailo-8)*
- **[HYDRA-UMC-VISION-NODE](https://github.com/JuanenRac/HYDRA-UMC-VISION-NODE)** — hub d'intégration pour le pipeline de vision Hailo-8, avec une vraie vérification de disponibilité matérielle par étape.
- **[HYDRA-UMC-DETECTION-HEF](https://github.com/JuanenRac/HYDRA-UMC-DETECTION-HEF)** — registre réel de modèles compilés avec vérification de chargement sécurisé par architecture Hailo/checksum.
- **[HYDRA-UMC-VISION-STREAMER](https://github.com/JuanenRac/HYDRA-UMC-VISION-STREAMER)** — générateur réel de pipeline GStreamer + config MediaMTX, avec une vraie frontière d'intégration HailoRT.
- **[HYDRA-UMC-VISUAL-SERVOING-API](https://github.com/JuanenRac/HYDRA-UMC-VISUAL-SERVOING-API)** — loi de correction Position-Based Visual Servoing avec autorisation conditionnée à l'état de zone ; pas encore d'estimation de pose par caméra.
- **[HYDRA-UMC-SAFETY-ZONES](https://github.com/JuanenRac/HYDRA-UMC-SAFETY-ZONES)** — logique v0 de violation de zone, de fraîcheur de calibration et de demande d'E-STOP qui lit les positions d'objets dans un fichier ; aucun détecteur ne l'alimente et aucun E-STOP physique n'y est encore relié.

*Nœud IA Cognitif (Hailo-10)*
- **[HYDRA-UMC-COGNITIVE-NODE](https://github.com/JuanenRac/HYDRA-UMC-COGNITIVE-NODE)** — hub d'intégration pour le pipeline cognitif Hailo-10 (orchestration LLM/VLA/voix).
- **[HYDRA-UMC-VLA-ENGINE](https://github.com/JuanenRac/HYDRA-UMC-VLA-ENGINE)** — vrai encodage/décodage de jetons d'action et génération de trajectoire pour un modèle Vision-Language-Action.
- **[HYDRA-UMC-VOICE-UI](https://github.com/JuanenRac/HYDRA-UMC-VOICE-UI)** — vrai front-end vocal (VAD + analyseur d'intention) avec un relais Watch borné et soumis à confirmation.
- **[HYDRA-UMC-SEMANTIC-PLANNER](https://github.com/JuanenRac/HYDRA-UMC-SEMANTIC-PLANNER)** — vraie décomposition de tâches basée sur des règles et récupération sémantique d'erreurs sur les codes d'erreur MCU.
- **[HYDRA-UMC-DOCS-QA](https://github.com/JuanenRac/HYDRA-UMC-DOCS-QA)** — vraie recherche documentaire TF-IDF (bibliothèque standard uniquement) sur les propres documents Markdown de cet écosystème.
- **[HYDRA-UMC-LOCAL-TECHNICIAN](https://github.com/JuanenRac/HYDRA-UMC-LOCAL-TECHNICIAN)** — technicien de maintenance IA local et à portes de politique pour l'écosystème lui-même - observe, diagnostique et propose des corrections ; les deux niveaux de risque les plus élevés ne sont délibérément pas encore implémentés.

*Orchestration & Essaim*
- **[HYDRA-UMC-ORCHESTRATOR](https://github.com/JuanenRac/HYDRA-UMC-ORCHESTRATOR)** — hub d'intégration avec un vrai contrat de rapport de santé gRPC/Protobuf et une machine à états de mission.
- **[HYDRA-UMC-JOB-DISPATCHER](https://github.com/JuanenRac/HYDRA-UMC-JOB-DISPATCHER)** — vraie file de tâches basée sur la priorité avec déduplication, via une vraie API HTTP.
- **[HYDRA-UMC-NODE-HEALING](https://github.com/JuanenRac/HYDRA-UMC-NODE-HEALING)** — vrai chien de garde de santé de flotte basé sur gRPC, avec retry/backoff et détection d'incohérence d'identité.
- **[HYDRA-UMC-PATH-PLANNER-3D](https://github.com/JuanenRac/HYDRA-UMC-PATH-PLANNER-3D)** — vrai planificateur de trajectoire 3D basé sur RRT, avec vraie validation des collisions obstacle/espace de travail.
- **[HYDRA-UMC-SWARM-SYNC](https://github.com/JuanenRac/HYDRA-UMC-SWARM-SYNC)** — vraie synchronisation d'état CRDT LWW-Element-Map, testée par propriétés pour la convergence multi-cellule.

*Jumeau Numérique & Simulation*
- **[HYDRA-UMC-TWIN](https://github.com/JuanenRac/HYDRA-UMC-TWIN)** — hub d'intégration pour le moteur de jumeau numérique, avec un vrai contrat de synchronisation par compatibilité de version.
- **[HYDRA-UMC-HIL-BRIDGE](https://github.com/JuanenRac/HYDRA-UMC-HIL-BRIDGE)** — routeur hardware-in-the-loop avec un verrouillage logiciel de collision entre simulation et matériel réel (testé sans matériel réel).
- **[HYDRA-UMC-PHYSICS-REPLICA](https://github.com/JuanenRac/HYDRA-UMC-PHYSICS-REPLICA)** — vraie cinématique directe et validation des limites articulaires sur un vrai sous-ensemble URDF.
- **[HYDRA-UMC-SYNTHETIC-DATA-GEN](https://github.com/JuanenRac/HYDRA-UMC-SYNTHETIC-DATA-GEN)** — vrai générateur procédural de scènes 2D avec export d'annotations YOLO/COCO.

*Données & Analytique*
- **[HYDRA-UMC-DATALAKE](https://github.com/JuanenRac/HYDRA-UMC-DATALAKE)** — vrai magasin de séries temporelles basé sur sqlite3, avec une vraie API HTTP d'ingestion/requête.
- **[HYDRA-UMC-ANOMALY-DETECTOR](https://github.com/JuanenRac/HYDRA-UMC-ANOMALY-DETECTOR)** — vrai détecteur d'anomalies FFT + ligne de base statistique, avec surveillance de dérive.
- **[HYDRA-UMC-PRODUCTION-REPORTS](https://github.com/JuanenRac/HYDRA-UMC-PRODUCTION-REPORTS)** — vrai calcul OEE/disponibilité sur l'historique de DATALAKE, avec export CSV reproductible.
- **[HYDRA-UMC-TELEMETRY-COLLECTOR](https://github.com/JuanenRac/HYDRA-UMC-TELEMETRY-COLLECTOR)** — vrai pipeline d'ingestion CAN/WebSocket vers DATALAKE, avec déduplication par séquence.

*Passerelle Industrielle*
- **[HYDRA-UMC-GATEWAY-INDUSTRIAL](https://github.com/JuanenRac/HYDRA-UMC-GATEWAY-INDUSTRIAL)** — hub d'intégration relayant vers les protocoles industriels, avec une vraie couche de liste blanche de commandes/contre-pression.
- **[HYDRA-UMC-OPCUA-SERVER](https://github.com/JuanenRac/HYDRA-UMC-OPCUA-SERVER)** — vrai espace d'adressage OPC-UA, vérifié avec une vraie session client du protocole binaire.
- **[HYDRA-UMC-MQTT-BROKER](https://github.com/JuanenRac/HYDRA-UMC-MQTT-BROKER)** — vrai broker MQTT avec authentification par client optionnelle et ACL de sujets.
- **[HYDRA-UMC-MTCONNECT-ADAPTER](https://github.com/JuanenRac/HYDRA-UMC-MTCONNECT-ADAPTER)** — vrais points de terminaison XML MTConnect `/probe` et `/current`, avec sortie en mode dégradé.

*Outils Complémentaires & Opérations de l'Écosystème*
- **[HYDRA-UMC-DASHBOARD-AI](https://github.com/JuanenRac/HYDRA-UMC-DASHBOARD-AI)** — panneaux Smart Summaries et Anomaly Highlighting sur DATALAKE/ANOMALY-DETECTOR, avec un repli statistique honnête.
- **[HYDRA-UMC-TOOL-CLI](https://github.com/JuanenRac/HYDRA-UMC-TOOL-CLI)** — CLI de flotte avec un vrai contrat de codes de sortie stable, un vrai client en direct de la propre API de HYDRA-UMC-SERVER.
- **[HYDRA-UMC-WATCH](https://github.com/JuanenRac/HYDRA-UMC-WATCH)** — application compagnon WearOS avec des motifs d'alerte haptique et un relais vocal vers le téléphone jumelé (pas encore exécutée sur une montre physique).
- **[URTC-SMART-RACK](https://github.com/JuanenRac/URTC-SMART-RACK)** — firmware pour un rack de montage de cartes avec décodage réel d'ID d'outil et logique de préchauffage Smart Idle.
- **[URTC-VISION-TOOL](https://github.com/JuanenRac/URTC-VISION-TOOL)** — firmware plus un vrai compagnon de vision Python pour une tête d'outil d'inspection thermique/RGB.

## 📚 Documentation

Où lire la suite :

* **[`docs/AGENT_REFERENCE.md`](docs/AGENT_REFERENCE.md)** — référence réelle des commandes/sorties de `hydra-umc-agent`, la CLI de diagnostic en lecture seule.
* **[`docs/INSTALLATION.md`](docs/INSTALLATION.md)** — conception de l'installation : plateforme cible et séquence d'installation prévue.
* **[`docs/CM5_PROVISIONING.md`](docs/CM5_PROVISIONING.md)** — le guide complet pour transformer Raspberry Pi OS Lite en HYDRA-UMC-OS.
* **[`docs/CM5_WINDOWS_HOST_FLASHING.md`](docs/CM5_WINDOWS_HOST_FLASHING.md)** — la procédure vérifiée pour flasher une CM5 depuis un hôte Windows.
* **[`docs/CM5_FIRST_BOOT_CHECKLIST.md`](docs/CM5_FIRST_BOOT_CHECKLIST.md)** — une checklist de plateforme BASE pour le premier démarrage d'une CM5.
* **[`docs/CM5_PACKAGE_MANIFEST.md`](docs/CM5_PACKAGE_MANIFEST.md)** — la liste réelle des paquets par phase de déploiement.
* **[`docs/CM5_ECOSYSTEM_DEPLOYMENT.md`](docs/CM5_ECOSYSTEM_DEPLOYMENT.md)** — le plan de déploiement par phases, chacune révocable indépendamment, du reste de l'écosystème sur une CM5.
* **[`docs/CM5_SOFTWARE_READINESS.md`](docs/CM5_SOFTWARE_READINESS.md)** — ce qui a été vérifié sans matériel CM5 physique, et où cette vérification s'arrête.
* **[`docs/SERVICE_MODEL.md`](docs/SERVICE_MODEL.md)** — comment les services HYDRA-UMC s'exécutent : utilisateurs dédiés, chemins de configuration, ordre de dépendance/disponibilité.
* **[`docs/DEPLOY_CONTRACT.md`](docs/DEPLOY_CONTRACT.md)** — le contrat de déploiement des installateurs : conserver le programme en service, redémarrer l'unité si elle tourne, contrôler sa santé et remettre l'ancien programme s'il ne tient pas ; la commande `hydra-umc-os deploy`.
* **[`docs/UPDATE_MODEL.md`](docs/UPDATE_MODEL.md)** — les canaux de mise à jour séparés pour l'OS, les paquets HYDRA-UMC, les runtimes Hailo et le firmware MCU/URTC.
* **[`docs/SDK_INTEGRATION_BOUNDARY.md`](docs/SDK_INTEGRATION_BOUNDARY.md)** — comment ce dépôt consomme le contrat publié de HYDRA-UMC-SDK sans le vendoriser.
* **[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)** — règles de développement : interfaces natives de Raspberry Pi OS en priorité, l'ordre de test requis.
* **[`docs/HEADER_CONVENTION.md`](docs/HEADER_CONVENTION.md)** — la convention d'en-tête copyright/licence pour les nouveaux fichiers de code et de documentation.
* **[`provisioning/ssh_hardening.md`](provisioning/ssh_hardening.md)** — les étapes réelles de durcissement SSH pour une CM5 (vérifier la connexion par clé avant de désactiver l'authentification par mot de passe).
* [Base de sécurité de l'écosystème](https://github.com/JuanenRac/HYDRA-UMC-DOCS/blob/main/docs/SECURITY_BASELINE.md)
* [Modèle de menaces de l'écosystème](https://github.com/JuanenRac/HYDRA-UMC-DOCS/blob/main/docs/THREAT_MODEL.md)
* [Journal des modifications de ce dépôt](CHANGELOG.md)
* [Licence de ce dépôt](LICENSE.md)

## 🤝 Contribuer et communauté

* Avant une pull request, exécutez `HYDRA_UMC_CI=1 py -3 tools/ci_validate.py` (ou `HYDRA_UMC_CI=1 python3 tools/ci_validate.py`) : il doit afficher `CI_VALIDATION=PASS`. N'exécutez pas `build.sh` ni `build.bat` pour cette vérification ; compiler n'est pas vérifier.
* Les huit README sont écrits à partir d'une source unique dans HYDRA-UMC-DOCS ; ne les modifiez pas à la main. Changez la source et réécrivez-les avec `tools/make_readmes.py`.
* N'affirmez pas dans un README ce qui n'a pas tourné : écrivez « simulé » ou « non essayé sur matériel » quand c'est la vérité.
* Voir [CONTRIBUTING.md](CONTRIBUTING.md), le [code de conduite](CODE_OF_CONDUCT.md), [SECURITY.md](SECURITY.md) et [SUPPORT.md](SUPPORT.md).

## 👤 AUTEUR

**JuanenRac (Electro Hobby 3D)** · electrohobby3d@gmail.com

## 📜 LICENCE

GPL-3.0-or-later - [LICENSE](LICENSE).
