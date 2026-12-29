# Volp-E Companion 1.5 · Guide de la refonte

Ouvrir la même adresse HTTPS que pour la 1.4. Sur un téléphone déjà associé, actualiser la page. L’en-tête sur ordinateur indique Companion 1.5. Sur téléphone, la barre en bas donne accès à Accueil, Conversation, Mémoire et Regard. **Plus** ouvre Personnalité, Expressions et Maintenance. L’ordinateur affiche ces sept destinations dans le menu latéral.

## Au quotidien

- **Accueil** affiche la connexion, le micro, l’activité et les relevés de température, CPU, RAM disponible et fréquence de vision. Les relevés sont actualisés toutes les cinq secondes lorsque cette page ou le diagnostic est visible. Une perte de connexion invalide les mesures. Fermer la page ne coupe pas une session continue.
- **Conversation** conserve les durées 30 et 60 secondes, le mode Continu, l’interruption de la voix, la confirmation d’attention, les indications de transcription et les limites cloud. Le volume réduit le signal PCM au prochain extrait vocal. 100 % conserve le niveau de production. Le microphone et le gain matériel ne changent pas.
- **Personnalité** règle humour, curiosité et expressivité. Ce sont des consignes pour la génération du texte. Le débit agit sur la synthèse locale. Le profil Obsidienne conserve ses modulations selon la phrase. Le débit affiché est une consigne.
- **Mémoire** récupère cinq notes sur demande, sans charger l’historique des échanges. Tout appareil associé peut consulter et modifier les souvenirs partagés. Les masquer ou quitter la page retire les notes de l’écran. Une modification conserve la catégorie, la clé et la date d’expiration. Les corrections et suppressions effacent le contexte court. Les sauvegardes restent intactes. Une modification concurrente impose de relire la note.
- **Regard** règle indépendamment les deux axes. La sensibilité est un multiplicateur exprimé en pourcentage. La vitesse est une fraction de la course par seconde. L’amplitude est une fraction de la plage de suivi calibrée. Sur le châssis actuel, garder le point de visée à **35 %**. Les bornes du firmware et les calibrations ne sont pas éditables ici. Dégager la mécanique avant de valider.
- **Expressions** propose quatre aperçus graphiques illustratifs. Choisir une expression reste local au navigateur. Confirmer le dégagement mécanique puis envoyer pour solliciter le contrôleur des yeux et la bouche. Le robot doit être disponible et les yeux déjà actifs. Deux envois sont espacés d’au moins deux secondes.
- **Maintenance** regroupe diagnostic, commandes servos, calibration et contrôle des services, redémarrage et extinction. Les boutons de veille et d’arrêt prioritaire restent disponibles dans chaque vue. Si la liaison est perdue, un arrêt logiciel ne peut pas être garanti.

Le volume peut être réglé pendant une session. Pour les autres modifications, arrêter la conversation, sortir de veille et terminer toute maintenance. Les sessions lancées manuellement utilisent les mêmes services cloud et plafonds que précédemment.

## Installation et retour arrière

Installer les versions correspondantes du Brain et de la passerelle mobile ensemble. Conserver la configuration et les répertoires d’association existants. Aucun changement de firmware, de modèle Coral ou de rotation HDMI. Les préférences sont enregistrées par remplacement atomique dans un fichier privé portant le nom de la base SQLite suivi de `.companion.json`. Seules les clés enregistrées remplacent les paramètres de démarrage.

Le nouveau point d’entrée POST `/companion/preferences` utilise la session HTTPS et la protection CSRF existantes. Le service local du Brain est réservé à la boucle locale de confiance. Les réponses ne sont pas mises en cache. L’application ne doit pas être exposée à Internet.

Pour revenir à 1.4, restaurer les deux services précédents et actualiser la page. La 1.4 ignore le fichier des préférences. Conserver la base courante sauf restauration volontaire des souvenirs. Pour réinitialiser les réglages 1.5, mettre le fichier des préférences de côté pendant l’arrêt du Brain.

## Recette sur le robot

1. Vérifier les mesures sur Accueil et les comparer à Maintenance. Vérifier l’accès depuis le téléphone associé.
2. Modifier un réglage, recharger la page et vérifier sa persistance. Restaurer sa valeur initiale.
3. Utiliser une note de test pour vérifier la correction puis la suppression.
4. Mécanismes dégagés, vérifier une expression, le retour au suivi et la veille. Tester l’arrêt prioritaire et le réarmement.
5. Lancer une session courte, vérifier l’animation du micro et la voix, puis arrêter explicitement l’écoute.

## Vérifier une transcription

Écoute arrêtée, ouvrir **Mémoire → Préparer le diagnostic**. Lancer ensuite une conversation avec des phrases fictives. Arrêter l’écoute et revenir dans Mémoire pour **Lire les transcriptions** sous 90 secondes, sans actualiser la page.

Le diagnostic affiche au plus trois phrases traitées, limitées à 240 caractères chacune. La mention « memory » indique un traitement par le module de mémoire, y compris un refus ou une demande de précision. Pour vérifier l’écriture, utiliser **Afficher les souvenirs**. La copie du diagnostic en mémoire vive disparaît à la lecture ou à expiration. Les règles habituelles de transcription cloud et de conservation des souvenirs confirmés restent applicables.
