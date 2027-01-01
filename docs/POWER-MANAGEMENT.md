# Extinction depuis l'application

Le bouton **Éteindre Volp-E** est dans Contrôle, distinct des redémarrages et du mode veille. Confirmation obligatoire avec possibilité d'annuler. HTTPS, appareil associé, cookie HttpOnly/Secure/SameSite, contrôle Origin et jeton CSRF restent obligatoires. Une requête GET ne peut pas éteindre le robot. Aucun shell ou nom d'unité arbitraire n'est accepté ; aucun droit sudo général n'est ajouté à l'application.

## Séquence

L'app envoie `POST /system/control` avec cible `shutdown` et identifiant idempotent. Le relais root existant, propriétaire de son script et de sa base d'actions, programme une unité transitoire à trois secondes. Il demande la préparation au Core par une URL loopback fixe, sans proxy ni redirection.

Le Core pose un verrou persistant lié au démarrage courant, refuse les nouveaux dialogues, coupe le micro/les initiatives, annule la voix et suspend Gaze. Il ne lance jamais START pour préparer l'arrêt. Si les yeux étaient déjà actifs et hors veille/maintenance, il demande NEUTRAL, attend au plus 3,5 secondes, puis exige l'ACK STOP. STOP reste prioritaire et annule l'attente. En cas de déconnexion ou de STOP non confirmé, l'extinction est refusée et le verrou reste conservateur.

Un checkpoint explicite sauvegarde l'historique RAM borné dans une table séparée SQLite, durée logique de 24 h par défaut (configuration `memory.shutdown_history_seconds`, 60–604800 s ; 0 désactive le checkpoint), puis la bouche affiche TIRED. Pas de sauvegarde continue des conversations. Au prochain démarrage valide, l'historique est restauré une fois et le checkpoint marqué consommé (expiration logique, contenu conservé) ; une correction/suppression de mémoire l'invalide. Les faits et les anciennes releases restent compatibles. Un checkpoint expiré est ignoré, sans purge automatique des données ; il n'est pas une archive de conversations.

Le relais arrête vision et Core (fermeture des bases), puis MouthEngine, puis appelle exclusivement `systemctl poweroff --no-block`. Délais bornés et échecs mémorisés ; aucune extinction si la préparation échoue. Le relais n'annonce pas qu'une perte réseau prouve l'arrêt. Le robot ne coupe pas physiquement son alimentation 5 V et le Pi 3A+ n'a pas de bouton de réveil logiciel depuis l'état éteint : une remise sous tension physique sera nécessaire.

## Depuis la veille · correctif v1.6.1

Les paupières restent en veille pendant la préparation. Le Brain envoie STOP sans réveil, démarrage ni recentrage. En mode SLEEP, il laisse au moins 1,5 seconde à la réponse série, sans répéter la commande. Le délai configuré pour les autres commandes reste inchangé.

Si la réponse manque, Companion indique **Extinction interrompue**. Le relais ne coupe pas Linux. Laisser le Pi alimenté, vérifier la liaison USB de l’Arduino et garder les mécanismes dégagés. Dans **Contrôle**, sélectionner **Réessayer l’extinction** et confirmer. La nouvelle demande peut rouvrir le port et vérifier le firmware. Elle demande uniquement STOP après la connexion. Les mouvements et le dialogue restent verrouillés. L’arrêt exige toujours la confirmation de l’Arduino.

Cette reprise se limite à un STOP non confirmé dans le même processus Brain. Elle ne contourne ni un marqueur illisible ni une erreur de sauvegarde. Une commande déjà traitée ne déclenche aucune répétition automatique.

## Validation et récupération

Tests avec série simulée et faux runners systemctl : confirmation, auth/CSRF, ordre, idempotence, refus STOP, redémarrage Core pendant préparation, marqueur invalide et absence de mouvement en simulation. La vraie extinction est **à valider séparément avec le propriétaire** ; l'audit ne l'exécute pas.

Si la préparation échoue, ne pas relancer des commandes de mouvement : vérifier STOP et alimentation des servos. Via SSH, inspecter le statut du relais et `poweroff-state.json` dans le dossier de mémoire sans le publier. Une récupération du verrou se fait seulement après vérification d'absence d'action d'arrêt programmée et de mise en sécurité mécanique ; conserver une copie du marqueur avant retrait contrôlé et redémarrage du Core. Un nouveau démarrage Linux invalide naturellement l'ancien verrou. Aucun bouton ne réarme automatiquement les yeux après un échec d'extinction.

Retour arrière : restaurer les drop-ins Core/mobile et le helper depuis le dossier privé de déploiement avec `sudo python3 tools/pi_audit_deploy.py --rollback /home/renaud/volpe-backups/audit-deploy-HORODATAGE`. Cette opération redémarre Core/mobile selon leurs politiques normales ; elle n'éteint pas le Pi, ne restaure pas les anciennes mémoires et ne change pas le firmware.
