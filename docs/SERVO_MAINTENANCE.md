# Commandes servos — entretien

> Confidentialité : adresses privées remplacées par des adresses d’exemple réservées ; ne pas les utiliser pour joindre le robot.


L'onglet **Commandes servos** permet de demander le neutre calibré existant du
firmware Eyes V0.5 : canal 0 centré (1680 µs), paupières au repos. Ce n'est pas
une commande universelle de 90° par servo. Aucune modification de calibration,
de firmware, de PCA9685 ou de canal individuel n'est réalisée. Canal 3 exclu.

## Utilisation

1. Arrêter l'écoute et la voix. Dégager les mécanismes.
2. Cocher la confirmation, puis **Mettre et maintenir au neutre**.
3. Le firmware garde les impulsions PWM au neutre ; le robot bloque les
   conversations, le suivi visuel et les autres animations pendant l'entretien.
4. **STOP — relâcher les servos** coupe les impulsions des canaux utilisés.
   Ce n'est pas une coupure électrique : couper l'alimentation avant la dépose.
5. **Quitter l'entretien** envoie STOP avant de lever le verrou. Les animations
   et l'écoute ne reprennent pas automatiquement ; le suivi se réactive
   explicitement depuis Conversation.

Depuis STOP, START place directement les servos au neutre dans le firmware
existant, puis MODE:INTERACTION suspend les animations et EXPR:NEUTRAL demande
la pose neutre (transition de 650 ms). L'interface attend 750 ms, mais aucun
capteur ne confirme la position physique. Ne pas forcer les mécanismes sous effort.
Une commande non acquittée n'est jamais rejouée automatiquement.

Ouvrir l'onglet, lire son état ou recharger la page ne déclenche aucun mouvement.
Un marqueur privé `servo-maintenance.json`, à côté de la mémoire SQLite, conserve
le verrou après redémarrage du Brain. La remise au neutre n'est jamais rejouée
au démarrage. Un marqueur illisible bloque les reprises, au lieu de les autoriser.

## Interface et arbitrage

L'appareil doit être associé. Les protections HTTPS, Origin et CSRF restent
appliquées à `POST /servos/control` :

- `{"action":"neutral","mechanisms_clear":true}` : retour et maintien.
- `{"action":"release"}` : STOP prioritaire, maintien du verrou d'entretien.
- `{"action":"finish"}` : STOP acquitté, puis sortie sans reprise automatique.

Tout champ supplémentaire, commande PWM, numéro de canal ou valeur arbitraire
est refusé avant l'accès série. Le statut est inclus dans `/conversation/state`.
Le pilote existant reste l'unique propriétaire série ; aucun second processus
matériel ou serveur n'est ajouté. Le profil V0.5 est exigé pour la pose neutre.

STOP invalide la séquence avant d'attendre une connexion ou une réponse série.
Chaque intention de la séquence vérifie l'annulation sous le verrou du pilote.
Un garde bloque les autres mouvements pendant l'entretien, y compris les
intentions tardives d'un comportement commencé auparavant. Le délai d'une
opération série déjà en cours ne peut pas être annulé physiquement par Python.
L'ARRÊT PRIORITAIRE général et le bouton STOP de l'onglet restent disponibles
pendant le retour au neutre. Une panne laisse le verrou d'entretien actif.

## Tests

349 tests PC exécutés, 339 réussis, 10 ignorés ; après les dernières protections
d'annulation, 52 tests ciblés pilote/session/entretien réussis. Les huit nouveaux
tests utilisent uniquement un transport série simulé : absence de mouvement à
l'ouverture et sans confirmation, séquence neutre, blocage des autres modules,
STOP et sortie sans reprise, conservation après redémarrage, STOP pendant la
connexion empêchant START, panne sans rejeu, échec de sauvegarde avant START et
rejet des paramètres directs par l'API. La frontière HTTPS est également testée
avec un faux serveur, sans appeler les servos.

L'installation et la présentation réelle sur le Raspberry sont vérifiées
séparément. Aucun essai mécanique réel de cette nouvelle commande n'est lancé
par le développement : il reste à effectuer par l'utilisateur, mécanismes dégagés,
avec la confirmation prévue dans l'onglet.

## Déploiement du 2 décembre 2026

Release active `92d2cf3f31d1ba8b3766`, archive SHA-256
`100979bdf93e73a46d128fdeb7f171e1441b6098cb44d1c6571d7169a51ccf7c`.
61 tests ciblés réussis sur le Python du Raspberry, dont les contrôles HTTPS.
L'interface est vérifiée sur le vrai Core : trois onglets, confirmation requise
pour activer le bouton neutre, bouton à nouveau désactivé après décochage, aucune
commande envoyée par la navigation. Contrôle mobile 390 px sans débordement
horizontal (document 375 px), puis remise à la taille initiale.

Contrôle HTTPS réel : absence d'association refusée (401), absence de CSRF
refusée (403), commandes neutres non confirmées ou paramètres PWM/canal refusés
(400), statut d'entretien présent et inactif. Aucun port série ouvert par les
contrôles, aucune action servo valide exécutée, microphone coupé, compteurs API
inchangés. Les PID de MouthEngine et du pipeline de vision sont conservés.
Le code source du firmware inclus est identique à la release précédente.

Seuls Core et Mobile ont été redémarrés ; configuration privée, calibrations,
données et Wi-Fi sont conservés. Anciennes unités dans l'audit sous
`*-before-servo-maintenance.service`. Preuves privées :
`v12-servo-maintenance-deployment.json` et `v12-servo-maintenance-smoke.json`.
Le premier retour au neutre matériel reste volontairement à la demande de
l'utilisateur, depuis le bouton confirmé, mécanismes dégagés.

Au contrôle final, le service de vision alterne redémarrage et échec de chargement
du délégué `libedgetpu.so.1` (quatre tentatives puis arrêt, repli CPU désactivé).
Le Coral reste visible en USB mais aucun flux de détection n'est disponible dans
le nouveau Core. Ce problème n'est pas corrigé dans cette intervention : l'unité
et la release de vision existantes n'ont pas été remplacées ou reconfigurées.
Le neutre d'entretien n'utilise ni caméra ni Coral. Mémoire disponible au relevé :
165,6 Mio ; MouthEngine connecté. Ne pas présenter le suivi visuel comme validé
au terme de cette installation malgré les tests réussis de l'onglet d'entretien.

## Incident USB réel — 3 décembre 2026 (résolution en cours)

Après une demande de neutre non confirmée, l'utilisateur rapporte des mouvements
persistants. Une demande STOP depuis l'API reste elle-même sans confirmation à
8 s. L'utilisateur coupe l'alimentation des servos et confirme l'arrêt mécanique.
Ne pas déclarer cet arrêt obtenu par logiciel : il résulte de la coupure physique.

Les journaux montrent `eyes_connect_failed ... SerialTimeoutException`, tandis
que le noyau signale des erreurs `dwc_otg` de transactions USB et des délais DMA.
Le port by-id existe encore ; la présence du lien n'établit donc pas que les
transferts fonctionnent. L'indisponibilité du Coral peut être liée au bus USB,
sans cause matérielle exacte établie à ce stade. Aucun firmware/calibrage modifié.

Core et Vision sont arrêtés temporairement pour libérer l'USB. Core dépasse son
délai d'arrêt systemd de 20 s et finit en état failed ; son ancien PID n'existe
plus, et `fuser /dev/ttyACM0` ne rapporte aucun propriétaire. La bouche reste un
service indépendant. L'utilisateur doit confirmer un débranchement/rebranchement
du seul câble USB Arduino, servos toujours hors tension. Aucun STATUS/STOP direct
ne doit être lancé sur un second propriétaire série. Aucun START ou neutre ne
sera renvoyé avant récupération et validation explicite des mouvements.

Correctifs locaux préparés, pas encore déployés : messages distincts
`servo_stop_unconfirmed` / `servo_neutral_unconfirmed`, y compris en cas de délai
ou perte réseau côté navigateur ; STOP est tenté avant les attentes de fermeture
audio et les écritures du marqueur. Une opération USB noyau bloquée ne peut pas
être garantie interrompue par ce changement Python. Tests ciblés : 20 réussis ;
cinq scénarios JavaScript simulés réussis, sans requête transmise au robot.
Le diagnostic matériel et la remise en service restent en attente de confirmation
du rebranchement demandé. L'alimentation servo doit rester coupée entre-temps.

### Reprise du diagnostic — 5 décembre 2026

L'utilisateur confirme la manipulation USB et signale la perte de connexion de
l'application. Vérification SSH : Core failed (arrêt précédent), Mobile et Mouth
actifs, Vision inactive ; port Arduino présent, sans propriétaire. La perte de
connexion au Brain est donc attendue tant qu'il reste arrêté.

Un essai isolé, seul propriétaire du port, est limité à STATUS puis STOP,
sans START et avec une seule tentative de connexion. Il n'obtient aucune réponse
et doit être terminé par timeout (exit 137). Le marqueur d'entretien privé reste
actif. Le rebranchement ne suffit donc pas à rétablir la liaison dans ce contrôle.
La remise en ligne est préparée avec `serial_port` vide, démarrage yeux et suivi
désactivés, pour rendre les états consultables sans commandes matérielles.
Un redémarrage propre du Pi doit être proposé séparément, servos hors tension,
avec la vision empêchée de reprendre automatiquement pendant les contrôles USB.

Remise en ligne effectuée dans la release `2f569327132c8b83a300` (archive vérifiée
SHA-256 `5ce37eed26b90e71ece90b67e6c807506a841981a889d2cbffabee6f305bdc7f`),
profil privé `pi-core-usb-recovery.json`. Ce profil garde le port série vide,
le démarrage des yeux, le suivi, les initiatives et le microphone désactivés.
Le marqueur d'entretien existant reste actif ; les mouvements et la sortie de
l'entretien nécessitant un STOP confirmé sont indisponibles. Le profil matériel
normal est conservé sans modification, pour restauration après validation USB.

Les corrections de messages et de priorité STOP sont installées. Tests PC :
350 exécutés, 340 réussis, dix ignorés ; 62 ciblés réussis sur le Raspberry et
cinq scénarios JavaScript de perte réseau validés sans requête réelle.
Contrôle HTTPS réel : trois onglets servis, état authentifié accessible, matériel
inhibé, microphone coupé, compteurs API préservés. Core/Mobile/Mouth actifs,
Vision inactive. Preuves : `v12-usb-recovery-activation.json` et
`v12-usb-recovery-smoke.json` dans l'audit. Anciennes unités préservées sous
`*-before-usb-recovery.service` ; aucun démarrage matériel lancé.

Le redémarrage du Pi est proposé à l'utilisateur et n'est pas encore autorisé.
Le candidat de condition systemd bloquant Vision, `usb-recovery-vision.conf`,
est seulement préparé dans l'audit, pas installé. En cas d'accord, installer ce
seul drop-in avec un marqueur `config/usb-recovery.active` avant de redémarrer ;
le retirer après récupération et validation, sans effacer la configuration Vision.

Le redémarrage est ensuite explicitement autorisé et effectué le 5 décembre.
Le drop-in Vision est installé ; sa condition est vérifiée fausse par
`systemd-analyze condition`. La propriété D-Bus `Conditions` de cette version
systemd s'affiche `[unprintable]` : elle ne permet pas une vérification textuelle.
Après reboot, boot_id différent, Core/Mobile/Mouth actifs, Vision inactive avec
`ConditionResult=no`, port Arduino réénuméré et sans autre propriétaire.

Essai réel isolé après reboot : bannière V0.5 vérifiée, `STATUS:STOP`,
`OK:STOP`, puis `STATUS:STOP`, exit 0. Aucun START, aucune pose et aucun mouvement
envoyés ; alimentation des servos conservée coupée selon confirmation utilisateur.
Le redémarrage a donc rétabli les échanges série dans cet essai, sans valider
encore le maintien mécanique au neutre ni la reprise du Coral.

La tentative de rétablir le profil série normal et vérifier STOP via Core est
refusée avant exécution par l'approbation automatique, qui estime que ce profil
pourrait réautoriser des mouvements. Aucun script de restauration n'a donc été
exécuté : le profil de récupération reste actif, série désactivée, entretien
verrouillé, microphone coupé. Le profil normal conserve bien START au boot et
suivi désactivés ; la commande `release` conserve le verrou d'entretien dans le
code actuel, mais son rétablissement rendrait le bouton neutre accessible à une
action confirmée de l'utilisateur. Une autorisation explicite supplémentaire est
demandée pour cette restauration et les seuls contrôles STATUS/STOP via Core.

Après l'accord « Ok on continue », le profil série normal est rétabli dans
l'unité Core, en conservant la release `2f569327132c8b83a300`. Le marqueur privé
d'entretien reste `active=true`. Contrôles réels via le seul propriétaire Core :
connexion/bannière vérifiée, STOP acquitté, phase d'entretien `released`, mode
Arduino STOP, microphone coupé, compteurs API inchangés, aucun START ni neutre
envoyé. L'ancien profil de récupération reste disponible ; sauvegarde d'unité
`core-before-usb-serial-restored.service`, preuve `v12-usb-serial-restored.json`.

Le pipeline Vision existant est ensuite repris sans autoriser les mouvements :
flux `coral-person` frais à 6,23 images/s, dix secondes supplémentaires observées,
aucune nouvelle erreur USB correspondant aux signatures de l'incident. STATUS
et STOP réussissent encore via Core avec Vision actif. Les compteurs API sont
préservés. Le marqueur temporaire de récupération USB et le seul drop-in Vision
créé pour ce diagnostic sont retirés ; la configuration Vision d'origine reste
inchangée. Preuves : `v12-usb-vision-restored.json` et
`v12-usb-recovery-final-state.json`. Core/Mobile/Mouth/Vision sont tous actifs,
adresse Wi-Fi vérifiée `192.0.2.10`, Mouth connecté, entretien encore verrouillé.

Ces contrôles confirment la reprise des communications et la coexistence
Arduino/Coral pendant l'essai, pas une stabilité de plusieurs heures ni le
maintien mécanique réel au neutre. L'essai utilisateur demandé se fait depuis
l'onglet : remise sous tension en STOP, arrêt immédiat si mouvement inattendu,
retour au neutre explicitement confirmé, observation puis STOP. Son retour
physique reste attendu ; aucun mouvement n'a été commandé par l'agent.
