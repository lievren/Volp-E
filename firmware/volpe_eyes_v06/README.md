# Eyes V0.6 — course horizontale 1100–2400 µs

Candidat compilé pour Uno, non téléversé sans confirmation explicite.
Seules les deux bornes horizontales et les bannières V0.6 changent par rapport
à V0.5. Centre 1680 µs, paupières, interpolation, accélération, STOP et bail
de suivi inchangés. Les seuls canaux actifs restent 0,1,2,4,5 ; jamais le canal 3.

L'utilisateur demande cette course. Elle dépasse les anciennes bornes mesurées
1200–2320 µs ; 1100–2400 ne représente pas une calibration mécanique vérifiée.
Les limites firmware sont des bornes absolues, pas une marge mécanique mesurée.
Le profil Python `v06-expanded` requiert exactement Eyes `0.6`, safe_min_us 1100
et safe_max_us 2400 ; les anciennes mesures sont conservées comme historique.
Le défaut reste V0.5/1300–2200. Une bannière incompatible interdit la connexion.

Procédure : STOP confirmé, micro et suivi coupés, propriétaire du port arrêté,
sauvegarde V0.5, flash du binaire vérifié uniquement après accord. Vérifier
VERSION/CAPS/STATUS et STOP avant START. Premier test à amplitude réduite,
progression surveillée vers les extrémités et STOP final ; ne pas reprendre le
suivi permanent avant retour visuel. La modification élargit également les
positions LOOK/IDLE utilisant les bornes horizontales : vérifier ces modes.

Compilation Uno : 14 144 octets flash (43 %), 810 octets RAM statique (39 %),
1 238 octets libres hors pile/allocations. Le test C++ avec PCA9685 inerte exerce
le suivi, les limites, les clignements, l'expiration et STOP ; il ne valide pas
les butées physiques.
