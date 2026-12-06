# Parler à Volp-E depuis une page locale

> Confidentialité : adresses privées remplacées par des adresses d’exemple réservées ; ne pas les utiliser pour joindre le robot.


Double-cliquer sur `tools/volpe_conversation.cmd` depuis Windows. Le lanceur ouvre
une connexion SSH au Raspberry, demande son mot de passe dans une fenêtre séparée
si nécessaire, puis ouvre `http://127.0.0.1:18766/conversation`. Garder la fenêtre
SSH ouverte pendant l'utilisation. Aucun mot de passe ou clé API n'est enregistré
par le lanceur. Un raccourci `Parler à Volp-E.cmd` est aussi placé à la racine de
l'espace de travail de développement.

Le Raspberry reste autonome ; le PC ne sert que de télécommande. La page est
hébergée par le Brain existant sur 127.0.0.1:8766, sans nouveau service, navigateur
sur le robot, dépendance Python ou ouverture de port sur le réseau domestique.
Le tunnel SSH écoute uniquement sur 127.0.0.1 du PC. Aucun audio ne passe par le
navigateur : c'est le microphone USB du Raspberry qui écoute.

1. Se placer à environ 40–50 cm du micro du robot, dans un endroit calme.
2. Choisir 30 ou 60 secondes, puis cliquer sur **Démarrer la conversation**.
   Ce clic confirme que la personne s'adresse au robot et autorise l'envoi des
   segments utiles au fournisseur cloud configuré. Le VAD reste local.
3. Attendre **Tu peux parler**, poser une question puis laisser Volp-E répondre.
4. Le bouton **Arrêter l'écoute et la voix** coupe le microphone et interrompt la
   réponse. Le délai serveur coupe l'écoute même si la page ou le PC disparaît.

La page n'ouvre jamais le microphone au chargement et ne renouvelle pas les sessions.
À l'échéance, une réponse déjà engagée peut finir. Fermer la page ou la fenêtre SSH
ne promet pas une coupure immédiate : cliquer sur Arrêter pour cela ; sinon le
délai de 30/60 secondes s'applique. Les initiatives spontanées restent désactivées.
Les yeux restent calmes pendant l'écoute puis retrouvent leur arbitrage normal.

Les limites API existantes, dont 60 secondes d'audio transcrit par jour, restent
appliquées. Les réservations affichées ne sont pas une facture. Une fenêtre de
60 secondes n'assure pas que tous les segments pourront être transcrits si le
quota restant est insuffisant. La page ne montre ni clé API, ni transcription,
ni conversation mémorisée et ne persiste aucun audio.

## Connexion manuelle ou changement d'adresse

Le lanceur utilise `volpe.local` et l'utilisateur générique `volpe`. Adapter
`-Utilisateur` au compte du Pi et, après changement de réseau, `-Robot` à
l'adresse réellement connue, sans désactiver la vérification
d'identité SSH :

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/volpe_conversation.ps1 -Robot volpe.local
```

Ou ouvrir soi-même un tunnel :

```powershell
ssh -N -o HostKeyAlias=volpe.local -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -L 127.0.0.1:18766:127.0.0.1:8766 volpe@192.0.2.10
```

Puis ouvrir `http://127.0.0.1:18766/conversation`. L'identité du Raspberry doit
être connue du client SSH. En cas de changement de clé, vérifier la cause avant
de modifier `known_hosts`. Aucun certificat ou contrôle SSH n'est contourné.

## Implémentation et vérification

`volpe/conversation_ui.py` contient une page autonome, sans ressource externe.
`GET /conversation/state` agrège les métadonnées existantes, une fois par seconde
avec une seule requête en vol. En cas de perte de connexion, le bouton Démarrer
est désactivé et l'état du micro est annoncé inconnu, pas coupé à tort.
`POST /audio/session` réutilise les sessions bornées existantes ;
`POST /conversation/stop {}` interrompt la voix et ferme l'écoute, sans attendre
le verrou conversationnel. Les appels de navigateur issus d'une autre origine
sont refusés ; les clients locaux CLI/vision sans Origin sont conservés.

Les tests sans matériel couvrent le chargement sans capture, le démarrage explicite,
l'arrêt pendant une conversation, les durées interdites et le refus d'origine
étrangère. Aucun test automatique n'envoie de voix au cloud.

Validation du 24 novembre 2026 : suite PC de 294 tests, 290 réussis et 4 ignorés
(26,919 s) ; huit tests ciblés UI/session réussis sur le Pi (1,468 s). Release
déployée : `aea4279c5055b7b4799f`, archive vérifiée par SHA-256 et manifeste.
La page réelle a été ouverte par tunnel SSH et vérifiée visuellement : robot
connecté, microphone coupé, bouton Démarrer disponible, réservations affichées.
Le microphone n'a pas été ouvert pendant cette vérification ; le prochain clic
utilisateur validera le parcours vocal depuis cette nouvelle interface. Le lanceur
Windows a été vérifié syntaxiquement ; sa nouvelle fenêtre d'authentification
reste à confirmer lors de son utilisation par l'utilisateur.

Le profil cloud à 160 mots/min est conservé. Le seul service redémarré est Core ;
Mouth et Vision restent en place. L'unité précédente est conservée dans
`/home/volpe/volpe-v11-audit/core-before-conversation-ui.service`, avec sa release,
pour un retour Python sans flash ni modification des calibrations.
