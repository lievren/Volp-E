# Proposition GAZE_X_V1 — firmware Eyes V0.5 (non appliquée)

## Pourquoi une extension est nécessaire

La V0.4 locale expose seulement LOOK LEFT/RIGHT/CENTER. LOOK remet blinkPhase à
zéro, sort d'IDLE et appelle une pose complète ; actualiserIdle ne planifie plus
les clignements lorsque idle=false. Le mouvement et le retour de blink partagent
également des tableaux de pose. Ajouter seulement un nombre à LOOK ne séparerait
pas ces responsabilités et pourrait annuler les expressions ou restaurer un ancien x.

La proposition minimale utile est un axe horizontal interpolé indépendant,
un mode d'appropriation temporaire TRACKING et un bail de sécurité. **Aucun code
Arduino n'est changé ou téléversé par cette étape.** L'extension Python et son
simulateur décrivent le contrat futur ; ils ne prouvent pas son implantation Arduino.

## Protocole proposé

Conserver USB série 9600 bauds, ASCII et fin de ligne LF. Conserver les commandes
historiques et leurs réponses. Nouvelle bannière obligatoire `VOLP-E EYES V0.5`.

| Commande | Réponse attendue | Effet |
| --- | --- | --- |
| CAPS | OK:CAPS:GAZE_X_V1 | Lire la capacité, sans mouvement, autorisé aussi en STOP |
| MODE:TRACKING | OK:TRACKING | Après START seulement ; suspendre le regard autonome, garder le blink |
| GAZE:X:n | OK:GAZE:X:n | Entier décimal 0..1000, seulement en TRACKING ; nouvelle cible horizontale |
| STATUS | STATUS:TRACKING ou modes existants | État réel de possession du regard |
| MODE:INTERACTION | OK:INTERACTION | Quitter le suivi en tenant le regard ; intentions du Brain prioritaires |
| MODE:IDLE | OK:IDLE | Quitter le suivi et recentrer progressivement, puis autonomie |
| STOP | OK:STOP | Arrêt prioritaire, invalider cible/interpolation/bail ; aucune reprise implicite |

Un argument hors plage retourne `ERR:RANGE`, un format/axe inconnu `ERR:ARG`,
un GAZE hors TRACKING `ERR:MODE`, et un mouvement avant START `ERR:NOT_STARTED`.
Valider entièrement avant tout changement de mode/pose. Ni exposants ni NaN,
ni signe ni décimales. Le contrôleur Python émet des entiers canoniques.
Un packet ou ACK perdu n'est jamais rejoué ; une intention ultérieure peut être
calculée à partir d'une nouvelle observation après rétablissement explicite.

## Conversion et sécurité

`u=n/1000`, `v=2*u-1`. Réutiliser la conversion actuelle du canal horizontal :

- v négatif : 1680 + v × (1680 − 1300).
- v positif : 1680 + v × (2200 − 1680).

Ainsi n=0 donne 1300 µs, n=500 donne 1680, n=1000 donne 2200. Ce sont les bornes
prudentes déjà présentes dans V0.4, pas une nouvelle calibration. Elles restent
à l'intérieur des limites mécaniques 1200..2320. Les calibrations des paupières
restent inchangées. Le canal 3 est absent des tableaux actifs et de tous les
chemins init, STOP, blink, expression et mouvement. Aucun GAZE Y n'est défini.

Arduino seul génère les PWM et les transitions à environ 50 Hz. Le Pi envoie une
intention normalisée, jamais un numéro de canal ou une largeur d'impulsion.
Prévoir une vitesse/accélération horizontale plafonnée côté Arduino, en partant
de la position courante, sans file d'attente de cibles. Une cible identique
renouvelle le bail et reçoit son ACK **sans recommencer l'interpolation**.

## Concurrence blink / expression / suivi

Séparer le déplacement horizontal des tableaux de transition des paupières.
Le blink et son retour ne doivent jamais écraser x. MODE:TRACKING et GAZE ne
modifient ni blinkPhase ni les cibles de paupières. Le planificateur des
clignements continue indépendamment de l'activation du regard autonome.
Les expressions de priorité supérieure reprennent la main via INTERACTION ;
le contrôleur Python libère TRACKING avant EXPR/LOOK/BLINK explicites.
STOP est reconnu avant les autres instructions et supprime toute intention résiduelle.
La priorité conceptuelle est STOP > MANUAL > INTERACTION > TRACKING > IDLE ;
MANUAL et INTERACTION sont arbitrés par le Brain, pas par des servos concurrents.

## Bail et défaillances

Proposition : bail de TRACKING de **1000 ms**, renouvelé par GAZE valide.
Le Pi entretient la même position environ toutes les 350 ms si la cible est
immobile ; ces maintiens comptent dans son plafond de 8 Hz par défaut.
Sans renouvellement (Pi arrêté, USB perdu, ressources insuffisantes), revenir
progressivement au centre et à IDLE, avec blink indépendant. STOP invalide ce
retour automatique et ne peut être levé que par START explicite.
Ne pas restaurer un ancien GAZE après START ou une reconnexion.

## Validation requise avant autorisation de flash

1. Revoir cette spécification et confirmer l'orientation x caméra/mécanique.
2. Développer une nouvelle copie V0.5 en conservant la V0.4 inchangée.
3. Compiler pour Uno, mesurer RAM/flash et tester le parseur sans servo.
4. Obtenir l'accord explicite avant téléversement, port libéré du Brain.
5. Vérifier chaque borne prudente, centre, vitesse, expressions et blink simultané.
6. Tester STOP prioritaire, câble retiré, bail expiré et commandes invalides.
7. Vérifier par inspection et essai que le canal 3 n'est jamais commandé.
8. Autoriser séparément `hardware_authorized=true` et la sortie non simulée du Brain.

Le suivi physique continu reste volontairement indisponible tant que ces étapes
ne sont pas validées. Le mode simulé actuel est utilisable sans cette extension.
