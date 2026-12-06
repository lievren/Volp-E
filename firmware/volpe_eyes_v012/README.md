# Eyes V0.12 — candidat de test groupé +250 µs

Version de test historique : flashée après accord et testée à +250 µs sur le
prototype. Les quatre ouvertures ont été validées sans contact par le propriétaire.
V0.13 les intègre au fonctionnement normal ; V0.12 reste conservée pour retour arrière.
Le propriétaire demande encore +150 : total +250 depuis l'ouverture effective
initiale, et non un déplacement numérique positif identique sur quatre moteurs.

| Canal | Référence ouverte | Cible expérimentale +250 |
|---|---:|---:|
| 1, supérieure gauche | 2127 | 2377 |
| 2, inférieure gauche | 1385 | 1135 |
| 4, supérieure droite | 874 | 624 |
| 5, inférieure droite | 2300 | 2550 |

Valeurs en µs calculées, non mesurées ni validées mécaniquement. Elles dépassent
les anciens repères, notamment 2550 pour le canal 5 ; aucune garantie d'absence
de butée. Couper l'alimentation si un moteur force. Aucune calibration normale
ou valeur EEPROM n'est modifiée. Les sources V0.11 sont conservées.

Seuls le bandeau de version et le plafond LIDCAL passent de 100 à 250.
`LIDCAL:CAPS` répond `OK:LIDCAL:BOUNDED_250_V1` : le pilote vérifie ce plafond
avant BEGIN et conserve la borne 100 pour V0.11.
Même protocole STOP/BEGIN/OPEN/KEEP/REST, pas de commande PWM libre.
Canaux 1/2/4/5 exclusivement ; axes 0/3 coupés pendant le test.
Incréments de cible ≤10 µs, intervalle ≥100 ms, progression ≤2 µs/20 ms,
bail de 2 s et durée totale de 30 s inchangés. STOP prioritaire.

Simulation : `python -m volpe.lid_diagnostic --firmware 0.12 --extra 250`.
Le diagnostic conserve sa limite de 24 s et laisse 4,7 s pour revenir au repos.
Sur matériel, sélectionner explicitement le profil 0.12, réserver la liaison
série en arrêtant Core, puis restaurer Core en STOP. Aucun lancement automatique.

Avant installation : accord explicite de flash et alimentation des servos coupée.
Après validation du protocole en STOP : confirmation de remise sous tension et
mécanismes dégagés avant l'essai demandé. Attendre l'observation de l'opérateur
avant toute utilisation permanente de ces limites.
