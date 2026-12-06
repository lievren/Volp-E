# Réponses longues et limites du dialogue continu

Le 28 novembre 2026, l'utilisateur signale des réponses coupées après environ
20 secondes, puis une annonce de mode local et l'arrêt des réponses.

## Constat réel avant correction

Les journaux du Pi montrent une réponse cloud HTTP 200, puis
`audio_failed reason=TimeoutExpired` et `audio=error`. Le lecteur utilisait le
délai générique `audio_timeout=12`, y compris pour un PCM dont la durée connue
dépassait 12 secondes. Deux limites supplémentaires du chemin TTS existaient :
lecture WAV de 20 secondes maximum et enveloppe bouche limitée à 1 Mio.

Plus tard, une réponse cloud HTTP 200 a provoqué `reason=protocol`, puis une
réponse de secours locale. Il restait alors **31,16 secondes** du quota audio,
avec 16 requêtes et 0,01279567 USD réservés aujourd'hui. Ce relevé ne prouve donc
pas un épuisement du quota audio à cet instant. L'ancien journal n'enregistre pas
la catégorie exacte de protocole ; aucune cause plus précise n'est affirmée.

## Correctifs

- Le délai de lecture du PCM suit sa durée réelle plus une marge de 3 secondes,
  avec un plafond de sécurité. Le délai de synthèse et les délais API sont distincts.
- `local_tts_max_seconds=60`, configurable de 20 à 120 secondes, borne la lecture
  du WAV TTS, la taille PCM et son enveloppe. Les enregistrements locaux existants
  gardent leur limite de 20 secondes. Aucun flux ou historique audio illimité.
- L'annulation reste vérifiée toutes les 20 ms avec l'enveloppe bouche. La fin ou
  l'interruption remet le niveau à zéro et détruit les fichiers temporaires.
- Une réponse structurée explicitement incomplète à cause de `max_output_tokens`
  est refusée sans lire de JSON partiel, sans rejouer l'appel payant et sans
  mettre hors ligne le service pour les questions suivantes. Une courte annonce
  locale indique la limite de longueur. Les autres erreurs de protocole restent
  contrôlées et donnent un détail choisi dans une liste fixe, sans contenu privé.
- Les raisons de budget sont distinguées : audio quotidien, argent quotidien ou
  mensuel, nombre de requêtes et fréquence. L'application affiche la raison et
  le délai avant nouvel essai pour une pause de fréquence. La limite de cinq
  requêtes/minute est conservée ; un échange STT+texte en utilise généralement deux.

L'implémentation des réponses incomplètes suit la
[documentation officielle OpenAI](https://developers.openai.com/api/docs/guides/structured-outputs).
Le modèle, le nombre maximal de tokens par réponse et les délais API ne sont pas
augmentés. Une sortie trop longue reste une erreur contrôlée, pas un prétexte
pour envoyer une nouvelle demande payante automatiquement.

## Quota autorisé

L'utilisateur a choisi **10 minutes d'audio transcrit par jour**, soit 600 secondes.
Le profil du robot remplace uniquement `openai.audio_seconds_per_day=60` par 600.
Il conserve 0,10 USD/jour, 1 USD/mois, 0,01 USD/tentative estimée, 5 requêtes/minute
et 40 requêtes/jour. Les compteurs et réservations existants ne sont pas effacés.
Le plafond monétaire ou de requêtes peut donc être atteint avant dix minutes.

Ces durées ont des rôles distincts :

| Valeur | Rôle |
| --- | --- |
| 30 ou 60 s | Fenêtre temporisée de microphone, si choisie dans l'application |
| Continu | Microphone local jusqu'à arrêt explicite, attention conservatrice |
| 60 s par réponse | Protection de lecture TTS locale, indépendante de la capture |
| 600 s par jour | Audio utile autorisé vers la transcription cloud |

## Vérification

Les tests accélérés font durer une lecture au-delà des anciens seuils, vérifient
l'interruption à 15 secondes, l'expiration d'un lecteur bloqué et la conservation
du délai de synthèse. Un WAV TTS de 30 secondes dépassant 1 Mio est traité avec
son enveloppe complète ; un enregistrement ordinaire trop long reste refusé.
Un test natif espeak synthétise le texte de diagnostic, valide sa durée et son
enveloppe **sans diffuser de son**. Des faux fournisseurs vérifient l'absence de
rejeu payant et la reprise après une réponse tronquée. Les budgets sont testés
avec des compteurs simulés, jamais en modifiant les réservations du robot.

La commande locale exacte **Test de voix longue** produit un texte fixe de plus
de 85 mots, sans génération IA. Elle peut servir à l'essai matériel via `/chat`,
microphone coupé, avec animation bouche et retour au repos. La diffusion réelle
et un nouvel échange continu doivent encore être confirmés séparément après
déploiement ; les tests simulés ne démontrent pas à eux seuls le résultat sonore.

## Déploiement et essai matériel

Release active : `f9da7c6e1bfdedee7909`, SHA-256 du bundle
`7591ebcd61bd3d874f4df109671c995ba934813f4693b09eee121b4343408431`.
Profil distinct : `pi-core-companion-v12-voice600.json`. Les unités Core et Mobile
ont été mises à jour ; l'autorité TLS, les appareils associés, les données et les
services Mouth/Vision sont conservés. Anciennes unités dans l'audit :
`core-before-voice-fix.service` et `mobile-before-voice-fix.service`.

Validation PC finale : **323 tests, 314 réussis, 9 ignorés**, 27,567 s. Sur le Pi :
**83 tests ciblés réussis**, 11,118 s, dont espeak natif et enveloppe longue sans
diffusion. Aucun de ces tests n'a utilisé le fournisseur cloud réel.

Le déploiement vérifie que les compteurs ne changent pas : 23 requêtes aujourd'hui,
0,02050627 USD réservés aujourd'hui, 0,059067344 USD ce mois, quota restant désormais
555,5 s (auparavant 15,5 sur l'ancien quota). Les limites monétaires n'ont pas changé.
Le microphone est désactivé et `STATUS:STOP` a été vérifié après la connexion USB,
sans START ni modification de firmware.

L'essai matériel suivant réutilise le **Core existant**, son haut-parleur et
MouthEngine : commande locale `Test de voix longue`, réponse `source=local_command`,
`audio=spoken`, durée totale **28,18 s**. Le moteur a présenté SPEAKING pendant
66 relevés espacés de 0,4 s ; ouverture maximale observée 0,6301, puis IDLE avec
ouverture 0,0000409 et retour renderer frais. Le micro est resté coupé, les yeux
en STOP et le budget inchangé. Aucune génération cloud ni nouvelle instance de
renderer n'a été lancée. Preuves : `v12-voice-fix-deployment.json` et
`v12-long-voice-real.json` dans `/home/volpe/volpe-v11-audit/`.

La confirmation auditive de l'utilisateur et deux nouveaux échanges cloud en mode
Continu restent attendus. L'erreur de protocole antérieure ne peut pas être
reconstituée sans son détail : le traitement du cas documenté de limite de tokens
est testé et les futurs diagnostics sont plus précis, mais aucune cause exacte
n'est inventée pour l'ancien incident.

L'utilisateur a ensuite confirmé : **phrase locale complète et mode Continu qui
répond de nouveau**, après actualisation de l'interface du Samsung. Le résultat
sonore et la reprise des échanges sont donc confirmés humainement. Ce retour ne
remplace pas un essai de fonctionnement continu pendant plusieurs heures.
# Prises de parole longues — correctif du 29 novembre 2026

Lors d'un incident réel en mode Continu, l'état du Brain est WAITING, sans
traitement en cours ni erreur de lecture ; attention expirée, `too_long=1`,
quota audio restant 587,5 s et aucun plafond financier atteint. Le profil de
capture limite alors une prise de parole à 12 s et la jette entièrement au-delà.
Il ne s'agit donc pas d'un blocage du processus ni d'un épuisement des dix minutes.

Le correctif autorise une limite configurable jusqu'à 60 s (1 920 000 octets PCM
par segment à 16 kHz mono 16 bits), avec rejet entier et attente de silence si
la limite est dépassée. Le même plafond est appliqué à l'adaptateur STT, qui
réserve la durée réellement envoyée dans les compteurs existants. Aucune hausse
des limites financières ou quotidiennes. Le profil de déploiement utilise 60 s
et une péremption de segment de 30 s pour laisser le temps à la transcription.

Une parole confirmée, commencée avec un contexte admissible, réserve le contexte
pour cette prise de parole et sa transcription (durée bornée). Une interaction
déjà ouverte reste valide pendant cette phrase. Cela ne réactive ni une attention
expirée ni un contexte ambigu ; STOP et la génération de session restent
prioritaires. La page signale explicitement une prise de parole trop longue.

Tests PC : 334 exécutés, 325 réussis, 9 ignorés ; 82 tests ciblés audio/IA/session
réussis. Les cinq nouveaux tests couvrent une demande de 30 s franchissant les
anciens délais, le refus de réveiller une attention expirée, le rejet sans envoi
d'une fin de phrase tronquée, la libération de mémoire à la borne et la
comptabilisation STT exacte avec faux transport. L'écoute réelle a été arrêtée
pour l'installation. La nouvelle demande longue reste à valider par l'utilisateur
sur le microphone réel après déploiement.

Déploiement effectué dans la release `5c98414925a7cd7347d1`, archive vérifiée
SHA-256 `6e2c84e384aec58d96b8262669b1b5cfe90b8350ae477795049f9d388fa384a4`.
Sur le Python du Raspberry : 82 tests ciblés exécutés, 81 réussis, un ignoré.
Profil actif : `pi-core-companion-v12-long-utterance.json` ; ancien profil,
release et unités sauvegardés (`*-before-long-utterance.service` dans l'audit).
Seuls Core et Mobile ont été redémarrés. Contrôle réel après redémarrage :
quatre services actifs, HTTPS/authentification/CSRF et relais vers Core valides,
phase IDLE, microphone coupé, yeux/suivi STOP et compteurs API inchangés.
Pas de nouvelle capture ni de demande cloud réelle pour ces contrôles.
L'utilisateur doit actualiser la page et relancer le mode Continu pour le
dernier essai d'une prise de parole de 20–30 s au microphone réel.

## Limites de nombre de requêtes — 29 novembre 2026

Après demande utilisateur d'augmenter la fréquence, l'audit réel constate
`request_rate_limit` sur le texte et `daily_requests` sur la transcription :
5 requêtes/minute et les 40 requêtes/jour déjà consommées. Un échange vocal
utilise généralement une requête STT et une requête texte ; le compteur ne
représente donc pas un nombre de conversations.

Le profil actif est ajusté à **30 requêtes/minute et 400/jour**. Les plafonds
0,10 USD/jour, 1 USD/mois, 0,01 USD/tentative et 600 s audio/jour sont conservés.
Ils peuvent donc limiter l'usage avant les 400 requêtes. Les compteurs ne sont
pas remis à zéro : comparaison exacte des réservations avant/après réussie.
La session active est arrêtée proprement, puis seul Core est redémarré.
L'utilisateur doit relancer Continu ; microphone coupé au contrôle après
redémarrage. Ancien profil privé conservé dans l'audit sous
`profile-before-request-rate.json`, résultat `v12-request-rate-change.json`.
Le chargement du profil par la configuration existante est validé avant
remplacement atomique, avec restauration de l'ancien profil si le contrôle échoue.
