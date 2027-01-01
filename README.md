# Volp-E · Companion v1.6.1

**Volp-E est un robot compagnon qui suit une personne du regard, écoute et répond en français.** Ses six servomoteurs animent les yeux et les paupières. Sa bouche lumineuse accompagne les syllabes et se referme pendant les silences.

[Version stable v1.6.1](https://github.com/lievren/Volp-E/releases/tag/v1.6.1) · [Utiliser l’application](#utiliser-volp-e) · [Documentation](docs/) · [Journal de bord](docs/JOURNAL.md)

<p align="center">
  <img src="assets/images/progress/2026-12-06-volpe-mechanical-eyes.jpg" alt="Prototype de Volp-E avec ses deux yeux mécaniques, sa caméra et son sourire bleu sur écran HDMI" width="380">
</p>

Le **Raspberry Pi 3A+ de 512 Mo** exécute le Brain, pilote les expressions et héberge l’application Companion. Le PC peut rester éteint. La conversation complète utilise Internet pour la transcription et la génération des réponses. La voix, la bouche et le suivi visuel fonctionnent sur le robot.

## Correctif v1.6.1

Depuis la veille, Companion distingue une préparation en cours d’un arrêt interrompu. Si l’Arduino ne confirme pas STOP, le bouton **Réessayer l’extinction** permet une nouvelle demande explicite. Voir les [notes de version](docs/RELEASE_V161.md) et la [procédure de récupération](docs/POWER-MANAGEMENT.md).

## Nouveautés de la v1.6.0

- **Mémoire** — Choisis la [fiche de référence et les alias](docs/BASELINE_V16_ALPHA1.md) d’un projet. Volp-E peut proposer une mise à jour au tour suivant et attend ton accord avant de l’enregistrer.
- **Personnalité** — Les [expressions spontanées](docs/EXPRESSIONS_V16.md) accompagnent l’observation, la curiosité et la réflexion. Une nuance du ton précédent peut rester en mémoire vive pendant 45 secondes au maximum.
- **Regard** — Si la liaison série se coupe, arrête l’écoute, dégage les mécanismes et utilise « Relancer les yeux ». La veille suspend les commandes de suivi jusqu’au réveil.

[Notes complètes de la v1.6.0](docs/RELEASE_V16.md) · [Feuille de route](docs/ROADMAP.md)

## Nouveautés de la v1.5.0

Le [guide de la nouvelle interface](docs/COMPANION_V15.md) présente les sept rubriques. Sur mobile, ouvre **Plus** pour accéder à Personnalité, Expressions et Maintenance. La mémoire partagée est consultable depuis les appareils associés. Les réglages du regard restent indépendants de la calibration mécanique.

Volp-E vérifie les notes après écriture et peut redemander confirmation. Dans **Mémoire**, le diagnostic vocal facultatif permet de comparer la transcription aux mots prononcés. **Conversation** permet de régler le volume pendant le dialogue. Les quatre expressions peuvent être prévisualisées avant leur envoi.

## Utiliser Volp-E

Sur un robot déjà configuré, connecte le téléphone ou le PC au même réseau que Volp-E. Ouvre [Companion en HTTPS](https://volpe.local:9443/) et associe l’appareil. Pour la première connexion, suis le [guide du certificat et de l’association](docs/COMPANION_V12.md). Sur le partage de connexion du téléphone, si le nom local échoue, utilise l’adresse IP actuelle du robot avec le port `9443`. Vérifie le certificat avant de continuer.

| Dans Companion | Ce que tu peux faire |
| --- | --- |
| [Conversation](docs/CONVERSATION_CONTROL.md) | Lancer une session de 60 secondes ou le mode Continu, interrompre la voix et arrêter l’écoute. |
| [État du robot](docs/COMPONENT_STATUS.md) | Consulter les mesures disponibles sur les composants et la conversation sans ouvrir le micro ni déclencher d’appel payant. |
| [Commandes servos](docs/SERVO_MAINTENANCE.md) | Demander le maintien au neutre pour contrôler l’alignement, vérifier la confirmation de l’Arduino et reprendre les animations. |
| [Contrôle](docs/SYSTEM_CONTROL.md) | Redémarrer le Brain, la bouche, la vision, la passerelle mobile ou le Pi. L’[extinction du Pi](docs/POWER-MANAGEMENT.md) demande confirmation. |
| [Calibration](docs/SERVO_CALIBRATION.md) | Régler le regard vertical par pas de 1, 5, 10 ou 50 µs et enregistrer ses trois positions de référence. Cette opération est réservée à la maintenance. |

**Pour mettre Volp-E en veille**, ouvre Conversation et choisis **Mode veille**. Il interrompt la conversation, coupe le micro, ferme les paupières et suspend le suivi. Le Pi reste accessible. Choisis **Réveiller Volp-E** pour reprendre les animations. [Détails de la veille](docs/SLEEP_MODE.md)

Le maintien au neutre laisse les servos alimentés. Avant un démontage, coupe leur alimentation et vérifie l’arrêt des mécanismes. Préserve les calibrations propres à ton montage.

## Nouveautés de la v1.4.0

- [Conversation](docs/CONVERSATION-V14.md) — Companion précise où un échange s’est interrompu. Le Brain réutilise les connexions HTTPS et vérifie plus tôt le retour du réseau. Une question interrompue reste annulée.
- [Personnalité et mémoire](docs/PERSONNALITE-MEMOIRE.md) — Volp-E rebondit sur les remarques et propose de retenir certaines préférences ou étapes de projet. Il attend une confirmation explicite. Les notes sont partagées sur le robot.
- [Mode Continu](docs/COMPANION_V12.md) — Plusieurs personnes peuvent participer. Préviens les participants que les voix captées peuvent être envoyées au service de transcription.
- [Nouveau châssis](docs/GAZE_TRACKER.md) — La caméra V4L2 fournit directement une image droite au Coral. La visée verticale validée se situe à **35 % de la hauteur de la silhouette**, depuis le haut. Le profil fourni reste en simulation.

## Ce qui change avec la v1.3.0

### Une réponse qui commence dès la première phrase

Le Brain peut lire la première phrase exploitable pendant que l’IA génère la suite. **Obsidienne V4**, le profil local par défaut basé sur eSpeak NG, adapte le débit et la hauteur à la ponctuation. Le dictionnaire phonétique corrige la prononciation de mots comme « tournevis » et « secours » sans changer le texte de la réponse.

MouthEngine affiche le repos, l’écoute, la réflexion et la parole, ainsi que la joie, la surprise et la fatigue. Pendant la lecture, il utilise le niveau du signal audio pour moduler l’ouverture de la bouche sur l’écran HDMI de 5 pouces, orienté à 180°.

[Voix et prononciation](docs/VOIX-LOCALE.md) · [MouthEngine](docs/MOUTH_ENGINE.md) · [Délais de conversation](docs/CONVERSATION-PERFORMANCE.md)

### Écouter tout en gardant les yeux animés

Le ReSpeaker XVF3800 assure la capture et la sortie audio USB sur le prototype. Le Brain compare les deux canaux du micro et ajuste le seuil de détection après un mouvement des servos. Ce filtre réduit les faux déclenchements. Le bruit mécanique peut encore s’entendre dans une phrase.

Pendant la lecture, le Brain limite les crêtes et ajuste temporairement le mixeur du ReSpeaker. Il rétablit ensuite les niveaux précédents. Le jack du Pi reste une solution de repli configurable.

[Filtrage du micro](docs/RESPEAKER-INTEGRATION.md) · [Sortie audio, coexistence USB et retour au jack](docs/USB-CORAL-RESPEAKER.md)

### Un regard sur deux axes

GazeTracker réutilise les détections de personnes de la caméra et du Coral USB. Il stabilise la sélection quand plusieurs personnes sont visibles, lisse les déplacements et ramène progressivement le regard au centre après la perte de cible. Le suivi temporaire ne sert pas à identifier les personnes.

L’Arduino Uno équipé du [firmware Eyes V0.14](firmware/volpe_eyes_v014/README.md) pilote les six servos via le PCA9685. Le canal **0** commande le regard horizontal, le **3** le regard vertical et les **1, 2, 4 et 5** les paupières. Les clignements et les expressions accompagnent les mouvements du regard.

La [sélection de la personne qui parle](docs/SPEAKER-GAZE.md) reste **désactivée**. Les [mesures acoustiques](docs/DIAGNOSTIC-XVF3800.md) ne permettent pas encore de relier les angles du ReSpeaker aux positions dans l’image de façon fiable. La calibration sera reprise avec le châssis définitif.

## Données et fonctionnement hors ligne

- Le microphone reste coupé hors session demandée. Les prises de parole spontanées sont désactivées sur le prototype.
- Pendant une session cloud, les segments de parole détectés sont transmis à OpenAI pour transcription. Les limites locales de requêtes, de durée audio et de dépenses s’appliquent aussi en mode Continu.
- Le Brain gère sa mémoire locale avec SQLite. En cas de perte d’Internet, les commandes locales et les animations restent disponibles. Les réponses libres dépendent du retour des services cloud.

[Sessions vocales](docs/CLOUD_VOICE_SESSIONS.md) · [Fournisseur IA et budgets](docs/AI_PROVIDER.md) · [Mémoire et reprise réseau](docs/MEMORY_OFFLINE.md) · [Comportements](docs/BEHAVIOR_ENGINE.md)

## Résultats sur le prototype

| Vérification | Résultat observé |
| --- | --- |
| Tests automatisés sur le Pi | 109 tests réussis lors de la validation audio |
| Sortie USB avec suivi actif | 10 cycles silencieux, puis 8 lectures supplémentaires après déploiement |
| Conversation sur le ReSpeaker | Deux réponses audibles après un premier essai perturbé par des erreurs réseau de transcription |
| Fin de parole → lancement de la lecture | 4,41 s et 3,14 s sur ces deux réponses |
| Suivi visuel en fin de session | 6,05 images/s, aucune erreur de commande du regard |

Deux alertes USB sont apparues au redémarrage des services. Aucune nouvelle alerte n’a été relevée pendant les essais suivants. Le démarrage à froid de tous les services ensemble et l’endurance sur plusieurs heures restent à vérifier.

## Déploiement et maintenance

Les quatre services systemd exécutent le [Brain Embedded](volpe/), Companion, MouthEngine et la vision. Pour intervenir sur une installation existante, commence par relever les versions et les calibrations actives, puis sauvegarde séparément la configuration et les données locales.

1. Consulter l’[audit système](docs/SYSTEM-AUDIT.md) et l’[inventaire matériel](docs/HARDWARE-BASELINE.md).
2. Préparer le [déploiement progressif](docs/PI_DEPLOYMENT.md) et le retour arrière. Les scripts `install.sh` et `update.sh` concernent l’ancienne architecture.
3. Vérifier le [suivi vertical](docs/VERTICAL_GAZE_V09.md), la [fluidité du regard](docs/GAZE_FLUIDITY.md) et la [configuration USB du prototype](docs/USB-CORAL-RESPEAKER.md) avant les essais combinés. Le réglage du pilote USB est propre au Pi testé.

Les documents datés retracent les étapes du projet. Certains décrivent encore le jack, le suivi simulé ou d’anciens firmwares. Pour l’état de la v1.3.0, consulter les [notes de version](https://github.com/lievren/Volp-E/releases/tag/v1.3.0).

[Vue d’ensemble du prototype](assets/images/progress/2026-12-06-volpe-workbench.jpg) · [Ancienne architecture Desktop Brain](https://github.com/lievren/Volp-E/blob/823173d909e85161f963cc40fa65bedd89275cd8/README.md#desktop-brain) · [Feuille de route](docs/ROADMAP.md)
