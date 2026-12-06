# Eyes V0.8 — calibration jusqu'à trente minutes

Copie de V0.7 ; seuls la bannière et le délai maximal total de calibration changent
(600 000 → 1 800 000 ms). La coupure après 2 000 ms sans SET/KEEP reste identique.
PWM, canaux, limites mécaniques, centre, paupières, vitesses, taille des pas
série (10 µs maximum), délai entre pas (100 ms minimum), STOP et CAPs inchangés.

Les boutons ±50 de l'application utilisent cinq petits pas : aucune extension
du protocole ni saut de 50 µs côté Arduino. Sans page active, aucune prolongation
en arrière-plan. La fin du délai ne provoque jamais de reprise automatique.

La modification est vérifiée par comparaison exacte avec V0.7 et par le même
harness C++ inerte, avec trente minutes de KEEP simulés, coupure sur perte de
liaison, refus des animations en calibration et STOP. Une nouvelle autorisation
est nécessaire avant de flasher ce candidat ; conserver V0.7 pour retour arrière.
