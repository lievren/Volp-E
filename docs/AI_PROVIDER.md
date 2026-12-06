# AIProvider — conversation distante, budgets et intentions

Version du 15 novembre 2026. La voie texte fonctionne avec un adaptateur natif
OpenAI, sans PC Brain. Des interfaces audio optionnelles la complètent. Aucun
appel payant n'a été effectué pour développer ou tester cette version.

## Architecture et API Python

```text
Brain Core / historique local borné
         |
ProviderRouter ----> réponses locales si indisponibilité
         |
AIProvider / AsyncAIProvider
    |                 |                  |
respond(messages)  transcribe(segment)  synthesize(text)
    |                 |                  |
Responses HTTPS   fichier WAV en RAM   Realtime WebSocket
    |
AIReply(text, expression facultative)
    |
BehaviorEngine --> EyesController déjà actif
```

L'interface native est asynchrone et indépendante des noms de modèle :

```python
reply = await provider.respond(messages, cancelled=cancel_event)
text = await provider.transcribe(segment, cancelled=cancel_event)
clip = await provider.synthesize(text, cancelled=cancel_event)
```

Résultats : `AIReply` (texte, intention et compteurs de tokens), transcription
texte et `SpeechAudio` (PCM mono 24 kHz, 16 bits). Les erreurs communes sont
`ProviderUnavailable`, `ProviderProtocolError`, `BudgetExceeded`, `TurnCancelled`.
Un autre fournisseur peut implémenter ces mêmes ports. L'ancien adaptateur de
passerelle HTTP générique reste disponible pour les installations existantes.

`reply()`, `transcribe_segment()` et `synthesize_sync()` sont des ponts synchrones
pour les workers actuels du robot ; ne pas les appeler directement depuis une
boucle asyncio. Utiliser alors les méthodes `await` ou `await core.chat_async()`.
Il y a au plus deux opérations natives simultanées, sans file interne illimitée.
Les écritures du budget sont déportées hors de la boucle asyncio.

## Étape 1 : conversation texte

L'adaptateur appelle **Responses** avec un schéma structuré contenant seulement
`text` et `expression`, `store=false`, sortie non streamée, limite de tokens et
niveau de raisonnement `none`. Le modèle configuré est `gpt-6-luna`, dont la
documentation actuelle indique la prise en charge de Responses, des sorties
structurées et de ce réglage de raisonnement.
[Responses](https://developers.openai.com/api/reference/resources/responses/methods/create),
[modèle](https://developers.openai.com/api/docs/models/gpt-6-luna),
[sorties structurées](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses).

La personnalité de `ai_personality.py` définit un compagnon français curieux,
intelligent, expressif, chaleureux et légèrement espiègle. Réponses généralement
en une à trois phrases, humour et questions de suivi possibles sans automatisme,
désaccord respectueux autorisé, pas d'approbation systématique ni de formules
d'assistant récitées. Les faits physiques simples restent résolus par les règles
locales existantes avant de consulter l'IA.

Le contexte comprend l'historique RAM, les souvenirs autorisés et l'état capteur
récent. L'utilisateur et le robot restent distincts. Quand le plafond d'entrée
est dépassé, les éléments anciens sont retirés, en conservant le premier message
de personnalité, le contexte actuel et le dernier message utilisateur. Un bloc
de souvenirs trop volumineux peut donc être omis ; cette version ne fait pas de
recherche vectorielle. L'historique reste borné par `history_turns`.

La réponse doit être complète et valide ; les refus, sorties tronquées, intentions
inconnues ou corps HTTP dépassant 64 Kio sont rejetés. Les résultats partiels ne
sont ni prononcés ni envoyés aux yeux. Le texte complet est attendu avant remise
au Brain : l'asynchronisme n'implique pas ici un affichage token par token.

### Essai gratuit avec le faux fournisseur

```bash
python3 -m volpe.ai_diagnostic --fake --text Bonjour
python3 -m volpe.ai_diagnostic --fake --interactive
```

Le faux fournisseur est déterministe : ce n'est pas une IA locale et il ne
produit pas de vraie voix. Ce diagnostic désactive micro, audio cloud et yeux.
Il ne demande pas de clé et utilise l'historique RAM pendant sa session.

### Activation réelle OpenAI

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-ai.txt
.venv/bin/python -m volpe.ai_diagnostic --openai --interactive
```

Le dernier appel est **réel et potentiellement facturé** si la clé est configurée.
La disponibilité des modèles dépend du compte. Sans clé, le robot revient au
mode local sans requête ni réservation. Si le résultat indique `source=offline`,
il ne s'agit pas d'une réponse du modèle distant. La configuration livrée garde
`ai_provider=auto` : elle utilise l'ancienne passerelle si une URL existe, sinon
reste locale. Mettre explicitement `ai_provider=openai` pour le service embarqué.

La configuration du service est dans `/etc/volpe/pi-core.json`. Sa clé doit être
fournie par l'environnement **hors dépôt**, par exemple dans
`/etc/volpe/core.env`, fichier root de mode 600 lu par l'unité existante :

```text
OPENAI_API_KEY=<clé privée configurée localement>
```

Ce fichier n'est pas livré et ne doit pas être copié dans Git, une capture de
terminal ou le chat. Aucun chargeur dotenv implicite n'est ajouté. `key_env`
contient le nom de variable, jamais la clé. Le transport natif utilise les hôtes
OpenAI fixes, TLS, sans redirection ni proxy hérité de l'environnement. Aucun
secret ni corps HTTP n'apparaît dans les logs du module.

Un abonnement ChatGPT n'est pas considéré comme un accès API gratuit. Il faut
un projet API avec une clé et une capacité de facturation ou des crédits
effectivement disponibles. Des avantages de crédits peuvent exister pour des
offres éligibles et nécessitent une activation ; le programme ne présume ni
l'éligibilité ni leur présence.
[Crédits API des abonnés ChatGPT](https://developers.openai.com/api/docs/guides/chatgpt-api-credits).

## Configuration et maîtrise de la consommation

Exemple partiel à fusionner avec les autres champs du JSON existant :

```json
{
  "ai_provider": "openai",
  "ai_budget_path": null,
  "openai": {
    "key_env": "OPENAI_API_KEY",
    "text_model": "gpt-6-luna",
    "request_timeout": 10,
    "retry_attempts": 2,
    "max_input_bytes": 24000,
    "max_output_tokens": 256,
    "stt_enabled": false,
    "tts_enabled": false,
    "expressions_enabled": false,
    "per_request_usd": 0.05,
    "daily_usd": 0.5,
    "monthly_usd": 5,
    "requests_per_minute": 10,
    "requests_per_day": 200,
    "input_tokens_per_day": 1000000,
    "output_tokens_per_day": 50000,
    "audio_seconds_per_day": 300
  }
}
```

`ai_budget_path=null` place `ai-usage.sqlite3` à côté de la mémoire du Brain.
Cela fonctionne aussi dans `/var/lib/volpe-core` avec l'unité systemd existante.
Un autre chemin peut être fourni ; s'il est relatif, il est résolu par rapport
au JSON. Le répertoire de données reste ignoré par Git.

Le registre SQLite conserve uniquement dates UTC et compteurs numériques, sans
messages, transcriptions, clés ou audio. Une transaction atomique réserve un
coût conservateur **avant chaque tentative**, y compris les nouvelles tentatives
après erreur. Les contrôles journalier, mensuel, débit/minute, tokens et durée
audio survivent aux redémarrages et sont partagés entre instances utilisant le
même fichier. Au plus environ 400 lignes journalières sont conservées.

Le plafond `audio_seconds_per_day` cumule les durées STT et une réservation
maximale de 20 secondes par synthèse distante. Une erreur réseau, interruption,
authentification refusée ou résultat invalide ne rembourse pas la réservation :
une réponse perdue ne permet pas de connaître le coût réellement engagé.

Tarifs d'**estimation locale**, volontairement majorés dans l'exemple :

| Réglage | Valeur livrée |
|---|---:|
| `text_input_usd_per_million` | 0,20 USD / million de tokens |
| `text_output_usd_per_million` | 1,00 USD / million de tokens |
| `transcription_usd_per_minute` | 0,01 USD / minute |
| `speech_input_usd_per_million` | 1,20 USD / million de tokens |
| `speech_output_usd_per_million` | 40,00 USD / million de tokens |

Ce ne sont pas des tarifs actualisés automatiquement ni une facture. Les
réservations texte utilisent une borne par octets UTF-8 plus marge de protocole,
et la sortie maximale autorisée. Si l'usage tokens renvoyé dépasse la réservation,
le registre bloque les appels suivants jusqu'à une revue manuelle. Le coût du
tour déjà exécuté ne peut pas être annulé.

Ces limites locales **ne garantissent pas un plafond de facture OpenAI** : elles
dépendent de tarifs correctement renseignés, ne couvrent pas d'autres logiciels
utilisant la clé et ne voient pas les taxes ou conversions de devise. Vérifier
les tarifs et limites du projet avant activation ou changement de modèle. Ne pas
effacer le registre pour contourner un budget atteint ; traiter un blocage de
revue avec le service arrêté et une sauvegarde du registre.
[Tarification officielle](https://developers.openai.com/api/docs/pricing).

```bash
curl http://127.0.0.1:8766/ai/usage
```

Le résultat indique requêtes du jour, réservations USD du jour et du mois, et
éventuel blocage. Les réservations ne sont pas présentées comme un coût facturé.
Un budget atteint revient au dialogue local ; aucune demande n'est mise en file
pour être exécutée au prochain mois.

## Délais, erreurs et reconnexion

Le délai texte/STT par défaut est **10 secondes au total**, nouvelles tentatives
et pauses comprises. Seul un refus HTTP 429 peut être retenté, au maximum deux
tentatives par défaut (configurable entre 1 et 3). Les ruptures réseau et erreurs
serveur ambiguës ne provoquent aucun rejeu de POST.
`Retry-After` numérique est pris en compte avec une attente bornée. Les refus
d'authentification ou les erreurs de protocole ne sont pas retentés.

Chaque requête HTTPS utilise une connexion contrôlée et libérée. OfflineController
gère désormais les circuits texte/STT/TTS et un unique worker de vérification
de métadonnées OpenAI. Après échec, ProviderRouter revient au mode local puis
applique un délai progressif à partir de `cloud_retry_seconds`. Voir le
[guide mémoire et hors ligne](MEMORY_OFFLINE.md) pour les états, l'annulation et
la vérification sans contenu de conversation. La synthèse WebSocket ouvre une session à la demande et la ferme après
chaque résultat ; elle n'est pas rejouée automatiquement si l'exécution est
incertaine. Une nouvelle demande pourra ouvrir une nouvelle session.

Les délais de fermeture des transports s'ajoutent à la libération des ressources.
Configurer `TimeoutStopSec` systemd pour couvrir les délais personnalisés et les
callbacks audio ; aucune opération n'est supposée récupérable par un redémarrage
en boucle. Les erreurs sont journalisées par catégorie, sans contenu privé.

## Interruptions et reprise

```python
result = await core.chat_async("Tu as une idée pour mon robot ?")

# Depuis un autre handler/tâche, pendant un échange :
core.interrupt()
```

Annuler la tâche `chat_async` déclenche aussi l'interruption. Une seule
conversation du Brain est active ; les autres appels reçoivent `BusyError`.
La tâche annulée attend brièvement la libération du worker. Un adaptateur legacy
non coopératif peut rester occupé jusqu'à son timeout, sans autoriser un second
tour concurrent.

```bash
curl -H 'Content-Type: application/json' -d '{}' \
  http://127.0.0.1:8766/chat/interrupt
```

Une réponse interrompue n'est pas ajoutée comme échange terminé à la mémoire,
et une génération annulée ne produit pas d'intention tardive. Le prochain tour
repart des échanges déjà terminés, sans nouvelle dépendance au PC ni session
distante à restaurer. L'utilisateur peut demander explicitement de recommencer.
Une expression déjà envoyée ou des mots déjà entendus ne peuvent pas être
« désenvoyés » ; les commandes explicites de mémorisation déjà enregistrées ne
sont pas annulées rétroactivement.

L'interruption ferme l'échange réseau, invalide le résultat et arrête la sortie
audio. Realtime reçoit une annulation serveur au mieux avant fermeture. La
fermeture d'une requête HTTPS ne garantit pas que le calcul distant ou sa
facturation s'arrête : la réservation reste donc comptabilisée.

## Intentions physiques

L'IA choisit au plus une intention parmi `HAPPY`, `CURIOUS`, `SURPRISED`, `TIRED`,
`LISTENING`, ou `NONE`. Elle ne reçoit aucun outil d'accès moteur. Le schéma et
une seconde validation Python rejettent les valeurs inconnues et champs en plus.
BehaviorEngine applique seulement une expression autorisée via EyesController.

`expressions_enabled=false` par défaut. Même activé, ce chemin ne connecte ni
ne démarre automatiquement les yeux : EyesController doit être déjà connecté,
explicitement démarré et en mode IDLE ou INTERACTION. Après un reset, un `START`
humain ou local explicitement autorisé reste nécessaire. Une erreur des yeux
n'empêche pas de conserver une réponse texte utile. Aucun firmware, canal PWM,
limite mécanique ou fonctionnement des servos n'a été modifié.

## Étape 2 : transcription de segments utiles

Avec `ai_provider=openai` et `openai.stt_enabled=true`, AudioManager reçoit
l'adaptateur `transcribe_segment`. Il utilise `gpt-transcribe` sur un WAV créé
en RAM, avec l'indice de langue `languages[]=fr`. Ce workflow de fichier borné
correspond à la documentation actuelle ; aucun flux audio permanent n'est ouvert.
[Transcription de fichiers](https://developers.openai.com/api/docs/guides/speech-to-text),
[API Transcriptions](https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create).

Les segments restent limités à 20 secondes et passent d'abord par le filtre de
contexte local d'AudioManager. Sans interlocuteur probablement engagé, sans
observation récente ou avec micro coupé, aucun envoi STT n'est initié. Le VAD
ne décide pas à lui seul qu'une personne s'adresse au robot. Le contrôle de
destinataire après transcription et l'expiration des résultats restent actifs.
La présence caméra historique ne suffit toujours pas à fabriquer le contexte
d'attention manquant : voir [AudioManager](AUDIO_MANAGER.md).

## Étape 3 : synthèse distante optionnelle

La documentation consultée recommande désormais `gpt-realtime-2.1-mini` via
Realtime ; les anciens modèles de `/audio/speech` sont annoncés en arrêt le
6 janvier 2027. Cette version ne construit donc pas une nouvelle intégration
autour de cet ancien endpoint.
[Guide TTS actuel](https://developers.openai.com/api/docs/guides/text-to-speech).

Avec `openai.tts_enabled=true` et `audio_enabled=true`, une session WebSocket
éphémère reçoit **uniquement le texte à prononcer**, sans entrée microphone.
La réponse hors conversation est limitée en tokens ; les deltas audio sont
assemblés en RAM en PCM mono 24 kHz, maximum 960 000 octets / 20 secondes.
Le transcript renvoyé doit correspondre au texte demandé, en ignorant casse,
accents et ponctuation. Une reformulation ou sortie incomplète est abandonnée.
[WebSocket Realtime](https://developers.openai.com/api/docs/guides/voice-websockets?api=realtime),
[événements et audio](https://developers.openai.com/api/docs/guides/realtime-conversations).

La lecture commence après validation complète, via `aplay` sur stdin, sans
fichier temporaire. En cas d'indisponibilité ou de budget épuisé, la voix locale
espeak reste disponible. Les modes silencieux et coupure micro gardent leur
signification ; le mode silencieux n'envoie aucune synthèse distante. Prévenir
les interlocuteurs que la voix est générée par IA, conformément au guide TTS.

Ce chemin n'est pas un clone vocal ni une garantie de narration parfaite.
Il reste half-duplex avec la gestion d'écho locale existante. L'interruption
orale au milieu d'une phrase attend toujours une solution d'écho adaptée ; la
commande d'interruption locale est disponible dès maintenant. Les options
`speech_model`, `voice`, `audio_timeout`, `speech_output_tokens` sont configurables.

## Données, tests et validation

Seuls les messages du contexte textuel et les segments audio autorisés sont
envoyés. Aucune image caméra et aucune capture micro continue ne passent dans ce
provider. `store=false` évite le stockage de réponse demandé par l'application ;
ce réglage ne constitue pas une promesse de rétention serveur nulle. Les règles
de données du compte et du fournisseur continuent de s'appliquer.

Les tests utilisent `FakeProvider`, un faux transport Responses/STT, un faux
WebSocket et `httpx.MockTransport` : aucune requête réelle ni clé de production.
Ils couvrent texte, interruptions/reprise, schéma d'intention, budgets persistants,
concurrence, erreurs, annulation réseau, STT borné et synthèse sans flux micro.

Validation du 15 novembre 2026 sous Python 3.12.14 : **117 tests réussis**, dont
**30 dédiés à l'IA**. Le diagnostic texte `--fake --text Bonjour` fonctionne.
La syntaxe de tous les modules et tests passe aussi la grammaire Python 3.9 ;
le JSON central est valide et `git diff --check` ne signale aucune erreur.

```bash
python3 -m unittest discover -s tests -p test_ai.py -v
python3 -m unittest discover -s tests -v
```

Les tests optionnels de transport HTTP nécessitent `requirements-ai.txt`. La
configuration et la syntaxe ciblent Python 3.9+ ; l'exécution de cette livraison
est vérifiée sous Python 3.12. Le modèle réel, ses permissions sur le compte,
la qualité conversationnelle, l'audio sur Pi et la latence cloud restent à
valider avec une clé et un budget explicitement configurés. Aucun déploiement
sur le robot, commit ou push n'est réalisé par ce développement.
