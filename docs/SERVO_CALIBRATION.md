# Calibration des moteurs — première version canal 3

Cinquième onglet de Companion, sans dépendance graphique ou serveur additionnel.
Le canal vertical réparé n'a aucune calibration connue. L'interface propose une
première impulsion explicite (champ vide par défaut), des pas ±1/5/10/50 µs,
trois points minimum PWM/neutre/maximum PWM, un arrêt et un enregistrement.
Aucune autre sortie ne peut être sélectionnée dans cette première version.

## Préparer la mécanique

Première mise en position : désaccoupler le palonnier, alimentation des servos
coupée pendant toute manipulation. Un servo peut rejoindre brusquement la
première consigne : 1500 µs est une convention, jamais un neutre garanti.
Après un STOP, remonter hors tension au neutre vérifié. Pour un essai couplé,
placer le mécanisme dans cette position connue et choisir la même impulsion ;
confirmer le dégagement et garder le dispositif de coupure disponible.
Déplacer par petits pas et arrêter avant frottement ou butée. Ne jamais chercher
une limite en faisant forcer le servo. Minimum/maximum désignent l'ordre PWM,
sans supposer leur correspondance au regard haut/bas.

STOP coupe le couple et peut laisser descendre une pièce : la soutenir si besoin.
Enregistrer trois positions distinctes et des marges choisies après observation.
Le logiciel ne mesure ni position ni effort et ne certifie pas la mécanique.

## Exclusivité et arrêt

`ServoCalibration` réutilise le verrou et le marqueur persistant de ServoMaintenance,
le contrôleur série unique et les vérifications de bannière. Le début requiert
une conversation arrêtée, micro coupé et confirmation de préparation physique.
Il coupe le suivi, obtient STOP puis demande explicitement CAL3:BEGIN. Il n'envoie
jamais START. Les profils V0.3 à V0.6 restent utilisables mais sans calibration.
Seul V0.7, avec sa réponse CAPS exacte, autorise ce protocole.

Chaque pas porte un numéro strict et une session éphémère ; une répétition ou
une autre page ne peut pas réappliquer le même déplacement. La session n'est
pas publiée par GET ni conservée dans le navigateur. ±50 est une seule action
numérotée, décomposée en cinq commandes de 10 µs espacées de 120 ms ; STOP
interrompt les attentes et bloque chaque nouvelle écriture. La cible complète
est vérifiée dans l'enveloppe avant le premier pas. Une erreur ambiguë bloque
la session, tente STOP et ne rejoue pas l'intention.

La page active renouvelle le bail environ trois fois par seconde sans désactiver
les boutons. Seules les opérations manuelles bloquent temporairement leurs
contrôles ; STOP reste prioritaire. Quitter l'onglet,
masquer la page ou la fermer demande STOP ; si cette demande est perdue, le
watchdog Arduino coupe le canal 3 après deux secondes sans commande valide.
Le serveur expire la session après 1,8 s sans renouvellement acquitté, mesuré avant
l'envoi série afin de rester sous les deux secondes Arduino même avec un ACK lent.
La V0.8 autorise trente minutes ; V0.7 reste à dix minutes et la durée effective
est affichée. Aucun thread Python ne maintient les impulsions à l'insu de la page.
L'arrêt global annule aussi la calibration. Le mode entretien reste verrouillé
après STOP ; le quitter explicitement avant conversation ou suivi.

## API et données

GET `/calibration/state` : capacités, dernière consigne acquittée (pas une position
mesurée), points et profil enregistré. Aucun mouvement ou ouverture série.
POST `/calibration/control` : begin, step, keep, mark, save ou stop, chacun avec
une liste stricte de champs. Le canal est fixé à 3 ; pas de commande libre.
La passerelle HTTPS impose association, Origin et CSRF comme les autres contrôles.
L'API Core reste locale sur loopback, conformément à l'architecture existante.

Les trois points réellement marqués par le serveur sont enregistrés atomiquement
dans `servo-calibration-3.json`, privé, à côté de la mémoire SQLite. Aucune écriture
automatique des conversations, pas d'EEPROM, pas de modification des paupières
ou de la calibration horizontale. Le JSON porte `normal_motion_enabled:false`.
Enregistrer n'active pas le suivi vertical : sa conversion, ses marges et son sens
seront intégrés seulement après validation mécanique des valeurs.
Les repères partiels sont conservés séparément dans `servo-calibration-3-draft.json`
et repris après un arrêt, une nouvelle session ou un redémarrage du Brain, sans
aucune reprise de position. Un bouton permet de les effacer à l'arrêt après
confirmation, sans supprimer le profil complet enregistré.

## Mise en service

Préparer et tester le paquet, compiler V0.7 et obtenir l'accord de flashage.
Arrêter les interactions et le propriétaire du port, conserver V0.6 et son profil,
flasher le binaire vérifié puis installer un profil Eyes 0.7 avec la même course
horizontale `v06-expanded`, micro/suivi/START au démarrage désactivés.
Vérifier CAPS et STATUS:STOP sans BEGIN avant de tester l'application.
Les essais automatiques utilisent uniquement des interfaces inertes/simulées.
Ne pas activer cette calibration tant que V0.7 n'a pas été validée et installée.

## Vérifications du 5 décembre 2026

Sur PC : 377 tests exécutés, 370 réussis et 7 ignorés, avec OpenSSL existant pour
exercer HTTPS, association, Origin et CSRF. Syntaxe JavaScript vérifiée. Dans une
prévisualisation avec Arduino simulé, les cinq onglets sont visibles, les commandes
nécessitent la confirmation physique et une impulsion explicite ; un appui +5 µs
donne une seule consigne 1500 → 1505, et STOP termine la session. Affichage testé
à 390 px sans débordement horizontal. Aucun périphérique matériel utilisé.

Compilation Uno effectuée, sans téléversement : 14 940 octets flash / 863 octets
RAM statique. Binaire HEX SHA-256 :
`f15956d0d72356fe0eefbd0963be2400f192c25689a2e31746e55f54541c7b5b`.

La liaison SSH puis l'accès mobile au Raspberry ont été perdus avant transfert
réussi et avant installation. Aucun changement de firmware ou de service réel
pendant ce développement. Le robot reste sur Eyes V0.6. Les tests C++ inertes
du watchdog et les tests natifs Linux sont préparés mais restent à exécuter.
L'utilisateur a confirmé couper l'alimentation des servos pour la récupération
locale. Pas de test mécanique de calibration réalisé ni de redémarrage du Pi lancé.
