# Personnalité et mémoire · Companion 1.4

Le ton de Volp-E est complice. Il peut plaisanter sur la situation et ses habitudes de robot. Il privilégie une réponse directe lorsqu'une personne est inquiète ou pendant un dépannage. Ces consignes encadrent la génération du texte. Le timbre et le débit d'Obsidienne V4 restent inchangés.

## Essayer en conversation

| Phrase | Suite attendue |
| --- | --- |
| « Ma couleur préférée est le bleu. » | Volp-E cite la phrase et propose de la retenir. |
| « Oui, retiens ça. » | Il enregistre la préférence dans sa base locale. Un simple « oui » demande une précision. |
| « Quelle est ma couleur préférée ? » | Le Brain peut retrouver la note sans appeler le modèle de conversation. |
| « Mon projet Atlas en est au montage. » | Il demande l’accord pour le projet Atlas. |
| « Non merci. » | Il abandonne la proposition sans modifier la note précédente. |
| « Où en est mon projet Atlas ? » | Il cite la dernière note confirmée si elle existe. |

Une proposition est valable au prochain tour dans le même canal et la même session, pendant 45 secondes après la réponse. Une demande de précision renouvelle ce délai. Un changement de sujet, un arrêt ou une interruption annule la proposition. Une commande explicite telle que « Retiens que mon jeu préféré est Portal » constitue déjà un accord.

La détection locale couvre des formulations françaises précises. Les préférences nommées et les projets sont mis à jour par clé. Deux goûts formulés librement peuvent coexister. Le robot ne reconnaît pas l'identité de la personne. Les notes sont partagées sur ce robot.

## Données et limites

La transcription cloud de la parole reste nécessaire avec le profil actuel. Les offres reconnues et les confirmations sont traitées localement et exclues de l’historique conversationnel. La mémoire durable utilise les tables SQLite existantes. Les notes confirmées utiles au sujet peuvent être transmises au modèle lors d’une question ultérieure. Le rappel par mots-clés examine les 100 notes les plus récentes et la question précédente. Les faits explicites, résumés et événements conservent le fonctionnement antérieur. Une phrase non reconnue comme proposition suit le circuit conversationnel habituel, y compris son historique court.

Les règles de conservation et les outils de gestion sont décrits dans [Mémoire locale](MEMORY_OFFLINE.md). La suppression d’une note ne modifie pas les sauvegardes antérieures.
