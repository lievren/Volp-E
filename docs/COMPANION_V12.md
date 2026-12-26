# Volp-E Companion V1.2

> Confidentialité : adresses privées remplacées par des adresses d’exemple réservées ; ne pas les utiliser pour joindre le robot.


## Audit avant modification — 28 novembre 2026

Le Pi répond sur l'adresse réellement vérifiée 192.0.2.10, sur wlan0.
Linux 6.1 aarch64 ; Core, Mouth et Vision actifs, zéro redémarrage de service
rapporté. Le code actif est `aea4279c5055b7b4799f`. L'API 8766 est exclusivement
sur 127.0.0.1 ; aucun serveur mobile existant n'écoute sur le LAN. OpenSSL est
présent. Mémoire système utilisable 357 Mio, disponible 181 Mio ; swap 95/99 Mio,
46 Gio libres sur le stockage. Ces valeurs sont un relevé ponctuel.

Le contrôleur connecté par `/dev/serial/by-id/` annonce déjà le profil V0.5,
avec bannière vérifiée et capacité de suivi validée. Contrairement au contexte
historique V0.1, le suivi **réel** est déjà actif à 10 % d'amplitude et ne requiert
aucun firmware supplémentaire. Coral : environ 6,23 détections/s au relevé.
Mouth tourne dans son propre service existant, rotation 180° conservée.
Le micro est coupé, les initiatives désactivées, le cloud disponible et sans
requête en vol. Aucun audio, texte de conversation ou secret n'est joint au rapport.

## Architecture et limites

- Le Brain demeure le seul moteur conversationnel et seul propriétaire du port série.
- `ExplicitVoiceSession` conserve les fenêtres 30/60 s et ajoute une capture
  continue sans timer. Le VAD/segmenteur borné existant et AIProvider restent utilisés.
- Une passerelle optionnelle `volpe.mobile_gateway` protège le LAN en HTTPS,
  avec quatre workers réutilisés. Elle relaie uniquement les routes de commande
  autorisées vers l'API loopback ; elle ne charge ni clé OpenAI ni modèle IA.
- La page est servie par le Pi, sans framework, dépendance graphique ou ressource
  web externe. Le micro et le haut-parleur restent ceux du robot.
- `MemoryManager`, le contexte court, la garde d'écho, les délais par requête,
  les annulations et les réservations SQLite restent inchangés dans leur logique.
- STOP reste prioritaire. L'arrêt global interrompt la voix, coupe la capture,
  désactive les initiatives et verrouille les yeux en STOP. Seule une commande
  explicite peut réarmer les yeux ; une reconnexion de page ne le fait jamais.

### Dialogue continu et attention

Le bouton Démarrer confirme une interaction volontaire. Il n'existe aucune
connexion cloud audio permanente : seuls les segments localement admissibles
peuvent être envoyés au transcripteur. Le mode continue jusqu'à Arrêter, à l'arrêt
du Brain ou à une panne de capture ; un redémarrage ne le réactive pas.

Les états présentés sont IDLE, LISTENING, PROCESSING, SPEAKING, WAITING.
Le nombre de personnes visibles ne bloque pas la conversation. Les remarques sans question peuvent aussi recevoir une réponse.
Le contexte d'attention dure par défaut 60 secondes, renouvelées après un tour
accepté. Après une longue pause ou si une
autre conversation est signalée par un capteur fiable, les nouvelles demandes
cloud sont bloquées. La capture/VAD reste locale ; le bouton **Je parle à Volp-E**
réaffirme l'attention. Cette expiration de contexte n'est pas une durée maximale
du mode continu. Paramètre : `conversation.attention_seconds` (10–300).

Il n'existe pas encore de reconnaissance du locuteur ni de preuve acoustique
d'attention. Un interlocuteur qui parle à une autre personne pendant une fenêtre
confirmée peut encore être mal interprété : ce cas n'est pas prétendu résolu.
La présence d'une seule personne ne réarme jamais à elle seule un contexte expiré.

La voix du robot est exclue pendant la lecture et sa garde d'écho. L'interruption
par bouton est disponible ; l'interruption parlée pendant le TTS n'est pas
revendiquée. À cause du bruit réel des servos observé en V1.1, les mouvements
autonomes sont suspendus pendant l'écoute, y compris continue. Le suivi n'est
pas réarmé pendant une session vocale ; terminer l'écoute pour le reprendre.
C'est une priorité conservatrice, pas un filtre magique des bruits mécaniques.

Les plafonds actuels (0,10 USD/jour, 1 USD/mois, 0,01 USD/tentative estimée,
5 requêtes/min, 40/jour, 60 secondes d'audio transcrit/jour) sont conservés.
Le mode continu ne promet pas un temps illimité de transcription payante.
Le budget réel doit également être contrôlé côté fournisseur ; les réservations
locales sont des estimations prudentes, pas la facture.

## HTTPS, association et réseau

La passerelle écoute en IPv4 sur le port 9443, sans UPnP, port forwarding, tunnel
public ou modification Wi-Fi. Les sources non privées sont refusées. Les noms
Host autorisés et une origine HTTPS identique sont exigés. Cookies de périphérique
Secure/HttpOnly/SameSite=Strict, jeton CSRF, code temporaire à usage unique 10 min,
maximum cinq essais par minute et huit appareils associés. Les cookies durent
30 jours et survivent au redémarrage grâce à une empreinte en SQLite privée.
Déconnexion révoque l'appareil. Les secrets d'association ne sont jamais journalisés.

L'association initiale se fait depuis la télécommande PC protégée par SSH :
ouvrir **Associer un téléphone**, télécharger le certificat **public**, puis
générer un code temporaire. Le code de secours de 24 caractères, créé uniquement
sur action explicite depuis cette même page locale, permet une association après
changement d'origine/IP sans PC. Conserver ce code privé dans son gestionnaire
de mots de passe. Le remplacer invalide l'ancien code de secours, pas les appareils
déjà associés. Ne pas le confondre avec la clé API OpenAI.

L'autorité TLS privée et les clés serveur restent sous `mobile/tls/` sur le Pi.
**Installer l'autorité publique sur Android est une décision manuelle de confiance** :
le téléphone acceptera les certificats signés par cette autorité. Vérifier que le
fichier provient bien du Pi via la connexion SSH et vérifier son empreinte. Ne pas
installer de clé privée et ne pas contourner un avertissement de certificat.
Aucune autorité n'est ajoutée automatiquement à Windows ou Android.

Une vraie PWA installable requiert un contexte HTTPS reconnu par le navigateur,
avec manifeste et icônes. Le service worker cache uniquement la coque et les
icônes ; jamais les états, codes, requêtes POST, conversations ou commandes à rejouer.
Une page HTTP sur l'IP du Pi n'est pas déclarée PWA complète. Références :
[MDN installation](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable),
[MDN ServiceWorker](https://developer.mozilla.org/en-US/docs/Web/API/ServiceWorker).

Priorité : `https://volpe.local:9443`. mDNS est un moyen d'accès, pas une garantie
sur Android ni sur hotspot. La page permet de mémoriser une adresse HTTPS connue,
sans secret dans l'URL. Elle se reconnecte automatiquement à son origine après
une coupure. Si l'IP change et .local échoue, lire la vraie adresse dans la liste
des appareils du routeur / hotspot puis utiliser cette adresse. Un navigateur ne
peut pas scanner arbitrairement le réseau pour retrouver le Pi. Une ancienne
origine hors ligne ne peut pas découvrir seule une adresse multicast inaccessible.

La passerelle relève l'IPv4 privée de wlan0 toutes les 30 s et ajoute les nouvelles
adresses au certificat local avec la même autorité ; aucune configuration réseau
n'est modifiée. Il faut toujours accéder au bon Pi et éventuellement se réassocier
avec le code de secours lorsque l'origine change. Sur hotspot, le téléphone peut
être incapable de joindre son propre client Wi-Fi selon son logiciel/isolation :
ce point exige un essai réel, aucun contournement réseau n'est activé automatiquement.

## Installation reproductible

Créer un bundle allowlisté, vérifier son SHA-256 puis son manifeste avec les outils
existants ; conserver l'ancienne release, unité et configuration. Le profil V1.2
utilise les mêmes données, budget, périphériques, TTS à 160 mots/min et socket bouche.
Déclarer `mobile_pairing_directory` vers le répertoire privé `mobile/auth`.

```sh
python3 tools/pi_mobile_setup.py --directory "$HOME/volpe-embedded/mobile" --ip 192.0.2.10
# L'adresse est celle auditée ; utiliser la vraie adresse sur une autre installation.
python3 -m volpe.mobile_gateway --config "$HOME/volpe-embedded/mobile/gateway.json"
```

Le helper refuse d'écraser une installation sans `--add-ip`, ne modifie aucune
autorité système et ne lance aucun service. OpenSSL système est la seule dépendance
supplémentaire requise ; aucun paquet Python n'est ajouté. Le service systemd fourni
est un modèle : adapter les chemins à la release réelle. Premier lancement manuel,
activation au démarrage uniquement après vérifications. Consulter les journaux
avec `journalctl -u volpe-embedded-mobile` lorsque cette unité a été installée.

## Amplitude horizontale et mise en service

Les limites firmware restent 1300/1680/2200 µs, à l'intérieur des limites mécaniques
1200/1680/2320. Elles ne sont pas remplacées. Le paramètre d'amplitude limite les
consignes normalisées autour du centre. Les vitesses, fréquences et gardes de
priorité restent actives. Le canal 3 n'est jamais commandé.

| Amplitude préparée | Intervalle horizontal estimé | Validation mécanique |
| --- | --- | --- |
| 10 % | 1642–1732 µs | Déjà validée en V1.1 |
| 25 % | 1585–1810 µs | Accord et essai requis |
| 50 % | 1490–1940 µs | Accord et essai requis |
| 100 % | 1300–2200 µs | Accord et essai requis |

`range_fraction` peut réduire l'amplitude à chaud, jamais dépasser l'amplitude
approuvée du profil. L'application mobile n'expose ni calibration ni canal PWM.
Les simulations vérifient bornes, vitesse et zéro sortie physique pour les quatre
plages. Un élargissement du profil réel nécessite l'accord et les essais progressifs.

## État de validation

Suite PC : 311 tests, 304 réussis, 7 ignorés (34,840 s), dont tests TLS ignorés faute
d'OpenSSL sur ce PC. Sessions continues simulées pendant 24 h : une seule capture,
aucun timer, attention périmée sans arrêt du VAD. Authentification : codes périmés,
réutilisation, limite d'essais, persistance, révocation et rotation du secours.
Simulation du regard : quatre amplitudes, bornes et vitesse, aucun mouvement réel.

Restent à consigner après installation : tests TLS natifs Pi, authentification
du Samsung, confiance du certificat/PWA, Wi-Fi domestique, hotspot S26, séquences
vocales 30/60/continu et interruption, essai mécanique élargi après accord, mesures
CPU/RAM. Aucun succès matériel V1.2 n'est déduit des tests simulés ou des mesures V1.1.

### Installation et vérifications réelles du 28 novembre

Release active : `8d900c7a9f5cbe1c400b`, archive SHA-256
`ee2c801c0b60f3b4d4722c4765422d5f97033ecb413af7ae58f4374476c4e81a`,
manifeste vérifié. Profil `pi-core-companion-v12-safe.json` : yeux sans START au
démarrage, suivi désactivé, microphone coupé, mêmes budgets, données et TTS.
Mouth et Vision n'ont pas été redémarrés. La passerelle
`volpe-embedded-mobile.service` est lancée manuellement mais **non activée au boot**.
L'unité précédente est préservée ; le retour préparé
`core-v12-safe-rollback.service` utilise aussi un profil sans START automatique,
afin qu'un retour logiciel ne déclenche pas un mouvement non autorisé.

Sur le Pi, **26 tests ciblés réussis** en 7,367 s, dont TLS réel, chaîne CA→serveur,
ajout d'IP, authentification et mode continu simulé. Une première préparation de
certificat a échoué parce que la configuration OpenSSL système ajoutait une
extension Basic Constraints en double ; elle n'a pas été installée et son
répertoire a été préservé. Le helper utilise désormais une configuration explicite.

L'autorité publique valide a pour empreinte SHA-256 (DER) :
`c27af182ee90500518a17482ef4526d33e573be0a3762a68d0b18a94e2d53de7b`.
Elle a été transférée au Samsung par l'utilisateur ; celui-ci a ensuite confirmé
son installation dans Android via « Installer depuis stock. appar. ». L'accès
HTTPS depuis le téléphone et l'association restent à confirmer séparément.
Aucune autorité n'a été installée automatiquement sur un appareil.

HTTPS testé depuis le Pi et le PC, avec cette autorité explicitement fournie au
client et vérification TLS active : HTTP 200. Sur le service réel, état refusé sans
cookie (401), association temporaire, lecture authentifiée, commande sans CSRF
refusée (403), arrêt relayé au Brain, puis révocation du cookie de test. Réservations
API inchangées ; ni capture audio ni mouvement matériel lancés par ce contrôle.
L'Arduino a ensuite été connecté par son unique propriétaire Core, bannière V0.5
vérifiée et `STATUS:STOP`, sans START. La page PC a été rechargée et vérifiée
visuellement avec les commandes V1.2 et le panneau d'association.

Mesure Linux de 60,01 s, 31 relevés, au repos sans capture :

| Processus | Pic RSS (Kio) | Pic CPU (% d'un cœur) |
| --- | ---: | ---: |
| Core | 37 776 | 10,96 |
| Mouth | 12 564 | 24,91 |
| Vision | 13 460 | 59,73 |
| Passerelle mobile | 24 404 | 0,50 |

Minimum de mémoire disponible : 167 672 Kio, environ 164 Mio. Le swap est déjà
utilisé : les petites RSS Mouth/Vision reflètent aussi les pages déplacées et ne
représentent pas leur budget complet. Ces mesures au repos ne valident pas la
latence pendant une conversation ni une journée de mode continu. Preuves sur Pi :
`v12-auth-smoke.json`, `v12-resources-60s.json`, `v12-process-map.json` dans l'audit.

Restent réellement à faire : confiance Android, connexion et association du Samsung,
installation PWA, voix 30/60/continu et interruption via le téléphone, hotspot 5G,
suivi mécanique à amplitude élargie **après accord**, et décision sur l'autodémarrage
de la passerelle. Le déploiement V1.2 complet n'est pas déclaré terminé.

L'utilisateur a depuis confirmé l'installation du certificat, l'accès PC par
`volpe.local` et l'association réussie du téléphone sur le Wi-Fi domestique.
L'accès et l'authentification mobiles sont donc confirmés humainement ; le nom
exact utilisé par le téléphone n'est pas précisé dans ce retour. Un relevé API
ultérieur observe une session temporisée réelle (24,6 s écoulées, 5,42 s restantes),
micro ouvert, budget restant 51,6 s et yeux en STOP : le téléphone est déjà utilisé
pour un premier test. Les retours 60 s/continu/arrêt sont encore attendus.

Un test de mise en service supplémentaire a révélé un cas au redémarrage : le
driver série ne connaît pas son mode avant la connexion USB. Le réarmement explicite
est corrigé pour connecter/vérifier d'abord l'Arduino, puis envoyer START seulement
sur action de l'utilisateur si le firmware est en STOP. Le polling ne le fait pas.
35 tests ciblés simulés réussissent ; ce correctif attend la prochaine release de
mise en service, sans redémarrer le robot pendant les essais vocaux de l'utilisateur.

### Correctifs issus des essais vocaux

Le réarmement explicite corrigé est maintenant inclus dans la release active
`f9da7c6e1bfdedee7909`. Les essais utilisateur ont également révélé le délai de
lecture de 12 s et une bascule locale après erreur de protocole. Le
[rapport voix et limites](VOICE_FIX_V12.md) détaille le diagnostic, les tests et
les limites connues. Après choix explicite de l'utilisateur, le quota audio est
de **600 s/jour**, avec les mêmes plafonds monétaires et compteurs préservés.
Le délai de lecture tient compte du PCM et la voix locale est bornée à 60 s par
réponse. Essai matériel local de 28,18 s terminé sans coupure logicielle, avec
animation bouche puis IDLE ; retour auditif et nouveau test cloud attendus.
Les yeux restent en STOP, l'amplitude approuvée demeure 10 %, le service mobile
reste non activé au boot. Aucun essai mécanique élargi ni test hotspot n'est déclaré passé.

### Mise en service mécanique à 25 %

Après accord explicite, le profil `pi-core-companion-v12-gaze25.json` porte la
limite de suivi à 25 %, soit 1585–1810 µs estimés, toujours à 5 Hz maximum et
0,12 plage normalisée/s. START au boot et activation du suivi restent désactivés.
Le premier essai avec le Coral a été arrêté après 5,42 s par perte de cible,
sans erreur de protocole. Les consignes allaient de 500 à 580/1000 ; l'utilisateur
n'a pas observé de mouvement. Cet essai ne valide pas le suivi réel de caméra.

Un contrôle suivant a isolé la mécanique : le seul producteur de vision a été
temporairement arrêté, puis des coordonnées synthétiques explicitement marquées
`source=simulation` ont alimenté **le même Core/GazeTracker**, avec sortie Arduino
réelle. Pas de seconde inférence, de second propriétaire série, de PWM direct ou
de modification du firmware. Après 24,06 s, 90 commandes ont été acquittées, STOP
envoyé et le producteur réel restauré. L'utilisateur confirme **regard et paupières
en mouvement correct**. Le canal vertical n'a reçu aucune commande.
Ce contrôle valide l'actuation de cette trajectoire, pas la qualité de détection
du Coral ni toutes les bornes mécaniques. Preuves : `v12-gaze25-real.json` et
`v12-gaze25-controlled-real.json` dans l'audit du Pi.

Un défaut de libellé du bouton après STOP a aussi été corrigé : il affiche
désormais **Réarmer le suivi**, conformément à son action, au lieu d'annoncer une
désactivation alors qu'il réarmait. Release UI/Core active :
`fe3dd8dc45b5340601f1`. Le profil 25 % et les compteurs API sont conservés, les
yeux et le suivi ont été explicitement remis en STOP après redémarrage. Une
actualisation des anciennes pages est nécessaire pour charger ce nouveau libellé.

Les profils et trajectoires 50 % / 100 % sont préparés et simulés sans sortie
physique ; leur exécution réelle attend l'accord demandé. Pas d'élargissement
automatique après un simple acquittement série.

Après validation de l'accès et des échanges sur le Samsung, l'unité mobile a été
activée pour le démarrage (`systemctl is-enabled` : enabled). Cette activation
ne démarre ni capture ni servos ; les profils de mise en service gardent START
au boot désactivé. Aucun nouveau redémarrage complet du Pi n'a encore vérifié
cette activation. Le test hotspot est toujours en attente : un seul profil Wi-Fi
est visible dans le supplicant courant ; les profils NetworkManager n'ont pas pu
être lus par nmcli. Aucune conclusion sur les identifiants Samsung n'en est déduite
et aucun mot de passe Wi-Fi n'a été lu ou demandé dans le chat.

### Validation mécanique finale et sens de suivi

Les paliers contrôlés 50 % puis 100 % ont depuis été autorisés et exécutés :
24,07 s / 91 commandes acquittées, puis 24,04 s / 92 commandes acquittées.
L'utilisateur confirme les mouvements fluides sans blocage et le mécanisme
vertical immobile. Ces trajectoires utilisent des détections synthétiques avec
sortie série réelle ; elles ne constituent pas un test du détecteur.

Le suivi sur le flux Coral réel a ensuite révélé une inversion horizontale.
Seul `gaze.invert_x` a été passé à `true` dans le profil actif
`pi-core-companion-v12-gaze100-inverted.json`. Firmware, calibrations, limites,
lissage, paupières et orientation de MouthEngine restent inchangés.
Le nouvel essai réel dure 30,02 s : 186 images reçues, 103 commandes, aucune
erreur de sortie, transitions tracking/holding/returning/idle observées.
Le dernier relevé capture → intention est de 185 ms ; ce n'est ni une moyenne
ni une mesure de la latence physique des servos. L'utilisateur confirme le bon
sens, le suivi, le retour au centre et l'absence de mouvement vertical.
Preuve : `v12-live-gaze-full.json` ; l'essai inversé précédent est conservé dans
`v12-live-gaze-full-before-direction.json`.

La plage maximale autorisée reste **1300–2200 µs** autour de 1680 µs, à l'intérieur
des limites mécaniques 1200–2320 µs. Le canal 3 reste exclu. Après l'essai, yeux
et suivi sont en STOP ; le réarmement reste explicite depuis l'interface.
START au démarrage et suivi au démarrage restent désactivés dans ce profil.

L'utilisateur confirme également la phrase vocale complète et la reprise des
échanges en mode Continu après les correctifs. Le quota reste 600 s audio/jour,
sans augmentation des plafonds monétaires ni remise à zéro des compteurs.

### Préparation du test sur partage Samsung

L'audit réel identifie wpa_supplicant actif et NetworkManager non actif.
Le supplicant annonce WPA-PSK, pas SAE : WPA3 seul n'est pas validé sur cette
installation. Aucun changement de gestionnaire réseau n'est réalisé.
`tools/pi_hotspot_setup.py` prépare un profil désactivé, avec saisie masquée du
mot de passe et sauvegarde privée ; le test de basculement constitue une action
séparée qui arme d'abord un minuteur indépendant de retour au réseau domestique.
Six tests simulés passent sur PC et six sur le Python du Raspberry (0,210 s).
Ces tests n'ont ni créé de profil Wi-Fi réel ni changé de réseau. Le test 5G,
l'installation PWA et le contrôle après redémarrage restent à réaliser.

### Premier test Samsung réel — 29 novembre 2026

Après saisie locale masquée, le profil **Hotspot-Volpe / WPA2-Personal** est ajouté
désactivé, avec sauvegarde privée du réseau domestique. Le test de trois minutes
est ensuite expressément autorisé, avec minuteur systemd de retour armé avant
la sélection du réseau. Le Pi rejoint effectivement Hotspot-Volpe (premier relevé à
6,1 s), reçoit `198.51.100.20`, et son propre contrôle HTTPS vérifie la chaîne
du certificat sur cette adresse. Ce contrôle local ne prouve pas l'accès depuis
le navigateur Samsung ni le relais authentifié vers le Brain.

L'utilisateur rapporte que la page s'affiche mais que la connexion au robot
échoue ; aucun échange vocal réussi sur le partage n'est donc validé.
L'observateur finit sans erreur, micro coupé et session inactive sur les relevés.
Le minuteur demande le retour, puis une nouvelle connexion SSH sur l'adresse
domestique `192.0.2.10` réussit : Core, Mouth, Vision et Mobile sont actifs.
Preuves privées : `mobile/wifi/test.json` et `mobile/wifi/return.json` sur le Pi.
Le basculement automatique vers Hotspot-Volpe reste désactivé pendant le diagnostic.
L'adresse utilisée par le navigateur et son message précis restent à confirmer ;
un affichage depuis le cache ne suffit pas à établir que `.local` fonctionne
sur le partage Samsung. Aucun diagnostic de cause n'est encore confirmé.

L'utilisateur précise ensuite avoir utilisé `https://volpe.local:9443` depuis
l'application et Chrome, avec le même message « Connexion au robot perdue ».
Le contrôle authentifié HTTPS → Core répété après retour sur le réseau domestique
réussit (lecture d'état, protection CSRF, arrêt relayé et budget inchangé).
Un second essai de trois minutes est autorisé pour comparer un accès par adresse
IP directement dans Chrome ; son résultat ne doit pas être présumé à partir du
premier contrôle HTTPS effectué depuis le Pi lui-même.

Le second essai réel réussit depuis Chrome sur le Samsung à
`https://198.51.100.20:9443` : l'utilisateur confirme « Robot connecté » et une
conversation fonctionnelle. Les relevés du Pi confirment la session continue à
103,8 s, le service IA en ligne à 114,0 s, puis session arrêtée et microphone
coupé à 124,2 s. L'observateur termine sans erreur. Le retour automatique est
ensuite vérifié par SSH : réseau domestique connecté, Hotspot-Volpe désactivé et les
quatre services actifs. La connectivité par IP et la conversation cloud sont
donc validées sur le partage ; le nom `.local` reste non fonctionnel dans le
retour utilisateur sur ce réseau. Cette adresse IP est celle de l'essai et
peut changer : la relever dans les appareils connectés au Samsung.
L'activation permanente du profil de secours est proposée séparément après
ces vérifications ; elle n'est pas encore réalisée.

Après accord explicite, le profil Hotspot-Volpe est activé et sauvegardé le 29 novembre
2026. Vérification réelle : réseau domestique toujours connecté, priorité
domestique `0`, priorité Hotspot-Volpe `-10`, profil Hotspot-Volpe activé et empreinte de la
configuration sauvegardée conforme. Les quatre services restent actifs.
Ce réglage rend Hotspot-Volpe disponible à l'association lorsque le réseau domestique
n'est pas disponible ; il ne garantit pas un retour immédiat au réseau prioritaire
tant que le supplicant maintient une connexion existante. Aucun changement de
gestionnaire réseau, de firmware ni de démarrage audio n'a été effectué.
L'activation a passé le contrôle préalable « aucune écoute » ; au relevé suivant,
une session vocale est cependant active, Brain SPEAKING et regard INTERACTION.
Elle n'a pas été interrompue par cette opération réseau. Ne pas présenter ce
dernier relevé comme une vérification de microphone coupé. L'association de
secours après redémarrage ou disparition spontanée du Wi-Fi domestique reste
à vérifier ; les essais précédents utilisaient une sélection explicite du réseau.

### Demandes vocales longues

La release active est désormais `5c98414925a7cd7347d1`, avec le profil
`pi-core-companion-v12-long-utterance.json`. Le suivi inversé correctement, la
plage mécanique et le réseau Hotspot-Volpe restent conservés. La capture accepte
désormais jusqu'à 60 s par segment et une interaction autorisée reste valide
pendant la prise de parole et sa transcription. Les détails, preuves de tests
et procédure de retour arrière sont consignés dans [VOICE_FIX_V12.md](VOICE_FIX_V12.md).
Après installation : microphone coupé, yeux et suivi STOP, Core/Mouth/Vision/Mobile
actifs. Une prise de parole longue réelle reste à valider depuis la page actualisée.

### Réparation du lancement vocal et onglet d'état

Release active `55a5a366188cfe754e20`, même profil privé avec quotas relevés à
30 requêtes/minute et 400/jour. Un redémarrage laissant le pilote des yeux sans
connexion empêchait la préparation silencieuse du microphone. La reconnexion
est désormais faite lors du démarrage explicite d'une session, sans START si
l'Uno est en STOP ; les erreurs deviennent précises et sûres.
L'onglet **État du robot** expose les mesures disponibles des modules et du Pi
par une route authentifiée en lecture seule, sans capture ni mouvement.
Voir [COMPONENT_STATUS.md](COMPONENT_STATUS.md) pour les tests, mesures réelles
et sauvegardes. L'interface PC a été actualisée et vérifiée visuellement ; le
client Samsung doit également actualiser sa page ou rouvrir son application.

### Commandes servos pour l'entretien — 2 décembre 2026

Release active `92d2cf3f31d1ba8b3766`. Le troisième onglet **Commandes servos**
ajoute un retour confirmé au neutre calibré, le maintien sans animations, STOP
pour relâcher les impulsions et une sortie laissant les yeux arrêtés. Le verrou
d'entretien empêche la reprise du suivi et de la conversation ; il est conservé
après redémarrage du Brain. Aucun PWM direct, canal 3 ou flash firmware.
Les contrôles matériels réels ne sont pas lancés par le déploiement.
Voir [SERVO_MAINTENANCE.md](SERVO_MAINTENANCE.md) pour le fonctionnement, les
61 tests Raspberry réussis, les vérifications HTTPS et les sauvegardes.

### Récupération USB — 5 décembre 2026

Une panne de communication USB empêche les commandes de neutre/STOP ; l'arrêt
mécanique est obtenu par coupure physique confirmée, sans prétendre à un STOP
logiciel réussi. Après récupération en profil matériel inhibé et redémarrage
expressément autorisé, la liaison Arduino V0.5 et STOP sont de nouveau vérifiés.
La release active est `2f569327132c8b83a300`, profil normal
`pi-core-companion-v12-long-utterance.json`, avec mode entretien encore actif.
Les messages distinguent les commandes non confirmées ; l'envoi de STOP précède
les attentes d'arrêt audio. 350 tests PC (10 ignorés), 62 ciblés Raspberry et
cinq cas JavaScript simulés passent. Le Coral reprend à environ 6,23 images/s,
sans nouvelle erreur USB pendant le contrôle, puis STATUS/STOP restent valides.
Les quatre services sont actifs. Le maintien mécanique au neutre reste à
confirmer par l'utilisateur ; voir [SERVO_MAINTENANCE.md](SERVO_MAINTENANCE.md).
