# BehaviorEngine — initiatives locales et prudentes

Le Brain Embedded possède un arbitre d'événements local, utilisable sans réseau.
Il conserve les fonctions précédentes (mémoire explicite, réponses capteurs,
banque de personnalité). Aucun ancien service ni firmware n'est supprimé.
La configuration livrée désactive les initiatives et les intentions matérielles.

## Architecture

`BehaviorEngine` hérite de `BehaviorRuntime`. `post_event()` et `next_action()`
effectuent uniquement des décisions locales rapides sous verrou. Une seule
file bornée (32 événements), un historique de déduplication borné (128 entrées)
et un worker exécutent les décisions. Aucun thread par événement, modèle local,
appel cloud ou enregistrement audio supplémentaire. Le worker utilise une
attente interruptible de 250 ms. Les commandes utilisateur annulent directement
l'initiative active, sans attendre cette file ou la fin de la synthèse.

Priorités : demande explicite de l'utilisateur, échange inachevé, événement
inhabituel, activité terminée, suivi contextuel, question sur un sujet récent.
Les changements IDLE/INTERACTION sont regroupés ; une ancienne décision de mode
est ignorée si une interaction plus récente l'a remplacée.

IDLE laisse le firmware animer les yeux. INTERACTION suit la conversation,
l'expression choisie et la lecture audio. Après une prise de parole, une fenêtre
de 20 secondes permet de répondre. Une initiative effectivement prononcée est
ajoutée à l'historique RAM comme message assistant, sans inventer de tour humain.
Le filtrage AudioManager reste nécessaire pour accepter une réponse.

## Événements fondés sur une source réelle

Les producteurs locaux doivent fournir un type, un identifiant de preuve, un
sujet court confirmé, un interlocuteur et une date monotone. Sources autorisées :
`conversation`, `local_sensor`, `activity_tracker`, ou `user`, selon le type.
Les sources `tts`, `robot_voice`, `ai` sont rejetées. Il n'existe aucune route
HTTP de création d'observations ni outil IA permettant d'en produire.

Le moteur ne peut pas vérifier qu'un producteur dit vrai : l'adaptateur doit
conserver la référence à son événement réel et n'envoyer que ses observations
confirmées. Il ne déduit pas une activité terminée d'un simple silence et ne
prétend pas détecter automatiquement des événements inhabituels. Aucun producteur
factice n'est activé dans le service. Le diagnostic utilise des données simulées.

Exemple, dans un adaptateur de suivi d'activité déjà informé de la fin réelle :

```python
from volpe.behavior_runtime import BehaviorEvent

def activity_finished(core, activity_id, confirmed_topic, interlocutor_id):
    return core.behavior.post_event(BehaviorEvent(
        kind="activity_finished", evidence_id=activity_id,
        topic=confirmed_topic, interlocutor_id=interlocutor_id,
        observed_at=core.clock(), source="activity_tracker"))
```

L'adaptateur d'attention actualise `core.observe_attention(...)` avec un seul
interlocuteur proche, attentif, identifié et sans autre conversation. La présence
seule ne suffit pas. Sans cet adaptateur, le système reste volontairement muet.
Les événements restent valables cinq minutes, sans stockage persistant.

## Règles de silence

Par défaut : deux minutes de calme au démarrage et après une commande humaine,
au moins quinze minutes entre initiatives, deux tentatives par heure glissante,
huit par jour civil, une heure entre deux initiatives d'une même catégorie.
Une observation attend dix secondes avant de devenir éligible. Une même
combinaison type/sujet/interlocuteur est dédupliquée pendant une heure, même si
l'identifiant change. Une phrase identique est évitée pendant quatre heures.

Ces plafonds comptent les **tentatives réservées**, même si la lecture échoue,
afin d'éviter les relances en boucle. Les compteurs restent en RAM et se
réinitialisent au redémarrage ; les plafonds ne constituent donc pas une limite
persistante entre plusieurs démarrages. La pause initiale s'applique à nouveau.

Le mode nuit automatique couvre 22 h–8 h dans `Europe/Zurich` et utilise la base
de fuseaux du système (paquet Linux `tzdata`). Il gère le passage à minuit et
les changements saisonniers. `night_enabled`, les horaires, le fuseau, les
délais, les quotas et les tailles de file sont centralisés dans `behavior`.

Une initiative exige un contexte d'attention récent (2,5 s), quatre secondes de
silence observé et un microphone réellement en acquisition. Parole humaine,
conversation tierce, contexte périmé, microphone désactivé/déconnecté, état vocal
inconnu, mode silencieux ou sortie audio occupée empêchent la sélection.
Ces conditions sont revérifiées avant et pendant la lecture supervisée.

Une demande `requested=True` ne peut venir que de `source="user"` et peut
passer avant les délais, le mode nuit et la parole tierce. Elle respecte toujours
le mode silencieux, l'identité et la fraîcheur du contexte, et la priorité d'une
conversation manuelle. La route `/chat` conserve son fonctionnement habituel.

## Audio, expressions et bouche

Les initiatives utilisent exclusivement les phrases locales documentées dans
`config/behavior_phrases.json` et `espeak-ng`, même si un fournisseur TTS distant
est configuré. Les réponses aux interactions explicites peuvent toujours utiliser
AIProvider. Les intentions faciales restent limitées à l'API EyesController ;
aucun canal, impulsion ou angle de servo n'est envoyé par ce module.

Avec `behavior.hardware_intents_enabled=true`, seules des connexions déjà actives
en IDLE/INTERACTION reçoivent modes et expressions. Aucun `START` implicite,
aucun redémarrage matériel après perte USB. Le profil V0.4 autorisé précédemment
est conservé ; V0.3 reste sélectionnable via `eyes_firmware`. Le firmware garde
les limites mécaniques et les animations. Aucun firmware Arduino n'a été modifié.

AudioManager publie trois phases : préparation, lecture, repos. Seule la lecture
anime la bouche dans `/behavior/presentation`. Il s'agit de la bouche graphique,
pas d'un servo ni d'une synchronisation phonème par phonème. Le moteur ne fait
pas croire que la synthèse parle pendant qu'elle prépare le son.

Pour raccorder le framebuffer existant, ajouter au service qui l'exécute :

```ini
[Service]
Environment=VOLPE_FACE_STATE_URL=http://127.0.0.1:8766/behavior/presentation
```

Sans cette variable, l'adresse historique `:8765/api/state` est conservée.
La présentation embarquée ne fournit pas de coordonnées de suivi caméra ; les
valeurs visuelles sont neutres. L'adaptateur de perception reste à intégrer.

La capture est volontairement neutralisée pendant la sortie audio et sa traîne
d'écho : aucun segment propre au robot ne peut relancer la conversation. Pendant
cette neutralisation, l'initiative en cours n'est pas annulée par son propre son.
C'est un fonctionnement **half-duplex** : il ne détecte pas une nouvelle voix
humaine superposée à la sienne. Une interruption explicite annule la lecture ;
le véritable barge-in vocal nécessitera un système d'annulation d'écho adapté.

## Commandes et démarrage

Le service `systemd/volpe-core.service` existant démarre aussi le worker si
`behavior.enabled` ou `behavior.hardware_intents_enabled` est activé. Installer
également la nouvelle banque de phrases. Si la configuration est copiée dans
`/etc/volpe/pi-core.json`, fixer `behavior_phrases_path` à
`/opt/volp-e/config/behavior_phrases.json` (les chemins relatifs partent du JSON).
Le microphone et la sortie audio doivent être activés séparément. Aucun nouveau
service systemd, serveur ou dépendance Python n'est nécessaire.

API locale, limitée à 127.0.0.1:8766 :

```sh
curl http://127.0.0.1:8766/behavior/state
curl -X POST http://127.0.0.1:8766/behavior/initiatives -H 'Content-Type: application/json' -d '{"enabled":false}'
curl -X POST http://127.0.0.1:8766/behavior/night -H 'Content-Type: application/json' -d '{"mode":"on"}'
curl -X POST http://127.0.0.1:8766/chat/interrupt -H 'Content-Type: application/json' -d '{}'
```

`set_initiatives(False)` annule immédiatement une initiative et supprime les
événements spontanés en attente. Cela ne désactive ni les commandes explicites
ni le microphone. `set_night_mode("auto" | "on" | "off")` permet une dérogation.
Les journaux systemd indiquent sélections, annulations et erreurs par type, sans
contenu de conversation, sujet, identifiant de personne ou audio. Les états API
ne publient que des compteurs et états de présentation.

## Vérification sans matériel

```sh
python3 -m volpe.behavior_diagnostic --hours 8
python3 -m volpe.behavior_diagnostic --hours 168
python3 -m volpe.behavior_diagnostic --hours 8 --other-conversation
python3 -m unittest discover -s tests -p 'test_behavior.py' -v
python3 -m unittest discover -s tests -v
```

Le diagnostic accélère le temps et injecte un événement de test par minute.
Il vérifie les espacements et plafonds horaires/journaliers, sans micro, réseau
ni Arduino. Les tests couvrent aussi priorité, état inconnu, expiration,
déduplication, saturation, nuit locale, désactivation en cours de traitement,
préemption humaine, protection contre l'écho et conservation de l'ancien rendu.
Les simulations valident la politique ; elles ne mesurent ni la mémoire du Pi
en fonctionnement réel ni la pertinence d'un futur détecteur d'événements.
