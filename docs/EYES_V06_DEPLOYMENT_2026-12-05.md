# Eyes V0.6 — téléversement autorisé le 5 décembre 2026

Après confirmation explicite du propriétaire, le candidat V0.6 a été téléversé
sur l'Uno du Raspberry, avec vérification de lecture avrdude. Aucun START ni
mouvement de test n'a été envoyé. STOP a été confirmé avant arrêt du propriétaire
du port, dont la disponibilité a été vérifiée avant flashage.

Binaire Intel HEX SHA-256 :
`50b4ee2a2a8e6fd8b33645dd3f6e12a41aa843a1d4ef75d32136b9b2b15d90a9`.
Core utilise la release `ae0640229450f91676c5` et le profil privé
`pi-core-companion-v12-eyes-v06.json`. Seul Core a été redémarré ; les services
bouche, vision et mobile n'ont pas été remplacés. Le Pi n'a pas été redémarré.

Course horizontale firmware et estimation Python : 1100 / 1680 / 2400 µs,
avec conversion asymétrique. Paupières, animations, accélération et verrouillage
STOP inchangés. Le canal 3 reste exclu dans setup, animation et STOP.

Tests : compilation Uno 14 144 octets flash, 810 octets RAM statique ; 44 tests
ciblés réussis sur le Pi, dont C++ avec PCA9685 inerte. Les deux nouveaux tests
Python de protocole/bannière sont inclus. Vérification réelle après flashage :
bannière V0.6 validée, CAPS → OK:CAPS:GAZE_X_V1, STATUS → STATUS:STOP,
STOP → OK:STOP ; puis reconnexion du Brain et nouvelle confirmation STOP.

Les bornes 1100–2400 dépassent l'ancienne course mécaniquement mesurée
1200–2320 ; elles ne deviennent pas des mesures mécaniques validées par le
flashage. Aucun essai des nouvelles extrémités n'est encore réalisé.
Le suivi, le micro et START au démarrage restent désactivés après intervention.
Avant reprise, prévoir un essai observé avec amplitude réduite puis progression
et arrêt final. Vérifier aussi LOOK et IDLE, qui utilisent les nouvelles bornes.

Retour arrière conservé sur le Pi : binaire `volpe-v11-audit/eyes-v05.hex`,
release `f7a41a9adb1a9ab0322c`, profil `pi-core-companion-v12-fluid-gaze.json`,
unité précédente dans `volpe-v11-audit/eyes-v06-prepared/*.service.before`.
Un retour arrière doit restaurer ensemble firmware et profil correspondant,
avec STOP et propriétaire série arrêté ; ne pas mélanger les deux profils.

Journaux et mesures privées : `volpe-v11-audit/flash-v06-approved.log`,
`eyes-v06-before-flash.json` et `eyes-v06-after-flash.json`.
