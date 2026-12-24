# ReSpeaker XVF3800 — écoute avec les yeux animés

Au début d’une session demandée dans l’application, le Brain vérifie la carte ALSA Array et son identifiant USB 2886:001a. Avec les yeux physiques, il privilégie hw:CARD=Array,DEV=0 en stéréo S16_LE à 16 kHz. Si elle manque ou si listening.prefer_respeaker vaut false, il utilise le micro configuré et immobilise les yeux pendant l’écoute. Après une déconnexion en cours de session, il tente de retrouver la même carte. Pour revenir au profil précédent, arrêter la session, désactiver cette préférence et relancer le Brain.

Le filtre compare les deux canaux par trames de 20 ms avec WebRTC VAD et un seuil d’énergie adaptatif, relevé lors des mouvements récents. Il décide quand transmettre la parole du premier canal. Il ne retire pas le bruit présent dans une phrase. Le Brain garde 400 ms en mémoire avant détection et attend 800 ms de silence en fin de phrase. La sortie reste sur le jack du Pi.

## Mesures sur le Pi 3A+

Avec accord de la personne présente et hors session, lancer depuis la version installée avec le Python du Brain :

    PYTHONPATH=. python -B tools/pi_respeaker_probe.py --local-30s

Deux essais locaux de 30 s sans fichier audio ni transcription, yeux animés. En silence, 8 segments par canal brut et aucun après filtrage. Avec parole à 50 cm, 7 et 6 segments bruts, 4 après filtrage. Ces compteurs ne prouvent pas que chaque phrase a été correctement découpée. La sonde impose le seuil de mouvement en permanence et utilise 200 ms avant détection et 600 ms de silence. Vérifier séparément le mode Continu en conditions réelles.
Selon la [documentation Seeed](https://wiki.seeedstudio.com/respeaker_xvf3800_introduction/), le XVF3800 fournit un traitement de réseau de quatre microphones : réduction de bruit, formation de faisceau, VAD, AGC et annulation d'écho. Ces capacités annoncées ne prouvent pas leurs performances dans le robot. La [FAQ officielle](https://wiki.seeedstudio.com/respeaker_xvf3800_faq/) demande de vérifier variante, version et mode USB/I²S. Ne pas flasher une version supposée USB à l'aveugle.

Les réglages DSP optionnels doivent passer par un adaptateur limité avec disponibilité explicite ; leur absence doit laisser fonctionner le périphérique ALSA actuel. La direction acoustique pourra donner une priorité horizontale à une cible visuelle, avec durée de validité et confiance. Elle ne fournit pas à elle seule la hauteur d'un visage ni l'identité d'une personne.

## Haut-parleurs et alimentation

Les futurs 2 × 4 Ω / 2,5 W sont des charges passives. La documentation présente une sortie casque 3,5 mm et une interface haut-parleur JST ; elle ne justifie pas de brancher arbitrairement deux charges en parallèle ni une puissance stéréo précise. Vérifier la variante, le brochage, la charge admissible et le besoin d'un amplificateur approprié avant tout câblage. Aucune puissance acoustique, compatibilité électrique ou capacité d'alimentation du hub n'est validée ici.
