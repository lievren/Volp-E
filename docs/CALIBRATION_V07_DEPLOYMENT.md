# Calibration V0.7 — déploiement du 5 décembre 2026

Installation et flashage explicitement autorisés par le propriétaire.
Core et passerelle mobile utilisent la release `3afaf114c5609f979c2c` ; profil
`pi-core-companion-v12-calibration-v07.json`. Le Pi, MouthEngine et le service
vision n'ont pas été redémarrés pour ce déploiement. Aucun nouveau service,
paquet Python ou droit système supplémentaire installé.

## Vérifications réelles

- STOP acquitté avant arrêt de Core ; port série libéré et absence d'autre
  propriétaire vérifiée avant téléversement.
- Binaire V0.7 vérifié par SHA-256, téléversement et lecture de contrôle avrdude.
- Bannière V0.7 vérifiée avec le driver réel, puis réponses exactes
  `OK:CAPS:GAZE_X_V1,CAL3_V1`, `STATUS:STOP`, `OK:STOP`.
- Reconnexion du Brain, nouvelle confirmation STOP, API HTTPS authentifiée
  disponible ; le statut de calibration non associé est refusé avec HTTP 401.
- Les cinq onglets, dont Calibration, sont servis par HTTPS. Bouton de début
  initialement désactivé, aucune première impulsion prédéfinie.
- Statut : calibration supportée mais inactive, dernière consigne nulle, zéro
  point enregistré, utilisation du canal vertical dans les animations désactivée.
- Quatre services actifs, bouche connectée avec retour de rendu récent,
  Coral 6,23 images/s. Environ 168 Mo de mémoire disponibles, swap déjà utilisé.
  Il s'agit d'un instantané et non d'un test d'endurance ou d'une mesure CPU.
- Microphone, initiatives et suivi désactivés ; aucune commande de suivi ou de
  calibration de position envoyée. Les compteurs API ont été conservés.
- Association temporaire de validation révoquée ; associations existantes conservées.

La V0.7 envoie FULL_OFF au canal 3 dans setup et STOP : c'est une coupure
d'impulsions, pas une consigne de déplacement. Aucun START, CAL3:BEGIN, SET
ou KEEP n'a été envoyé pendant la validation matérielle. Les essais des pas,
limites et watchdog ont été réalisés sur interfaces simulées/inertes : 51 tests
ciblés réussis sur le Pi avant installation, 370 réussis / 7 ignorés sur PC.

## Première utilisation et limite actuelle

Actualiser la page/PWA pour afficher l'onglet Calibration. Garder les servos
hors tension jusqu'à préparation mécanique. Le neutre du canal 3 est inconnu :
première mise en position servo désaccouplé. Le choix de l'impulsion et la
confirmation physique sont explicites, jamais déduits des valeurs horizontales.
1500 µs n'est pas déclaré sûr pour le mécanisme assemblé.

La calibration est manuelle, pas de balayage automatique. STOP coupe le couple.
Sauvegarder n'active pas le suivi vertical ; les valeurs mécaniques devront
encore être vérifiées puis intégrées à une version ultérieure. Les limites
horizontales 1100 / 1680 / 2400 µs et les paupières sont conservées.

## Audit et retour arrière

Rapport réel : `/home/volpe/volpe-v11-audit/calibration-v07-live-validation.json`.
Journal du flash : `flash-v07-approved.log` dans le même répertoire.
Script autorisé : `deploy-calibration-v07-approved.py` ; la validation réelle
est dans `validate-calibration-v07-live.py` et ne demande aucun mouvement.

V0.6 de retour arrière : `eyes-v06-candidate.hex`, SHA-256
`50b4ee2a2a8e6fd8b33645dd3f6e12a41aa843a1d4ef75d32136b9b2b15d90a9`.
Ancien profil `pi-core-companion-v12-eyes-v06.json`, ancienne release Core
`ae0640229450f91676c5`, ancienne release mobile `f7a41a9adb1a9ab0322c` conservés.
Unités précédentes dans `calibration-v07-prepared/*.service.before`.
Restaurer ensemble firmware et profil correspondants, servos hors tension,
propriétaire du port arrêté ; ne pas activer automatiquement les mouvements.
