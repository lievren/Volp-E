# Companion v1.4.0 · Diagnostic des conversations

Cette première étape concerne la branche de développement. Elle ne change ni les budgets, ni les seuils du microphone, ni la politique de reprise automatique.

## Lecture de l’état

Dans Conversation, la transcription est distinguée de la préparation de la réponse. Le Brain expose deux champs supplémentaires dans `health.listening` sur `/conversation/state`.

- `transcribing` indique que le transcripteur traite le segment courant.
- `turn_error` contient un code de diagnostic ou une valeur nulle. Il est remis à zéro au début de la session et avant de transmettre une nouvelle demande admissible au Brain. Les erreurs de capture et de lecture restent dans `input_error` et `output_error`.

Les messages utilisent des catégories prédéfinies. Aucun contenu de phrase, extrait audio, détail brut du fournisseur ou identifiant supplémentaire n’est transmis pour le diagnostic. Une sonde HTTPS réussie ne prouve pas que la transcription est rétablie. Le dernier segment n’est jamais rejoué par le diagnostic.

## Vérifications sur banc

Exécuter les tests Python avec les dépendances du projet. Le test de la fonction JavaScript de Companion nécessite Node.js uniquement sur le poste de développement.

```sh
python -m unittest discover -s tests
```

| Incident simulé | Résultat attendu |
| --- | --- |
| Micro déconnecté ou son trop court | Conseil sur la connexion USB ou la distance au micro |
| Transcription vide | Invitation à reformuler, aucun appel au traitement du texte |
| Réseau interrompu | Délai si connu, aucun renvoi du segment, prochaine tentative avec une phrase nouvelle |
| Quota atteint | Indication de limite dans Companion, plafonds inchangés |
| Échec de lecture | Erreur de voix visible, effacée lors de la tentative suivante |

## Validation sur le robot à réaliser

1. Hors session, sauvegarder le déploiement actif et sa configuration. Vérifier que la veille et le bouton Arrêter restent accessibles après installation de la version candidate.
2. Avec le propriétaire, ouvrir une session volontaire. Vérifier une question, une relance et une interruption pendant la génération puis pendant la lecture. Contrôler que ni la question ni la réponse précédente ne réapparaissent.
3. Lors d’un essai autorisé, interrompre uniquement l’accès Internet, en conservant la liaison locale de Companion. Vérifier les indications de panne et la disponibilité des commandes locales. Rétablir Internet, poser une nouvelle question et vérifier que seule celle-ci reçoit une réponse.
4. Arrêter l’écoute. Contrôler le micro coupé, la bouche au repos et le suivi actif si demandé. Consigner uniquement les compteurs et les délais. En cas de régression, rétablir la version sauvegardée.

## Optimisation des délais

Sur le ReSpeaker, une prise de parole continue d’au moins 1,2 s peut se terminer après 600 ms de silence avec le profil de production. Une hésitation détectée de 240 ms, une phrase courte ou une activité vocale résiduelle sur un canal préservent la temporisation longue. Le seuil configuré reste respecté. Pour revenir au délai fixe, régler end_silence_ms à 800. Vérifier notamment les pauses après les premiers mots et au milieu des questions longues.

Les deux niveaux ALSA sont lus ensemble avant la lecture et restaurés séparément en sortie. Comparaison sur Pi 3A+, 12 paires de lectures seules, médianes de 104 et 57 ms. Cette mesure exclut le reste de la synthèse et la réponse cloud.

Après une erreur réseau, la vérification des métadonnées du modèle est programmée après 3, 5 puis 8 secondes, puis toutes les 10 secondes pendant dix essais. Les intervalles augmentent ensuite à 15, 30 puis 60 secondes au maximum. La durée réseau des sondes et les appels déjà actifs peuvent allonger ces délais. Aucune phrase n’est renvoyée. Une sonde réussie n’efface ni les plafonds ni les refus d’accès.

Pour mesurer la reprise, distinguer le retour de la route, la sonde réussie et la première transcription validée. Pour la latence, comparer à charge égale les échanges aboutis, hors interruptions et erreurs, en séparant les lectures suivant une coupure.

## Réutilisation HTTPS

Le fournisseur de production exécute les appels synchrones sur une boucle asynchrone dédiée. Le client HTTPX accepte au plus deux connexions simultanées et une connexion inactive réutilisable pendant 25 secondes. Les délais restent propres à chaque requête. Les en-têtes d’autorisation sont fournis par requête et les cookies ne sont pas retransmis. Chaque appel direct sur une boucle externe garde son propre client.

Une fois le message final reçu, le lecteur SSE laisse au plus 100 ms pour terminer le corps HTTP dans la limite du flux. Un flux interrompu avant la réponse finale reste une erreur. Un POST ambigu n’est pas rejoué après rupture. Les réservations du budget et la lecture progressive restent inchangées.

Les lignes cloud_https indiquent la phase stt ou response et si une connexion TCP a été ouverte ou réutilisée. Elles ne contiennent ni audio, ni texte, ni en-tête. Suivre le délai fin de parole → lancement de la voix sur au moins 30 réponses terminées en séparant première connexion, réutilisation et reprise après panne. Le seuil visé est une médiane inférieure à 2,2 s. Le lancement du lecteur ne mesure pas le premier son acoustique.
