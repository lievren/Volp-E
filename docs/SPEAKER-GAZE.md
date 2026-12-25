# Priorité au locuteur avec le XVF3800

Le suivi conserve sa cible visuelle par défaut. La configuration gaze.speaker_enabled vaut false tant que la géométrie réelle n’est pas validée. Pendant une écoute volontaire sur la carte Array, le Brain exige une parole confirmée par le filtre local et par [DOA_VALUE](https://wiki.seeedstudio.com/respeaker_xvf3800_python_sdk/). La lecture USB est bornée à 30 ms, sans détacher ALSA ni modifier le DSP. Aucune donnée de direction ne part au cloud.

## Alignement

Placer la carte horizontalement dans l’axe de la caméra et conserver cette orientation. Mesurer en local plusieurs positions connues de part et d’autre du centre. Associer les angles aux x bruts du Coral, avant inversion mécanique. Le paramètre gaze.speaker_front_deg représente l’angle pour x = 0,5. Ajuster gaze.speaker_scale, signé, dans la relation x = 0,5 + échelle × tan(angle − angle frontal). Refaire les mesures si la carte bouge. Refuser l’activation si deux positions distinctes produisent le même angle ou si la précision varie fortement avec la distance.

## Validation

Le processus Brain doit pouvoir ouvrir en lecture et écriture le seul périphérique USB 2886:001a pour les requêtes de contrôle entrantes. Ne pas exécuter le Brain en root. En cas d’erreur de lecture, le suivi visuel reste disponible et la prochaine lecture attend trois secondes.

Trois angles cohérents sont requis. Les indices expirent après 450 ms. Avec plusieurs personnes fiables, la plus proche de la projection doit se situer à moins de 14 % de la largeur de l’image, avec au moins 10 points d’avance sur la suivante. Le délai de changement visuel demeure applicable. La hauteur vient toujours de la personne détectée. STOP, mode manuel, interaction et sélection explicite restent prioritaires.

Vérifier les compteurs speaker_hints, speaker_errors et speaker_selections dans /gaze/state. Tester deux personnes à gauche et à droite qui parlent à tour de rôle, puis le silence, le chevauchement et l’arrêt du micro. Un seul angle ne sépare pas les voix simultanées. Pour revenir au suivi visuel seul, désactiver speaker_enabled puis relancer le Brain hors session.
