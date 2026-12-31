# Volp-E 1.6.0-alpha.1 · Référence et mémoire contextuelle

Branche de développement issue de v1.5.0 (d7c8808). Le relevé initial précède le déploiement. La version finale ajoute les alias SQLite décrits en fin de document et conserve les calibrations mécaniques.

## Relevé embarqué du 29 décembre 2026 à 20 h 14 (heure du Pi)

| Mesure ponctuelle | Observation |
|---|---|
| Environnement | Debian 11.7, noyau 6.1.21-v8+ aarch64, Python 3.9.2 |
| Services | Brain, passerelle mobile, vision et bouche actifs |
| Racine | 59 Gio dont 9,8 utilisés et 47 disponibles |
| Mémoire Linux | 357 Mio visibles, 176 disponibles. Swap utilisé à 81 Mio sur 99 |
| USB | Un bus racine à 480 Mbit/s partagé, audio à 480 et série à 12 |
| Température | 60,7 °C. Le masque 0x80008 indique le seuil thermique souple actif et déjà atteint. Aucun bit de sous-tension dans ce relevé |

Ce relevé ne mesure ni les échanges de pages par seconde ni la saturation du bus. Avant une migration, reprendre les mêmes mesures au repos puis en conversation avec suivi actif. Comparer la médiane et le 95e centile du délai réel jusqu’au premier son, les erreurs USB, la fréquence de vision et les variations du swap. Ne pas réactiver le micro pour un audit passif.

## Référence de développement

Sous Windows, lancer `python -m tools.pi_conversation_benchmark --samples 100 --items 40 --output rapport.json` dans un environnement de test avec un chemin de sortie neuf. La base est temporaire, le fournisseur simulé et la voix inactive. Le banc générique contient 40 préférences fictives. Il ne mesure pas la latence vocale ni le coût spécifique de la résolution des projets.

| Mesure en ms | v1.5.0 médiane / p95 | alpha.1 médiane / p95 |
|---|---|---|
| Construction du contexte sans requête | 0,68 / 0,88 | 0,62 / 0,87 |
| Tour simulé | 1,83 / 2,57 | 1,67 / 3,04 |

Un passage par version ne permet pas de conclure à un gain. Pour le parcours projet, exécuter `python -m unittest tests.test_memory_dialogue tests.test_memory`.

## Décisions et essais à reproduire

- Une correction dans Companion conserve la clé historique. Le rappel compare celle-ci au nom extrait du texte corrigé. Casse, accents, espaces et traits d’union sont normalisés. Deux fiches compatibles entraînent une demande de précision. Aucun rapprochement phonétique arbitraire.
- Après « Où en est Nova ? », essayer « Il en est au montage ». Cette référence ne vaut que pour le tour suivant dans la même session, pendant 90 secondes au maximum. Refuser puis vérifier que rien ne change. Répéter avec accord et vérifier une seule fiche.
- Confirmer après suppression ou modification de la fiche doit laisser la nouvelle situation intacte. Vérifier aussi le changement de sujet, l’interruption et l’expiration. Le filtrage des souvenirs injectés ne supprime pas l’historique conversationnel ordinaire.
- Avant essai sur le Pi, sauvegarder la version active et la base. Préserver la carte d’origine. Préparer sur la seconde carte un environnement séparé et vérifier PyCoral, la caméra, la bouche, le ReSpeaker et la série avant toute reprise des mouvements.

## Choisir la fiche de référence

Dans Mémoire, afficher les souvenirs puis ouvrir « Noms et fiche de référence » sur la fiche à utiliser. Cocher la case pour le nom affiché, ajouter éventuellement les variantes transcrites séparées par des virgules et valider. Les variantes sont normalisées sans accent, espace ni trait d’union. Un nom ne peut pointer que vers une fiche. Confirmer une réaffectation retire ce nom à sa cible précédente.

Les autres fiches restent visibles et éditables. Le choix de référence écarte les autres fiches du même nom du contexte des réponses. Pour annuler, décocher la case et retirer les variantes enregistrées puis appliquer. La suppression ou l’expiration de la fiche retire ses associations. Une autre fiche conservée peut alors redevenir la seule correspondance. La clé historique de chaque projet reste inchangée.

La table SQLite project_aliases et le déclencheur de nettoyage sont ajoutés au démarrage. Une ancienne version ignore les associations. Une sauvegarde de la base conserve les deux tables.
