# Feuille de route après audit

1. **Surveiller le Coral rétabli**. Deux axes validés le 24 décembre. Vérifier sur plusieurs heures les images fraîches, les reprises systemd, le swap et la température. Éviter tout reset automatique du bus partagé.
2. **Répéter la mesure de dialogue**. Huit réponses cloud de référence, médiane de 3,325 s jusqu’au lancement du lecteur. Comparer après optimisation à charge et longueur de réponse voisines. Relever au moins dix échanges volontaires, y compris les interruptions séparément. Le premier son nécessite une mesure acoustique.
3. **Valider l'extinction réelle avec le propriétaire**, mécanismes dégagés, puis vérifier les données et le redémarrage physique. Tests logiciels/faux systemctl d'abord.
4. **Brancher le ReSpeaker à une session dédiée** : identification, firmware USB sans flash automatique, canal traité, référence AEC, sortie et amplification adaptées. Puis seulement barge-in et réglage anti-écho.
5. **Optimiser à partir des p95 réels** : étude streaming texte/TTS par phrases et réutilisation HTTP avec budget partagé et annulation ; éviter un deuxième lecteur, une deuxième inférence ou une réponse obsolète. Garder le profil stable comme retour arrière.
6. **Améliorer la fixation du visage** : le centre d'une boîte de personne n'est pas la hauteur exacte du visage. Comparer ancrage de boîte et suivi existant, sans nouvelle inférence par défaut, sans toucher aux limites des six servos.
7. **Maintenance OS** : seconde microSD, copie externe privée vérifiée et essai de restauration ; nouvelle base OS/Python compatible Coral à valider hors carte actuelle. Pas de mise à niveau majeure sur l'unique SD.

Les initiatives spontanées et l'écoute permanente restent désactivées au démarrage. Le propriétaire lance les sessions. Les limites mécaniques restent celles de production tant qu'une nouvelle calibration n'a pas été autorisée.
