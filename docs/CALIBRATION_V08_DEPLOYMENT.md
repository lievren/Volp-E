# Calibration V0.8 — déploiement autorisé le 5 décembre 2026

Firmware V0.8 téléversé avec lecture de vérification avrdude ; bannière du
driver, CAPS, STATUS:STOP et OK:STOP vérifiés sur l'Uno réel. Aucun START,
CAL3:BEGIN, SET ou KEEP envoyé pendant ces contrôles. Les nouvelles durées et
les pas ont été testés sur interfaces inertes/simulées avant installation.

Core/Mobile utilisent `b67a3e7f695e6d4ab564` et le profil
`pi-core-companion-v12-calibration-v08.json`. Les deux services ont été redémarrés,
sans reboot du Pi ni redémarrage de MouthEngine ou Vision. V0.7, son profil et
les anciennes unités restent disponibles dans l'audit pour retour arrière.

Vérifications HTTPS réelles : cinq onglets et boutons ±50 livrés, cache statique
version calibration-2, association exigée pour l'état de calibration, relais
système disponible. Le statut annonce 1800 secondes maximum, aucune session
active et aucune consigne de position depuis le déploiement.

Repères présents en RAM récupérés après STOP avant remplacement du processus,
enregistrés atomiquement en brouillon privé puis retrouvés après redémarrage :
neutre 1480 µs et maximum PWM 1730 µs. Pas de minimum inventé ni de profil complet
enregistré automatiquement. Ces repères ne sont pas appliqués aux animations.

Quatre services actifs, bouche reconnectée avec rendu frais, Coral environ
6,23 images/s, mémoire disponible environ 171 Mo (instantané, swap préexistant).
Compteurs API conservés ; association temporaire de test révoquée. Microphone,
initiatives et suivi désactivés ; yeux en STOP, canal vertical hors animations.

La stabilité visuelle a été vérifiée par le test JavaScript du vrai script
contre un DOM inerte ; l'appréciation sur le téléphone reste à confirmer après
actualisation de la page. Aucun essai physique de ±50 ou maintien réel de trente
minutes n'a été lancé à l'insu de l'opérateur. Le watchdog matériel reste à
deux secondes ; les limites mécaniques sont inchangées.

Audit sur le Pi : `/home/volpe/volpe-v11-audit/calibration-v08-live-validation.json`,
`flash-v08-approved.log`, `calibration-v08-preserved-marks.json`, et sauvegardes
d'unités dans `calibration-v08-prepared/*.service.before`.
Scripts : `deploy-calibration-v08-approved.py` et `validate-calibration-v08-live.py`.
