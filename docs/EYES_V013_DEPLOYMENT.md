# Eyes V0.13 — mise en service du 6 décembre 2026

Le propriétaire a validé visuellement les quatre ouvertures du test V0.12
à +250 µs, sans contact : canaux 1/2/4/5 à 2377/1135/624/2550 µs.
Après accord de flash et confirmation des servos hors tension, V0.13 a été
téléversée avec relecture avrdude. CAPS, STATUS:STOP et STOP ont été confirmés.

## Changement installé

La conversion des paupières garde les anciens points de fermeture et de repos.
Elle étend progressivement l'ouverture au-dessus du repos jusqu'aux valeurs
validées. Un même calcul sert aux expressions, clignements et suivi. Le gain
d'accompagnement vertical passe de ±.12 à ±.20, dans cette enveloppe.
Le protocole temporaire LIDCAL est désactivé sur V0.13 pour empêcher une
nouvelle extension expérimentale au-delà de ces ouvertures.

IDLE varie neuf poses et leurs durées. Le suivi suspend ces regards autonomes
et conserve les clignements. LISTENING reste immobile après sa transition.
Après perte de liaison de suivi, une pause laisse les axes se recentrer avant
les nouvelles poses. Les bornes X/Y, le port USB stable et les priorités
STOP/maintenance/interaction ne changent pas. Aucun nouveau service ajouté.

## Vérifications réalisées

- PC : 428 tests, 407 réussis, 21 ignorés, 37,968 s. Les tests C++ ignorés sur
  ce poste sont complétés par les tests ciblés Linux ci-dessous ; pas de suite
  complète Linux annoncée.
- Pi : 12 tests ciblés réussis en 20,805 s, dont compilation de la source réelle
  contre des PWM inertes : deux heures simulées, neuf poses, limites, points de
  fermeture/repos inchangés, suivi, clignement, LISTENING, calibration et STOP.
- Uno : 18 612 octets flash, 939 octets de RAM statique, 1 109 disponibles hors
  pile. HEX SHA-256 :
  `78bf2bf06aef95dc981a81145e33cf04c4791c3740312fbaca3760fdde8657df`.
- Après remise sous tension confirmée : expressions NEUTRAL/SURPRISED/HAPPY/
  CURIOUS/TIRED, BLINK, LISTENING, suivi XY et IDLE ont reçu leurs ACK réels.
  STOP final confirmé et Core restauré avant reprise normale.
- Sortie du mode maintenance, reprise du suivi par le Core, pas de second
  propriétaire série. Sur vingt secondes de surveillance réelle : une personne
  détectée, 88 commandes physiques comptabilisées à la dernière mesure, aucune
  erreur du suivi, vision environ 6,23 images/s, bouche fraîche.
- Mesure ponctuelle : environ 182 Mo disponibles et CPU global 22,9 %.
  Les quatre services sont actifs ; HTTPS vérifié avec la CA locale, réponse
  200, interface servos et composants présente. L'association mobile conservée.

Une vérification ultérieure a détecté une temporisation série après plusieurs
centaines de commandes. Les journaux noyau signalent simultanément des délais
du contrôleur USB `dwc_otg_hcd_urb_dequeue`. La corrélation ne prouve pas à elle
seule l'origine électrique de l'incident. Le pilote a fermé la liaison et le
suivi a attendu une reprise explicite. STOP, reconnexion et STOP ont été
confirmés, puis une seule reprise du suivi a été demandée, sans flashage ou
modification du système USB. Une surveillance supplémentaire avec Coral actif
est consignée dans le reçu privé `v013-usb-recovery-monitor.json` : deux minutes
terminées sans nouvelle erreur série, suivi actif, 902 commandes cumulées,
environ 190,8 Mo disponibles et vision à 6,23 images/s à la dernière mesure.
Cet incident ne doit pas être présenté comme une stabilité longue durée validée.

Les ACK ne mesurent ni la position réelle ni un effort mécanique. Après la
remise en service, le propriétaire a confirmé que l'application, Volp-E et tous
ses mécanismes fonctionnent correctement. Cette validation visuelle complète
les essais logiciels et série ; elle n'est pas une mesure instrumentée d'effort.
Aucun nouveau test de conversation cloud ni reboot matériel n'a été effectué
dans cette étape. V0.13 devient la référence fonctionnelle du prototype.

## Utilisation normale

Actualiser l'application habituelle : https://volpe.local:9443 sur le Wi-Fi
domestique. Le suivi réel est actif et les poses autonomes reprennent sans cible.
Le contrôle servos et l'arrêt de l'application restent disponibles ; le mode
maintenance est terminé. Le microphone et les initiatives spontanées sont
désactivés. Une session vocale se lance explicitement depuis l'application.

`eyes_start_on_boot=true` et `gaze.enabled=true` sont enregistrés dans le profil
normal V0.13. Un verrou de maintenance persistant empêche toujours le START au
démarrage. Les paramètres réseau, budgets cloud, associations, mémoire SQLite,
audio et rotation 180° de MouthEngine sont conservés.

## Sauvegarde et retour arrière

Sur le Pi, sauvegarde privée `volpe-backups/pre-v013-20261206-040217` : unité et
configuration précédentes, HEX V0.12 et V0.13. Configuration avant remise en
service : `volpe-v11-audit/normal-v013-before-activation-20261206-040644.json`.
La sauvegarde complète privée pré-V0.10 reste conservée, sans suppression.

En cas de problème mécanique, couper l'alimentation des servos. Utiliser STOP
ou la libération des servos dans l'application et garder la maintenance active.
Une restauration de firmware nécessite à nouveau un accord explicite et les
servos hors tension ; restaurer ensemble HEX V0.12, configuration et unité
Core correspondantes. Ne pas simplement sélectionner un ancien profil Python
avec un firmware différent. Les journaux et reçus JSON privés restent dans
`volpe-v11-audit`, hors dépôt et sans exporter les clés.

La release déployée `862ba6c893fff5749b2d` est conservée immuable. La présente
documentation a été mise à jour après la validation et ne remplace pas ses fichiers.
