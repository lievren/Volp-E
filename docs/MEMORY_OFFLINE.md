# Mémoire locale et fonctionnement hors ligne

MemoryManager conserve les informations choisies dans SQLite. OfflineController
surveille l'accès effectif au service d'IA et suspend les requêtes devenues
inutiles. Le Raspberry continue à utiliser sa mémoire, ses yeux, son audio local
et ses événements sans PC Brain. Aucun firmware Arduino n'est modifié.

## Mémoire et conservation

La table `facts` est migrée automatiquement dans une transaction SQLite : les
anciens identifiants, textes et propriétaires deviennent des entrées `explicit`.
Le changement remplace le schéma de cette table après copie des données ; il ne
supprime pas un ancien service. La migration n'est effectuée qu'une fois.
Une version de schéma plus récente est refusée. Avant une mise à jour sur le Pi,
arrêter le service et sauvegarder la base existante pour permettre un retour à
l'ancien logiciel, qui ne comprend pas le nouveau schéma.

| Catégorie | Usage | Conservation par défaut |
| --- | --- | --- |
| `explicit` | Informations expressément mémorisées | Sans expiration temporelle |
| `preference` | Préférence identifiée par une clé | Sans expiration temporelle |
| `project` | Projet et état actuel, identifiés par une clé | 365 jours |
| `event` | Événement important confirmé | 90 jours |
| `conversation` | Résumé utile sélectionné explicitement | 30 jours |

Les durées, en jours, figurent dans la section `memory` de `pi-core.json`.
Une durée de zéro désactive l'expiration temporelle. La limite globale
`memory_items` reste applicable : 50 entrées par défaut, configurable jusqu'à
5 000. En cas de dépassement, les entrées modifiées le moins récemment sont
retirées, quelle que soit leur catégorie. Dimensionner cette limite selon les
souvenirs à conserver. Les préférences et projets sont mis à jour par clé, sans
accumuler leurs anciennes versions.

L'expiration est calculée à l'écriture en secondes UTC, puis conservée en base.
Modifier les valeurs par défaut n'altère pas rétroactivement les anciennes
échéances : `update(..., ttl_days=...)` permet de les renouveler explicitement.
Corriger seulement le texte préserve son échéance. Un changement d'horloge du
système modifie le moment de la purge ; utiliser une horloge correctement réglée.

Les entrées expirées sont purgées au démarrage et à chaque accès à la mémoire
durable, ainsi que sur appel explicite de `purge()`. Il n'y a pas de thread de
maintenance supplémentaire : sans accès, un fichier inactif peut encore contenir
des entrées expirées jusqu'à la prochaine purge. Les données supprimées ne sont
plus accessibles par l'API. `secure_delete` est activé, mais cela ne garantit pas
l'effacement physique sur carte SD, OneDrive ou sauvegardes déjà existantes.

Les tours bruts de conversation restent dans une deque RAM bornée, jamais dans
SQLite ni dans les journaux. `chat()` ne produit aucun résumé persistant
automatique. Les corrections et suppressions vident cet historique temporaire
pour limiter la réutilisation d'informations devenues incorrectes. Une requête
cloud déjà envoyée ne peut pas être rappelée ou effacée par une suppression locale.

## API Python

```python
from volpe.memory import MemoryManager
from volpe.memory_settings import MemorySettings

memory = MemoryManager("/var/lib/volpe-core/memory.sqlite3", max_items=200,
                       settings=MemorySettings(event_days=60, conversation_days=14))
try:
    memory.remember("Mon robot s'appelle Volp-E", subject="user")  # bool, compatible V0.1
    preference = memory.set_preference("couleur", "orange")
    memory.set_project("Volp-E", "Valider le microphone USB")
    memory.add_event("Premier essai des yeux réussi", key="premier-essai")
    memory.add_conversation("Nous avons choisi de tester le microphone ensuite")

    entries = memory.list(kind="project", query="microphone", limit=20)
    entry = memory.get(preference.id)  # MemoryEntry ou None
    memory.update(preference.id, "vert")
    memory.delete(preference.id)       # bool
    memory.clear(kind="conversation") # suppression explicite de cette catégorie
    memory.purge()
finally:
    memory.close()
```

`add(text, kind=..., subject=..., key=..., ttl_days=...)` est l'API générale.
`subject` vaut `user`, `volpe` ou `general`. Un texte est limité à 2 000 caractères,
une clé à 100. Les résultats sont des objets immuables contenant type, clé et
dates UTC. `list()` propose filtres, recherche littérale Unicode sans distinction
de casse, pagination (100 résultats maximum). Les requêtes utilisent des
paramètres SQLite ; `%` n'est pas un joker de recherche.

Une correction vers un texte déjà présent dans la même catégorie et pour le
même propriétaire provoque une erreur de contrainte, avec rollback. La mémoire
ne fusionne pas silencieusement deux entrées. L'import JSON historique reste
explicite, transactionnel, idempotent et limité à 1 Mio / 5 000 éléments ; le
fichier source reste intact.

`context()` fournit au Brain une projection limitée aux 20 entrées récentes et
à 6 000 caractères JSON par défaut, avec leurs catégories et clés. Ce contexte
peut être transmis au fournisseur IA pendant une conversation en ligne, comme
les faits explicites de la version précédente. Il ne s'agit pas d'une recherche
sémantique ni d'une indexation de toutes les conversations.

## Détection du service et retour du réseau

OfflineController sépare trois circuits : texte, transcription (`stt`) et
synthèse (`tts`). Leurs états sont `disabled`, `unknown`, `reachable`, `online`
ou `offline`. La disponibilité n'est jamais déduite du Wi-Fi, d'un ping, du DNS
seul ou d'un portail captif répondant à la place de l'API.

Les requêtes réelles renseignent les circuits. Les erreurs distinguent transport,
service distant, authentification, budget, protocole et configuration. Une panne
de transport suspend et annule les travaux cloud actifs ; une erreur propre à
un service audio ne condamne pas un texte encore utilisable. Le résultat d'une
ancienne génération de connexion est rejeté même s'il arrive après la reprise.

Le délai initial est `cloud_retry_seconds` (30 s), puis double jusqu'au plafond
`offline.max_retry_seconds` (300 s). Une seule tentative de reprise par circuit
est admise à la fois. Deux opérations cloud au maximum sont suivies par le
contrôleur ; aucune file de requêtes, audio ou commandes à rejouer n'est créée.
Le matériel n'est ni arrêté ni redémarré lors d'un changement réseau.

Avec OpenAI, un unique worker vérifie également l'accès authentifié au modèle
texte configuré via `GET /v1/models/{model}`, sans message ni audio utilisateur.
Cette route suit la [documentation officielle OpenAI](https://developers.openai.com/api/reference/resources/models/methods/retrieve/).
Il n'y a aucune génération de tokens lors de cette vérification. La réponse est
bornée et validée ; les redirections sont refusées. L'accès aux métadonnées ne
prouve pas qu'une génération ou une synthèse pourra réussir : le statut agrégé
reste `recovering` jusqu'à une réponse texte effective. Une vérification réussie
ne lève pas un blocage de budget, d'authentification ou de protocole.

Le service systemd existant lance ce worker, sans besoin de réseau au démarrage.
Par défaut, vérification toutes les 60 secondes, délai de 3 secondes maximum,
aucune annonce vocale de fond. Désactivation par `offline.monitor_enabled=false`.
Les commandes CLI ponctuelles n'ouvrent pas ce worker.

Une passerelle générique sans fonction de vérification conserve une détection
à la demande : la prochaine nouvelle interaction éligible tente une reconnexion
après le délai. Pour une nouvelle implémentation fournisseur, exposer
`supports_service_probe=True` et `probe_service(cancelled, timeout) -> bool` pour
activer une vérification de fond sans contenu de conversation.

Les opérations déjà envoyées ne sont pas reprises automatiquement. Les ruptures
ambiguës d'un POST OpenAI ne provoquent plus de renvoi ; seul un refus HTTP 429
conserve sa tentative bornée existante. Une annulation locale ferme le transport
asynchrone et rejette les résultats tardifs, sans garantir l'annulation de la
facturation côté serveur. Une nouvelle question utilise le contexte conservé,
sans rejouer l'ancienne question ni une commande matérielle.

## Fonctions disponibles hors ligne

Les animations déjà actives continuent sur l'Arduino. Les intentions locales
passent toujours par EyesController, avec ses contrôles et limites existants.
Les événements BehaviorEngine, la mémoire SQLite, la synthèse `espeak-ng` et les
phrases locales fonctionnent indépendamment du cloud. Les initiatives conservent
leurs règles de silence et leurs quotas.

Les commandes texte suivantes sont traitées localement, y compris en ligne :
« démarre les yeux », « arrête les yeux », « cligne des yeux », « mode repos »,
« mode interaction », « mode silencieux », « désactive les initiatives »,
« active les initiatives », « coupe le microphone », « quel est ton état réseau ».
Des variantes avec « peux-tu » sont disponibles pour plusieurs commandes.
Il faut une commande exacte : une citation, un souhait ou une réponse IA ne
déclenche pas une action. `START` exige toujours une demande explicite.

Pour la voix locale, installer séparément Vosk et un petit modèle français
compatible avec la grammaire dynamique, puis fixer `local_stt_model_path` au
répertoire installé. Le code ne télécharge jamais de modèle et ne lance aucun
LLM local. Un seul modèle est chargé et un seul décodeur traite un segment à la
fois. L'adaptateur suit les [exemples officiels Vosk](https://github.com/alphacep/vosk-api/blob/master/python/example/test_words.py).
La consommation réelle du modèle et les performances ARM restent à mesurer sur
le Pi 3A+ et ses 512 Mo de RAM. Ne pas installer un grand modèle ; valider la
mémoire disponible avec le système graphique, le Brain et la vision actifs.

Vosk reconnaît uniquement les commandes autorisées et quelques salutations,
avec mots inconnus permis et seuil de confiance de 0,85. Une commande locale
reconnue évite tout envoi de ce segment au cloud. Sinon, le cloud peut traiter le
segment lorsque son circuit est disponible. Sans réseau, une phrase inconnue
est ignorée. Le VAD et le filtre d'attention AudioManager restent obligatoires :
la grammaire seule ne détermine pas à qui une personne parle. Le microphone
doit être activé séparément et reste coupé après une commande explicite de coupure.

Si Vosk ou son modèle manque, le robot démarre en signalant la capacité locale
indisponible ; les commandes texte restent utilisables. Aucun chemin PC n'est
nécessaire. L'annulation Vosk est vérifiée entre petits blocs PCM ; un appel
natif en cours ne peut pas être interrompu au milieu de son traitement.

## Enregistrements locaux et annonces

`local_recordings` associe un texte exact de réponse à son fichier WAV :

```json
{
  "local_recordings": {
    "Salut ! Je suis là.": "/opt/volp-e/audio/offline/salut.wav",
    "Bonne nuit ! Dors bien.": "/opt/volp-e/audio/offline/bonne-nuit.wav"
  }
}
```

Les fichiers sont facultatifs, PCM mono 16 bits, 16 ou 24 kHz, 20 secondes
maximum. Les chemins seuls restent en mémoire ; un clip borné est lu au besoin.
`aplay` assure la lecture, avec annulation et mode silencieux. Un fichier absent
ou invalide est signalé sans exposer son contenu et laisse la synthèse locale
disponible. Aucun nouvel enregistrement de conversation n'est créé.

Il n'y a pas d'annonce spontanée à chaque variation réseau. Une question sur
l'état réseau ou une réponse conversationnelle limitée peut informer l'utilisateur.
`take_notice(relevant=True)` propose, pour une interface future, une notification
coalescée de perte/reprise, espacée de cinq minutes ; cet appel ne parle pas.
L'API locale `GET /network/state` et `/health` expose les états et catégories
d'erreurs sans clé, requête ou contenu mémorisé. Les journaux suivent les
changements d'état, sans texte de conversation.

## Vérification sans matériel

```sh
python3 -m volpe.offline_diagnostic
python3 -m unittest discover -s tests -p 'test_memory.py' -v
python3 -m unittest discover -s tests -p 'test_offline.py' -v
python3 -m unittest discover -s tests -v
```

Le diagnostic utilise un faux service et simule perte, attente puis retour :
deux requêtes envoyées, aucune ancienne requête rejouée. Les tests couvrent
également les résultats tardifs, annulations, concurrence, retours STT, budget,
erreurs propres au TTS, WAV locaux, filtres vocaux, migration et conservation.
Aucune clé réelle, connexion payante, connexion USB ou dépendance au PC Brain
n'est nécessaire. La recette matérielle Raspberry/ALSA/Vosk reste à effectuer.
