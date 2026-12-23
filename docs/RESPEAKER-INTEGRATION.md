# ReSpeaker XVF3800 — intégration préparée, matériel non connecté

Aucun pilote, firmware ou périphérique audio n'est modifié pendant cet audit. Le microphone USB et le jack actuels restent utilisés. La carte ReSpeaker physiquement disponible doit être identifiée précisément lors de la prochaine session.

Selon la [documentation Seeed](https://wiki.seeedstudio.com/respeaker_xvf3800_introduction/), le XVF3800 fournit un traitement de réseau de quatre microphones : réduction de bruit, formation de faisceau, VAD, AGC et annulation d'écho. Ces capacités annoncées ne prouvent pas leurs performances dans le robot. La [FAQ officielle](https://wiki.seeedstudio.com/respeaker_xvf3800_faq/) demande de vérifier variante, version et mode USB/I²S. Ne pas flasher une version supposée USB à l'aveugle.

## Architecture réutilisée

AudioManager possède déjà l'abstraction de capture PCM, un périphérique ALSA configurable, WebRTC VAD et un fournisseur STT indépendant. Garder les trames 16 kHz mono S16_LE de 20 ms côté Brain. Utiliser un nom de carte ALSA stable (`plughw:CARD=IDENTIFIANT,DEV=0`) vérifié avec `arecord -l/-L` et `aplay -l/-L`, jamais un numéro de carte figé. `tools/pi_audit.py` conserve l'inventaire historique, `tools/pi_runtime_audit.py` ajoute l'état des modules. Un périphérique ressemblant par son nom ne doit pas être sélectionné automatiquement.

Le canal USB traité devra être identifié avec les capacités réelles de la carte ; ne pas envoyer tous les microphones bruts au cloud. Faire un premier essai WAV local volontaire avant STT. Vérifier gain, saturation, bruit des servos, coupure micro et reconnexion. Puis tester l'AEC avec le son de référence émis sur le chemin pris en charge par le ReSpeaker ; laisser le jack Pi sans référence peut empêcher une annulation correcte. Ne pas activer le barge-in ni réduire le délai anti-écho avant cette validation.

Les réglages DSP optionnels doivent passer par un adaptateur limité avec disponibilité explicite ; leur absence doit laisser fonctionner le périphérique ALSA actuel. La direction acoustique pourra donner une priorité horizontale à une cible visuelle, avec durée de validité et confiance. Elle ne fournit pas à elle seule la hauteur d'un visage ni l'identité d'une personne.

## Haut-parleurs et alimentation

Les futurs 2 × 4 Ω / 2,5 W sont des charges passives. La documentation présente une sortie casque 3,5 mm et une interface haut-parleur JST ; elle ne justifie pas de brancher arbitrairement deux charges en parallèle ni une puissance stéréo précise. Vérifier la variante, le brochage, la charge admissible et le besoin d'un amplificateur approprié avant tout câblage. Aucune puissance acoustique, compatibilité électrique ou capacité d'alimentation du hub n'est validée ici.

## Recette suivante

1. Identifier carte/mode/firmware sans flash ; relever USB et capacités ALSA avant/après branchement autorisé.
2. Tester capture seule en fichier temporaire choisi, suppression à la demande, mesure CPU/RAM.
3. Tester sortie à faible volume, puis AEC avec vraie référence, parole à 50 cm/1 m et moteurs actifs.
4. Reconnexion USB, arrêt immédiat, appareil absent au démarrage : retour contrôlé au profil actuel.
5. Autoriser ensuite un court échange cloud, comparer médiane/p95 et erreurs VAD avec le profil actuel.

Aucun abonnement ni paquet de traitement neuronal supplémentaire n'est requis par cette préparation.
