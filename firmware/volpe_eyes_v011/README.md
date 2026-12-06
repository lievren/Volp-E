# Eyes V0.11 — test temporaire des quatre paupières

**Candidat non flashé. Aucun nouveau mouvement réel effectué.**
Le robot conserve V0.10 en STOP. L'accord de flash et la confirmation des servos
hors tension sont nécessaires avant installation, puis accord de remise sous
tension pour l'essai. Les limites normales et les gains de suivi restent identiques.

`LIDCAL:CAPS` confirme `OK:LIDCAL:BOUNDED_100_V1`.
`LIDCAL:BEGIN` ne fonctionne qu'en STOP, sans calibration 3 active. Il place
uniquement les canaux 1,2,4,5 au repos connu. Les axes 0/3 restent désactivés.
`LIDCAL:OPEN:0` ouvre jusqu'au maximum normal effectif ; `OPEN:10` à `OPEN:100`
ajoutent jusqu'à 100 µs d'ouverture, dans le sens propre à chaque moteur.
Ce ne sont pas des augmentations numériques identiques de PWM : ouverture
croissante sur 1/5, décroissante sur 2/4. Les quatre reçoivent la même extension.

La commande fixe une cible ; le firmware progresse au plus de 2 µs/20 ms
(100 µs/s), sans rattrapage de retard. Variation de consigne limitée à 10 µs
par commande et 100 ms minimum entre variations. `LIDCAL:KEEP` renouvelle un
bail de deux secondes ; durée totale maximale 30 s. `LIDCAL:REST` revient au
repos avec la même vitesse. STOP libère les six sorties. Les animations et
commandes normales sont bloquées pendant l'essai, sans reprise automatique.

Les extrémités dépendent du calcul réel `valeurServo(i, .85)` (arrondi flottant
vers l'entier) ; elles ne sont jamais copiées dans les calibrations permanentes.
Le franchissement des anciens repères mécaniques est **expérimental** : une
limite électrique ou un arrêt logiciel ne détecte pas un contact mécanique.
L'opérateur doit observer et pouvoir couper l'alimentation des servos.

Outil de diagnostic, simulation par défaut :

```sh
python3 -m volpe.lid_diagnostic --extra 100
```

Après flash approuvé, Core arrêté et mécanismes dégagés, la variante matérielle
demande explicitement `--hardware --mechanisms-clear --config CHEMIN_V011`.
Pas d'option de canal arbitraire ni de PWM brut. Le diagnostic ouvre progressivement
les quatre ensemble, revient au repos, puis confirme STOP même à l'interruption.
Le cerveau garde l'exclusivité série en fonctionnement normal ; il faut le
redémarrer après un diagnostic matériel, toujours avec START automatique désactivé.
