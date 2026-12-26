# Cloud et session vocale explicite

Le premier appel texte réel a été autorisé puis validé avec `source=cloud` le
24 novembre 2026. Le profil cloud actif garde le microphone et les initiatives
désactivés ; la présence caméra seule n'autorise jamais la transcription.

Pour valider la parole sans écoute permanente, le Brain expose une session
explicite de **1 à 60 secondes** sur son API locale existante. L'opérateur doit
confirmer que la conversation s'adresse au robot et informer les participants de la transcription cloud.
Cette déclaration est une autorisation de test, pas une observation de la caméra
ni une reconnaissance d'identité.

```sh
# Après accord explicite pour la capture et la transcription cloud :
curl -H 'Content-Type: application/json' \
  -d '{"seconds":30,"attention_confirmed":true}' \
  http://127.0.0.1:8766/audio/session

# État, sans contenu de conversation :
curl http://127.0.0.1:8766/audio/session

# Fermer immédiatement la session et désactiver son microphone :
curl -H 'Content-Type: application/json' -d '{"enabled":false}' \
  http://127.0.0.1:8766/audio/session
```

Le VAD reste local. Seuls les segments utiles et encore valides passent au
transcripteur. L'invitation explicite ouvre le contexte conversationnel sans
imposer un mot d'activation. La propre voix est supprimée de la capture traitée
par la garde d'écho existante. Le TTS demeure local pour cette première étape.

Le premier essai réel a révélé que les moteurs déclenchaient le VAD. La session
prépare donc désormais une pose LISTENING et laisse finir sa transition avant
d'ouvrir le microphone. Les mouvements autonomes du regard et les clignements
sont **temporairement suspendus pendant cette écoute**, puis relâchés via
l'arbitrage normal du GazeTracker, même sans cible visible. STOP reste prioritaire.
Cela utilise les intentions V0.5 existantes ; aucun firmware ou calibrage changé.

L'affichage LISTENING et l'annulation d'une transcription précédente attendent
maintenant la confirmation minimale de parole, pas une seule frame VAD positive.
Cette confirmation réduit les bruits courts ; elle ne prétend pas identifier à
elle seule une voix humaine.

Validation locale du 24 novembre 2026 : un premier essai a eu zéro déclenchement
pendant le silence, mais n'a pas détecté la phrase annoncée à 40–50 cm. Un contrôle
du signal à environ 20 cm a ensuite confirmé une capture exploitable, sans
écrêtage, et une activité VAD. Enfin, une session du Brain de 45 secondes, annoncée
après ouverture effective du microphone, a confirmé sept prises de parole et
plusieurs transitions IDLE/LISTENING. Les yeux sont restés en mode INTERACTION
pendant la capture ; aucun transcripteur n'était configuré dans ce profil local.
À la fin : microphone coupé, aucun segment en mémoire, aucun worker d'écoute,
profil cloud restauré et réservations API inchangées. Ces observations valident
ce test rapproché.

Le contrôle suivant à la distance habituelle annoncée de 40–50 cm a détecté cinq
prises de parole en 45 secondes, avec cinq cycles LISTENING/IDLE observés.
Le microphone s'est arrêté automatiquement, les tampons et workers ont été
libérés, le profil cloud a été restauré et les réservations sont restées
inchangées. Preuve sur le Pi : `local-distance-voice-check.json` dans le
répertoire d'audit. Une conversation vocale cloud complète reste à valider ;
ces deux tests locaux ne prouvent pas une immunité générale au bruit ambiant.

Un nouvel essai cloud de 30 secondes, explicitement autorisé après ces contrôles,
a ensuite confirmé le parcours matériel/logiciel : trois transcriptions HTTP 200
(dont une vide), deux réponses Responses HTTP 200, sortie audio active et séquence
IDLE/LISTENING/THINKING/SPEAKING/IDLE observée deux fois. Le compteur d'acceptation
finale vaut un : il ne faut pas l'assimiler au nombre de réponses effectivement
produites, notamment lorsqu'une réponse termine après fermeture de la session.
À la sortie, microphone désactivé, zéro worker, zéro octet tamponné, yeux TRACKING
et trois services actifs. Les réservations cumulées passent de 0,002153867 à
0,006290468 USD (11 requêtes comptabilisées). Preuve :
`cloud-quiet-voice-check.json` dans l'audit du Pi. L'audibilité, la pertinence des
réponses et l'origine de la deuxième prise de parole nécessitent le retour de
l'utilisateur ; aucune immunité à la propre voix n'est déduite de ce seul essai.

Retour utilisateur : les deux questions ont été posées volontairement, comprises
et suivies de réponses rapides et cohérentes. Le second tour n'était donc pas une
réaction inexpliquée à la propre voix. Le parcours vocal de cet essai est confirmé
par l'utilisateur ; l'écoute permanente et les initiatives restent désactivées.

Le débit local espeak est configurable par `local_tts_rate` (100–250 mots/min,
défaut 175 pour préserver le comportement existant). Le profil du robot vise
160 mots/min, appliqué sur le Pi après la remarque utilisateur « voix un tout
petit peu trop rapide ».
Ce paramètre ne change ni le gain audio ni le débit d'un futur TTS cloud. La bouche
continue à utiliser les niveaux du PCM réellement synthétisé, sans minuterie fixe.

Déploiement du réglage : release `252e50a3b44a4a460470`, profil privé
`pi-core-v11-cloud-rate160.json`. Une phrase fixe générée sans diffusion sur le Pi
dure 2,711 s à 175 et 3,023 s à 160. L'appréciation auditive du nouveau débit reste
à confirmer lors d'un prochain échange explicitement autorisé. Le profil antérieur
et l'unité `core-before-rate160.service` sont conservés dans l'audit pour retour
arrière ; seule l'unité Core a été redémarrée, sans activer le microphone.

À échéance, le contexte est révoqué **avant** l'arrêt de capture et l'invalidation
des transcriptions en attente. Un texte déjà transmis à l'API ne peut pas être
rappelé. Une réponse à une question déjà acceptée peut finir après la fermeture
du microphone. `/chat/interrupt` reste disponible pour arrêter également la voix.

Une seule session peut posséder le microphone. Une écoute déjà active n'est pas
remplacée ; une deuxième session et les requêtes non confirmées sont refusées.
Un ancien timer ne peut pas couper une nouvelle session. Aucune donnée de session
n'est persistée et aucun nouveau serveur ou processus n'est ajouté. L'arrêt du
Brain annule aussi la session.

Cela ne remplace pas un futur système d'attention fiable pour le fonctionnement
permanent. Aucun changement n'est fait à `microphone_enabled=false` au démarrage.
Les plafonds locaux de réservations et de durée audio restent appliqués par
AIProvider ; ils ne remplacent pas les limites du compte API.
