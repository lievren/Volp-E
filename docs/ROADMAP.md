# Feuille de route après audit

1. **Fiabiliser le Coral** : confirmer le défaut USB persistant, arrêt contrôlé de vision, puis intervention physique autorisée sur le seul Coral si nécessaire. Aucun reset global USB (Arduino/microphone partagent le contrôleur). Mesurer à nouveau les images fraîches et les deux axes après rétablissement.
2. **Mesurer de vrais dialogues** : dix échanges volontaires depuis l'app, silence, longue réponse, interruptions, limites de budget et réseau. Export des seules durées. Ne pas annoncer <2 s sans mesure acoustique.
3. **Valider l'extinction réelle avec le propriétaire**, mécanismes dégagés, puis vérifier les données et le redémarrage physique. Tests logiciels/faux systemctl d'abord.
4. **Brancher le ReSpeaker à une session dédiée** : identification, firmware USB sans flash automatique, canal traité, référence AEC, sortie et amplification adaptées. Puis seulement barge-in et réglage anti-écho.
5. **Optimiser à partir des p95 réels** : étude streaming texte/TTS par phrases et réutilisation HTTP avec budget partagé et annulation ; éviter un deuxième lecteur, une deuxième inférence ou une réponse obsolète. Garder le profil stable comme retour arrière.
6. **Améliorer la fixation du visage** : le centre d'une boîte de personne n'est pas la hauteur exacte du visage. Comparer ancrage de boîte et suivi existant, sans nouvelle inférence par défaut, sans toucher aux limites des six servos.
7. **Maintenance OS** : seconde microSD, copie externe privée vérifiée et essai de restauration ; nouvelle base OS/Python compatible Coral à valider hors carte actuelle. Pas de mise à niveau majeure sur l'unique SD.

Les initiatives spontanées et l'écoute permanente restent désactivées au démarrage. Le propriétaire lance les sessions. Les limites mécaniques restent celles de production tant qu'une nouvelle calibration n'a pas été autorisée.
