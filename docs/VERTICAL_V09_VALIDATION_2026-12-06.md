# Axe vertical V0.9 — préparation et validation du 6 décembre 2026

Les trois repères opérateur 1050 / 1480 / 1730 µs sont retrouvés dans le brouillon
du Pi. Le sens croissant vers le haut a été confirmé par l'utilisateur. À sa
demande de les utiliser, le profil de référence complet a été enregistré sans
mouvement, avec le drapeau de sauvegarde `normal_motion_enabled:false` : la
sauvegarde seule n'active pas un axe. Le profil normal est celui du firmware
versionné, jamais une reconfiguration PWM à partir du fichier modifiable.

Le candidat V0.9 et les nouvelles unités sont préparés, pas activés. Firmware
actif V0.8 conservé, ancien profil et unités de Core/Mobile sauvegardés dans
`/home/volpe/volpe-v11-audit/vertical-v09-prepared/*.service.before`.

## Tests effectués

- Suite complète Linux : 395 tests exécutés en 250,9 s, 392 réussis, 3 ignorés.
  Cela comprend les harness C++ des sources Arduino réelles, à PWM inertes,
  dont la V0.9 (limites, double axe, blink, écoute, STOP, calibration isolée).
- Suite PC : 395 tests, neuf ignorés ; une interruption de socket Windows a
  affecté un test HTTP. Les douze tests du module concerné et du suivi vertical
  ont ensuite tous réussi. Aucune protection de test abaissée pour ce résultat.
- Syntaxe JavaScript du document complet vérifiée ; états d'entretien et de
  calibration actualisés pour les six canaux. Pas de nouveau serveur ou modèle.
- Simulation pure d'une heure à 20 Hz, sans matériel, avec historique borné.
- Compilation Uno : 16 654 octets flash, 885 octets RAM statique, 1 163 octets
  restant hors pile. Binaire HEX SHA-256 :
  `4d5c4faf5f5710ca2b4c85e1a65edd9c14e990fb675fa0c86be602dc9a905296`.
- Lecture du flux réel existant pendant 20,02 s : 126 trames Coral consommées,
  aucune seconde inférence. Aucune personne détectée pendant cette fenêtre,
  donc aucune cible ni intention de suivi réel ne peut être validée par cet
  essai. Zéro accès série, zéro commande matérielle, Brain actif non modifié.
  Processus de test : 0,859 s CPU, RSS maximal 16 884 Kio ; ce n'est pas une
  mesure du futur Core intégré, ni de la latence ou de la précision mécanique.

## Paquet et installation préparés

Release `b2f43bf3c7930638d082`, archive SHA-256
`639ab28709266dc2976c468d7070fbc08c2eeff8438c22c685fdc5a245b655c3`.
Profil `pi-core-companion-v12-eyes-v09.json` : vertical configuré, sens confirmé,
25 % d'amplitude pour mise en service, ancre haute de boîte à 20 %, X inchangé,
micro/START/suivi au démarrage désactivés. Plage verticale normale 1070–1710 µs,
neutre 1480 µs ; marge additionnelle 20 µs sur chaque extrémité mesurée.
Unités analysées avec systemd-analyze ; avertissement préexistant de Plymouth
observé, aucune configuration système modifiée pour le faire disparaître.

Avant tout flash, obtenir le nouvel accord du propriétaire. Après accord :
STOP confirmé, propriétaire série arrêté, flash du seul binaire vérifié,
contrôles bannière/CAPS/STATUS/STOP sans START, puis activation du profil
correspondant. Un premier essai mécanique réduit exige ensuite des mécanismes
dégagés et une validation visuelle. Aucun flash, START ni mouvement V0.9 n'a
été lancé pendant cette préparation.

Artefacts sur le Pi : `vertical-v09-tests.log`, `vertical-v09-shadow.json`,
`vertical-v09-prepared/calibration-reference.json`. L'ancienne installation,
ses clés, données SQLite, compteurs API, bouche et pipeline de vision restent
conservés. Le script de déploiement est préparé séparément dans l'audit.

## Incident USB constaté après préparation

Le contrôle final a relevé deux abandons du pilote Coral, avec erreurs
`USB transfer error 2 / Deadline exceeded`, puis un service vision en boucle
de redémarrage. Les métadonnées affichant encore 6,23 FPS étaient anciennes :
l'âge des dernières trames dépassait 230 secondes. Ce n'est pas une mesure
de vision actuelle valide. Le noyau signale aussi plusieurs délais de transfert
du contrôleur USB `dwc_otg_hcd_urb_dequeue`. Aucune cause matérielle précise
n'est établie et aucun nouveau firmware n'a été flashé.

Le déploiement est suspendu avant flash : le script exige des services actifs
et un flux récent avant toute écriture AVR. Le profil actif V0.8 est vérifié
avec START, micro, suivi et initiatives au démarrage désactivés. Une récupération
par redémarrage propre, servos hors tension, est proposée pour accord explicite ;
puis contrôle du port Arduino et du flux Coral avant de poursuivre V0.9.
Pas de modification réseau, d'OS, de hub ou de règles USB pendant le diagnostic.

## Déploiement autorisé et réalisé

Après accord explicite, alimentation des servos coupée, le Pi a été redémarré
proprement. Le nouvel identifiant de démarrage a été vérifié. Le port stable
Arduino a répondu en V0.8 avec STOP confirmé ; trois échantillons du Coral
ont montré des trames fraîches à environ 6,23 images/s, sans réapparition des
délais USB observés précédemment pendant cette vérification.

Le binaire V0.9 ci-dessus a ensuite été flashé avec vérification de relecture.
Les réponses `CAPS`, `STATUS` et `STOP` confirment le protocole X/Y et l'arrêt.
Les unités Core/Mobile préparées et le profil V0.9 sont désormais actifs.
Les unités et le binaire V0.8 restent disponibles pour retour arrière.

La vérification HTTPS sur le Pi a confirmé l'association obligatoire, les cinq
onglets, les trois repères préservés, le profil V0.9 vérifié et la connexion
MouthEngine. Les quatre services sont actifs. À cet instant : mémoire
disponible 132 Mio, swap utilisé 43,5 Mio, température 56,9 °C, disque libre
46,7 Gio. Ce relevé ponctuel ne démontre pas une stabilité de longue durée.
Le Coral détectait une personne ; aucune commande de suivi n'a été envoyée.
Les compteurs API sont inchangés, le microphone et les initiatives désactivés.

L'entretien a été quitté avec l'action `finish`, qui confirme STOP et libère
le verrou applicatif sans START. Le suivi et le démarrage automatique des yeux
restent désactivés. Aucun essai mécanique V0.9 n'a été effectué : la remise sous
tension et un essai progressif, avec centrage initial à 1480 µs, restent à
valider avec l'opérateur. Le sens vertical est configuré d'après sa confirmation,
pas encore vérifié avec le suivi réel. Les FPS actuels de la bouche n'ont pas
été remesurés pendant cette intervention.

Preuves sur le Pi : `flash-v09-approved.log`,
`calibration-v09-protocol.json`, `calibration-v09-live-validation.json`,
`vertical-v09-maintenance-finished.json`, dans `/home/volpe/volpe-v11-audit/`.

## Essai demandé à 100 %

Après autorisation explicite de l'amplitude complète et confirmation des servos
alimentés avec mécanismes dégagés, `vertical_range_fraction` est passé à 1.0
dans le profil actif. Copie préalable `vertical-range-before-100-*.json` dans
l'audit ; configuration validée avant remplacement atomique. Core seul a été
redémarré après STOP, puis suivi explicitement lancé par l'API existante.
Pas de flash, pas de changement des calibrations, vitesses ou marges.

Sept relevés espacés de cinq secondes confirment le suivi matériel à 100 %,
sans erreur de sortie, avec métadonnées caméra âgées d'environ 0,18–0,19 s.
Les estimations verticales relevées sont 1521–1529 µs : cet essai ne valide
donc pas le parcours des deux extrémités 1070 et 1710 µs. Les positions sont
des consignes estimées, sans retour de position physique. STOP final confirmé.
Le réglage 100 % est conservé ; le suivi n'est pas activé au démarrage.
Compte rendu : `vertical-v09-range100-trial.json`. Observation du mouvement
vertical et absence de frottement à confirmer par l'utilisateur.
