# Matériel et calibrations de production — 23 et 24 décembre 2026

Après rétablissement USB, le propriétaire a confirmé les deux axes et les paupières en fonctionnement. Empreinte de la source V0.14 vérifiée à nouveau. Le hub Vivanco IT-USBHUB7PWR 36661 utilise une alimentation annoncée de 5 V / 2 A. Les compteurs USB ne mesurent ni la tension ni le courant instantané par port.

Vérifiés via SSH avant toute modification. Raspberry Pi **3A+ 512 Mo**, Debian 11 ARM64, Python 3.9.2, noyau 6.1.21-v8+. Linux expose environ 357,5 Mio de RAM ; la différence n'est pas de la RAM libre à récupérer automatiquement. Hub USB alimenté, Uno, Coral et microphone USB présents. HDMI réservé à la bouche, rotation **180°** conservée.

## Source de vérité

Firmware actif : **Eyes V0.14**. Source installée dans la release `53342f197ae40acb3e3b`, empreinte SHA-256 `b5e61555b09876f9bf556fa065acdfc91937469e4c0aede6cb4eede535136c78`. Manifeste de cette release vérifié : aucun fichier altéré. Il décrit un export de travail basé sur `afc5c8d`, pas un checkout Git. Le dépôt main actuel `43542b6` contient la version publiée correspondante. Aucune calibration ni aucun firmware modifié pendant cet audit.

| Canal | Fonction | Valeurs réellement utilisées |
|---|---|---|
| 0 | Regard horizontal actif | 1100 / **1680** / 2400 µs |
| 3 | Regard vertical actif | **1070 / 1480 / 1710 µs** après marge de 20 µs sur les relevés 1050/1480/1730 |
| 1 | Paupière haute gauche | ouverture maximale 2377 µs |
| 2 | Paupière basse gauche | ouverture maximale 1135 µs |
| 4 | Paupière haute droite | ouverture maximale 624 µs |
| 5 | Paupière basse droite | ouverture maximale 2550 µs |

Les valeurs d'ouverture incluent l'extension de 250 µs validée par le propriétaire. Leur sens dépend du canal : ne pas ajouter 250 à toutes les impulsions. Les anciennes bornes MIN/MAX des paupières restent 1660/2210, 1320/1760, 810/1240, 1620/2420 ; elles ne représentent plus seules les ouvertures étendues. MARGE=0,15 ; REPOS=0,65 ; extension seulement au-delà du repos. Gains de compensation verticale : +0,20 / −0,20 / +0,20 / −0,20. Fermeture et repos préservés.

Gaze : deux axes à 100 %, inversion X/Y active, profil horizontal `v06-expanded`, bornes effectives 1100–2400 ; gain X 1,5, vitesse X 0,28 course/s, Y 0,20, filtre X 120 ms/Y 200 ms, commandes plafonnées à 10 Hz, maintien de propriété 350 ms. Les champs historiques X 1200/2320 ne remplacent pas les bornes effectives du profil.

Port stable : `/dev/serial/by-id/usb-Arduino__www.arduino.cc__0043_0353637333235161A2C3-if00`, 9600 bauds. Un seul propriétaire série : Core. Le suivi conserve la coordonnée verticale de la détection de personne ; ce n'est pas une mesure précise des yeux du visage, ni une reconnaissance d'identité.

Les six servos doivent rester opérationnels. Toute modification des limites exige une validation mécanique explicite.

## Coordination observée

Le firmware V0.14 conserve ses clignements en suivi et suspend les déplacements aléatoires du regard tant que le Brain pilote XY. Il ne démarre pas un déplacement autonome pendant un clignement. La compensation verticale des paupières est conservée. En écoute, le maintien silencieux prend le dessus pour limiter les déclenchements par les servos. En sortie de session, le suivi peut reprendre. Les commandes envoyées ne mesurent pas la position physique.

Le détecteur Coral fournit le centre de la boîte de personne, sans identifiant permanent. Une silhouette partiellement cadrée peut faire varier le point visé même si la tête reste immobile. Pour évaluer un décalage vers le visage, comparer hors commande les positions calculées à plusieurs distances avec une personne assise puis debout, y compris quand le haut de la boîte est coupé. Conserver la cible actuelle tant que cette comparaison n’est pas concluante. Éviter d’ajouter du bruit de position pour imiter des micro-mouvements pendant la fixation.
