# Eyes V0.13 — ouvertures validées et présence autonome

Flashé après accord, le 6 décembre 2026. La V0.12 est conservée pour retour arrière.
Voir [le rapport de mise en service](../../docs/EYES_V013_DEPLOYMENT.md).

Les quatre ouvertures ont été observées sans contact par le propriétaire lors
du test groupé V0.12 à +250 µs, le 6 décembre 2026 :

| Canal | Ouverture maximale intégrée, µs |
|---|---:|
| 1, supérieure gauche | 2377 |
| 2, inférieure gauche | 1135 |
| 4, supérieure droite | 624 |
| 5, inférieure droite | 2550 |

Ces valeurs sont les cibles calculées envoyées, sans capteur de position.
`valeurServoHistorique` conserve les anciens repères : fermeture et repos sont
identiques. Au-dessus du repos .65, une extension progressive atteint +250 à
l'ouverture .85, bornée par les quatre valeurs ci-dessus. Les expressions,
clignements et suivi utilisent tous cette conversion, sans refaire leur calibration.
Le regard horizontal 1100/1680/2400 et vertical 1070/1480/1710 sont inchangés.

Le gain d'accompagnement des paupières passe de ±.12 à ±.20 : les paupières
supérieures peuvent atteindre leur ouverture validée en regardant vers le haut,
les inférieures en regardant vers le bas. Le fondu lors des clignements et
l'immobilisation de LISTENING sont conservés. Le canal 3 est l'axe déjà calibré
et réactivé sur accord du propriétaire, pas un moteur de paupière.

IDLE varie neuf poses, avec amplitudes horizontales et verticales modérées et
durées variables. Clignements espacés de 2,6 à 6,8 s, observations après 2,2 à
5,8 s, retour au centre après 1,1 à 2,6 s (hors durée de transition).
TRACKING conserve les clignements mais suspend les poses autonomes.
INTERACTION et LISTENING gardent la priorité. STOP ne redémarre jamais seul.
Ces animations ne déclenchent aucune parole ni écoute.

Le protocole normal GAZE_X/GAZE_XY/CAL3 reste identique, bandeau V0.13.
Le protocole temporaire LIDCAL est retiré : ERR:CAL_DISABLED. Il ne faut pas
rajouter +250 aux nouvelles ouvertures normales.

Installation : confirmer les servos hors tension et autoriser explicitement le
flashage. Sauvegarder unité/configuration/HEX V0.12, réserver le port au flasheur,
vérifier la relecture et CAPS/STATUS/STOP. Déployer le profil Core V0.13.
Après confirmation de remise sous tension : sortir du mode maintenance et
reprendre via l'application. Conserver la possibilité STOP et le profil de retour
arrière, sans effacer les associations mobiles, mémoires ou budgets cloud.

Les tests sans matériel ne remplacent pas la vérification réelle des expressions
et des transitions au nouveau profil. Ne pas annoncer le déploiement fini avant
cette vérification et le retour au contrôle normal de l'application.
