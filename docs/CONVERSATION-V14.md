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
