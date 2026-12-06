# Consolidation Volp-E — 6 décembre 2026

Ce rapport décrit l'état avant le flash autorisé V0.10. Voir ensuite
[le flashage et le nettoyage réversible](CLEANUP_2026-12-06.md) pour l'état actuel.

## Changements comportementaux

Le suivi existant garde son pipeline Coral unique, la sélection de cible,
l'inversion des axes, les filtres, les vitesses, la zone morte et le débit série.
`edge_softening` ajoute une épaule exponentielle monotone avant écrêtage du gain.
Valeur proposée .08, début .6 en distance signée après gain : la réponse centrale
reste exactement identique, les intentions périphériques se rapprochent doucement
du centre. Avec gain 1.5, les coordonnées extrêmes donnent environ .049 et .951,
au lieu de 0 et 1. Aucune calibration ni limite Arduino modifiée. Zéro désactive
entièrement la correction ; ce défaut conserve les anciens profils.

Les expressions explicites gardent au moins 1,2 s de priorité sur le suivi,
les regards .7 s et les clignements .6 s, même si le délai de commande manuelle
du profil rapide est .1 s. STOP reste immédiat et prioritaire.

Eyes V0.10 est un nouveau candidat, sans remplacement des anciens sketches.
Sa référence dynamique des paupières dépend du Y réellement interpolé par
l'Uno, et non d'une coordonnée brute ou d'une nouvelle commande par image.
Gains individuels normalisés : supérieures +.12, inférieures -.12 ; sens PWM
et limites individuels conservés. Le couplage s'annule à fermeture complète,
puis retrouve le regard actuel à la réouverture. En quittant TRACKING, la pose
réellement affichée est mémorisée avant interpolation vers une expression :
aucun décalage résiduel ne continue à bouger après l'installation de LISTENING.
Les impulsions inchangées ne sont plus réécrites en I²C ; le PCA maintient le PWM.

Ces gains ne prouvent pas que les espaces iris/paupières sont anatomiquement
égaux. La géométrie, les bras de levier et les désalignements doivent être
observés pour ajuster chaque gain. Aucun couplage horizontal inventé.
Voir [la procédure matérielle](../firmware/volpe_eyes_v010/README.md).

## Audit de l'ensemble du dépôt

Périmètre : inventaire des fichiers suivis et non ignorés, analyse syntaxique
de tous les Python, recherche heuristique de secrets dans ces fichiers et les
objets Git atteignables des références locales, inspection des contrats des
services, configuration, transports, budgets, mémoire, audio et actionneurs.
Ce n'est pas une preuve formelle d'absence de défaut ni une revue ligne par
ligne de toutes les anciennes interfaces. Aucune réécriture d'historique.

Le premier relevé a analysé 284 fichiers, 124 Python sans erreur syntaxique,
221 blobs historiques, sans candidat de clé/token/mot de passe selon les
motifs testés. L'outil ne révèle jamais les valeurs trouvées. Il ne couvre pas
les références distantes supprimées, les journaux GitHub ou des secrets au
format inconnu. Les chemins personnels des anciens générateurs figurent déjà
dans l'historique : corrigés dans le code actuel, historique conservé.

Vingt imports potentiellement inutilisés ont été repérés ; les deux imports
`os` réellement inutiles dans le rendu framebuffer et l'outil smoke sont retirés.
Les autres sont surtout des imports de tests ; les anciens modules, assets et
scripts de diagnostic ne sont pas supprimés sans preuve qu'ils sont abandonnés.
Les nombreux scripts temporaires et archives restent dans `var/`, ignoré et
exclu du paquet. Les seuls nouveaux fichiers de production sont légers.

Les portes de compatibilité du nouveau profil 0.10 sont ajoutées au driver,
au Core, au suivi, à la calibration, au neutre et à l'état mobile. Les profils
historiques restent acceptés ; une bannière incompatible bloque les mouvements.
Le port série est détenu par le Core seul, avec exclusion TIOCEXCL sous Linux.
Le rendu bouche utilise le socket Unix existant ; aucun nouveau processus,
serveur réseau, inférence, modèle ni dépendance de rendu ajouté.

## Sécurité et problèmes résiduels

| Niveau | Constat et traitement |
|---|---|
| Critique | Aucun défaut critique exploitable confirmé dans les interfaces actuellement observées. Cela ne vaut pas certification. |
| Élevé | Le Pi conserve une ancienne pile Debian/Python/Coral. Des dépendances héritées sont signalées par OSV ; qualification des correctifs Debian et migration à préparer sur une image de secours. Aucune mise à niveau OS ou pilote en place pendant cet audit. |
| Élevé avant validation | Les nouveaux gains de paupières ne sont pas encore validés physiquement. Firmware candidat uniquement, pas de flash automatique. Une limite PWM respectée ne suffit pas à exclure un contact mécanique. |
| Modéré | `websockets` antérieur à 17.4 est affecté par GHSA-6m5v-9gmr-5665. Le transport optionnel refuse maintenant ces versions avant connexion. Python 3.9 conserve REST/STT et TTS local ; le paquet corrigé est conditionné à Python >=3.11. Le Pi ne publie aucun serveur WebSocket. |
| Modéré | Anciennes bibliothèques système et outillage signalés par le scan des versions ; inventaire distinct de l'exploitabilité réelle, notamment pour les correctifs rétroportés Debian. |
| Modéré | L'accès SSH et le Core loopback reposent sur la confiance envers le compte Linux. Un processus déjà exécuté sous ce compte peut utiliser l'API locale. Pas d'extension d'exposition LAN. |
| Faible | Les anciens installateurs modifient login/affichage et utilisaient une synchronisation destructive. Ils refusent désormais une installation Embedded, mais restent réservés aux installations historiques explicitement revues. |
| Faible | Les configurations et rapports historiques contenaient des adresses, SSID et comptes personnels : remplacés par exemples réservés et compte générique avant publication. Paramètres privés du Pi inchangés. |

Les paquets du système et du venv ont été comparés à OSV : 120 distributions
inventoriées (certaines doublonnées entre système et venv), 24 entrées signalées.
Cela inclut des composants non utilisés par Volp-E (Flask, Jinja2, outils, etc.).
Le scan PyPI ne vérifie pas les correctifs des paquets Debian et ne couvre pas
le noyau, OpenSSL/SDL natifs ou libedgetpu. AnyIO 4.12.1 apparaît également :
les avis sur pools de processus et noms IDNA ne correspondent pas à la route
actuelle, limitée à `api.openai.com` ASCII, sans pool de processus AnyIO.
Ils restent à suivre dans la future mise à niveau contrôlée des dépendances.

Sources : [avis websockets](https://github.com/python-websockets/websockets/security/advisories/GHSA-6m5v-9gmr-5665),
[avis AnyIO IDNA](https://github.com/agronholm/anyio/security/advisories/GHSA-82r6-8w77-94w6),
[avis AnyIO process pool](https://github.com/agronholm/anyio/security/advisories/GHSA-5p39-cfhj-2xmp),
[base OSV](https://osv.dev/).

Sur le Pi : quatre services Embedded actifs sans redémarrage intempestif observé,
anciens Brain/Vision/Face inactifs. Brain uniquement sur loopback 8766 ; mobile
HTTPS sur LAN 9443, association obligatoire, Origin/CSRF, cookies protégés,
validation des hôtes, limites de taille et nombre de travailleurs. Clés privées
TLS 0600, répertoire d'association 0700, relais privilégié limité à sa liste
de services via socket 0660. Aucun secret, mémoire utilisateur ou audio copié
dans le dépôt. Clé API non ouverte pendant cet audit.

## Tests et mesures

Les tests PC et Linux sont consignés séparément dans le journal de cette
intervention ; ne pas confondre une simulation ou un test à PWM inertes avec
une validation mécanique. Le firmware candidat compile pour Uno : 17 366 octets
flash, 921 octets RAM statique, 1 127 octets disponibles hors pile.

Première suite complète de cette intervention : PC 402 tests en 40,049 s,
391 réussis et 11 ignorés ; Pi 402 tests en 256,443 s, 399 réussis et 3 ignorés.
Un test supplémentaire couvre ensuite la priorité des expressions et les
assertions des limites de paupières sont renforcées ; validations finales
consignées dans le journal. Les anciens tests V0.5–V0.9 restent conservés.

Le contrôle matériel au début de l'audit montre environ 6,23 images/s de vision,
aucune erreur de sortie regard, environ 132 Mio disponibles. Un échantillonnage
de cinq minutes mesure les quatre processus pendant les tests, sans lancer
d'inférence ni moteur d'affichage supplémentaire. Ce recul limité ne permet
pas de garantir l'absence de fuite sur plusieurs jours. Les FPS de la bouche
ne sont pas remesurés ici ; sa connexion et la fraîcheur du retour sont vérifiées.

Mesure réelle 300,01 s, 61 échantillons, en parallèle de la suite Linux à
priorité réduite : minimum disponible 110 268 Kio, 198 520 Kio disponibles en
fin de mesure ; swap presque plein (192 Kio libres sur 102 396). Pics RSS :
Core 36 808 Kio, mobile 25 384, bouche 11 884, vision 16 084. Une partie des
pages des services a pu être déplacée vers le swap : ces RSS ne constituent
pas des budgets mémoire en régime normal. Aucun PID perdu, nombre de threads
borné pendant cette fenêtre. Pics CPU, pour un cœur : Core 11,37 %, mobile
.4 %, bouche 30,26 %, vision 66 %. Aucun nettoyage de swap ou changement OS.

## Photographies, publication et retour arrière

Deux photos réelles du propriétaire ajoutées dans `assets/images/progress/`.
Copies redimensionnées proportionnellement, sans EXIF, XMP ou profil incorporé,
sans retouche du robot ; originaux conservés. Vue rapprochée dans le README.
Les générateurs historiques demandent désormais leurs sources en argument,
sans chemin personnel codé en dur ni chemin absolu dans le manifeste d'assets.

La publication consolide aussi les modules Embedded déjà présents mais non
suivis par Git. Voir l'inventaire des fichiers joint au rapport. Aucune ancienne
fonctionnalité supprimée ; seules corrections identifiées, nouveaux modules
existants et documentation sont intégrés. Push normal uniquement après suite
logicielle et revue du diff indexé, sans force push.

Retour arrière : les releases, unités sauvegardées, profils et HEX précédents
restent conservés dans l'installation privée. Une simple désactivation de
`edge_softening` restaure la réponse périphérique. Ne pas associer un profil
0.10 à un Uno toujours en 0.9. Tout retour de firmware exige à nouveau STOP,
servos hors tension, accord de flash et vérification sans START.

Restent nécessaires : observation du couplage à petite amplitude, haut/bas,
clignement pendant déplacement, expressions, écoute silencieuse, perte de
cible et STOP ; puis mesure de stabilité longue avec le firmware approuvé.


## Validation logicielle finale

Suite PC finale : 403 tests en 40,551 s, 392 réussis, 11 ignorés.
Suite Pi finale : 403 tests en 255,301 s, 400 réussis, 3 ignorés.
Après cette suite, le candidat firmware a reçu un retour explicite vers REPOS
lors de la reprise du suivi après une expression ; les dix tests ciblés du dernier paquet ont ensuite tous réussi sur le Pi
en 13,912 s, dont les deux harness du sketch final. Aucun essai physique de
ce nouveau couplage n'est inclus dans ces résultats.

L'inventaire complet des fichiers est dans
[CONSOLIDATION_FILES_2026-12-06.md](CONSOLIDATION_FILES_2026-12-06.md).


## Déploiement logiciel réellement effectué

Release `4346f2b60f6dbb96b8d4`, archive SHA-256
`43c13f0db87b921471f39746e6e45fb3784bcecb37464ddede6cb47b132f23da`.
Manifeste vérifié avant activation ; ancien profil et unités sauvegardés.
Core/Mobile seulement redémarrés, bouche et vision conservées. Le firmware Uno
reste V0.9, sans flashage. Correction périphérique .08 active, amplitude verticale
1.0 conservée ; suivi repris parce qu'il était déjà activé par le propriétaire.
Aucun START, suivi, microphone ou initiative supplémentaire au démarrage.

Validation HTTPS : accès non associé refusé (401), cinq onglets servis, bouche
connectée avec retour frais, quatre services actifs, micro/initiatives coupés,
compteurs API préservés. Cinq relevés du suivi montrent des intentions réelles,
zéro erreur de sortie, trames âgées de .106–.191 s, retour à IDLE après perte
observée. Il s'agit de télémétrie logicielle, pas d'une observation du mouvement.
Dernier relevé : 179,8 Mio disponibles, swap utilisé 88,3 Mio, température 59,1 °C.
L'avertissement ancien de Plymouth (`KillMode=none`) est resté inchangé.

Preuves privées sur le Pi : `consolidation-native-final-tests.log`,
`consolidation-final-targeted.log`, `consolidation-monitor.json`,
`consolidation-deployment.json`, `consolidation-live-validation.json`.
Aucune de ces données privées n'est incluse dans le paquet ou le dépôt.
