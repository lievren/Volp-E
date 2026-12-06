# Suivi plus réactif et proposition de course

Le 5 décembre 2026, le profil Pi utilise déjà 100 % de la plage autorisée.
La petite amplitude sur de petits déplacements caméra ne provient donc pas d'un
palier de mise en service resté à 10 ou 25 %. Le profil reste lent : 0,12 course
normalisée/s et 5 commandes/s, contre une vitesse maximale Arduino de 0,35
course normalisée/s. Le détecteur Coral existant fournit environ 6,23 images/s.

## Profil préparé sans modification du firmware

| Paramètre | Actuel | Nouveau |
| --- | ---: | ---: |
| Sensibilité caméra | ×1 | ×1,5 |
| Vitesse maximale de consigne | 0,12 course/s | 0,28 course/s |
| Fréquence maximale | 5 Hz | 10 Hz |
| Filtre temporel | 0,20 s | 0,12 s |
| Zone morte | 0,004 | 0,008 |
| Écart minimal de commande | 0,002 | 0,003 |
| Plage firmware | 1300–2200 µs | inchangée |
| Centre | 1680 µs | inchangé |

Le gain amplifie la direction autour du centre avant saturation entre 0 et 1,
puis applique le palier d'amplitude autorisé. L'inversion horizontale actuelle
est conservée. Une zone morte un peu plus large évite que le gain amplifie chaque
petite fluctuation. Aucun second détecteur, aucune commande par image ni commande
du canal 3. Le firmware conserve PWM, accélération et limites ; sa vitesse
maximale n'est pas modifiée. STOP et les modes prioritaires restent inchangés.

Simulation avec le même tracker et 6,2 détections/s, 60 secondes, zéro commande
matérielle :

| Mesure calculée | Actuel | Nouveau |
| --- | ---: | ---: |
| Plage estimée sur la trajectoire | 1545–1865 µs | 1476–1959 µs |
| Erreur moyenne normalisée caméra | 0,0292 | 0,0142 |
| Intentions générées | 228 | 390 |
| Vitesse maximale observée | 0,12 | 0,28 |

Ce ne sont pas des mesures physiques de vitesse, latence ou précision des servos.
Le fichier simulé est `var/deployment/gaze-fluidity-simulation.json`.
Les tests couvrent centre asymétrique, saturation, sensibilité, vitesse et débit
maximal. L'essai matériel du nouveau profil attend une validation distincte,
avec arrêt final et mécanismes dégagés.

## Proposition 1100–2400 µs : inactive

L'utilisateur choisit de préparer cette course, sans l'activer. Le diff
`firmware/proposals/eyes-v06-1100-2400.patch` est destiné à une COPIE candidate
du firmware, pas au fichier V0.5 fonctionnel. Il modifie seulement les bornes du
canal horizontal de 1300/2200 à 1100/2400 et distingue une version candidate V0.6.
Le centre, les paupières, leurs calibrations, leurs animations et l'exclusion
du canal 3 restent identiques.

**Les anciennes bornes mécaniques connues étaient 1200–2320 µs** : la proposition
les dépasse de 100 µs à gauche et 80 µs à droite. Le décalage théorique de ces
anciennes bornes par ±200 donnerait 1000–2520 µs, mais il ne constitue PAS une
nouvelle calibration mesurée ou validée. Une marge sur des bornes non mesurées
n'est pas une preuve de sécurité mécanique.

Aucun flash, test pleine course ou nouvelle borne active n'est autorisé par la
seule préparation. Le driver actuel n'accepte pas encore la bannière V0.6 :
compatibilité hôte, vérification de compilation, sauvegarde V0.5 et validation
mécanique progressive restent des prérequis avant une éventuelle autorisation
séparée de téléversement. Le diff n'est pas inclus dans le paquet embarqué.
