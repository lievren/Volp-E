# Voix locale de Volp-E

Le Brain choisit `obsidienne_v4` si `local_voice_profile` est absent. Avec la base de 160 mots/minute du Pi, eSpeak NG utilise fr+m3 et un espacement de 1. Chaque bloc progressif reçoit une hauteur et un débit selon sa ponctuation finale. Une suspension utilise 29/110, une phrase de six mots au plus finissant par un point 26/112, les autres blocs 33/130. Le débit configuré multiplie ces vitesses par local_tts_rate/160.

Sur le Pi, le signal mono à 16 kHz reçoit un écho discret de 11 ms avant le calcul de l’ouverture de bouche. Le niveau cible à amplitude 100 est de 1066 RMS avec une crête maximale de 14000 sur 32768. Ce plafond numérique ne garantit pas une puissance électrique. Sans audioop, seul le timbre eSpeak est conservé. Le dictionnaire volpe/pronunciation.py corrige uniquement le texte lu.

Le profil classic conserve la voix française existante et son débit configuré. Le profil robot utilise fr+klatt3 avec une hauteur de 54 et ralentit de 5 mots/minute. Le profil robot_bright utilise fr+anikaRobot avec une hauteur de 49 et ralentit de 8 mots/minute. Vérifier les variantes installées avec espeak-ng --voices=variant avant activation.

Sur les profils robotiques, une question ajoute 6 points de hauteur et ralentit de 3 mots/minute. Une exclamation ajoute 4 points et accélère de 7 mots/minute. Seule la ponctuation finale de chaque bloc envoyé à eSpeak NG est prise en compte. Le texte, la mémoire et la synthèse cloud restent inchangés.

Comparer à niveau sonore égal avant de choisir. Les réglages de volume du ReSpeaker sont indépendants du profil. Le profil ne modifie ni le mixeur ALSA ni la sortie jack. Tester hors session, sauvegarder la configuration, puis relancer le Brain après modification. Pour revenir au réglage initial, rétablir classic. Ne pas relancer le Brain pendant une maintenance des servos.

Essai sur Pi 3A+ sans diffusion, une mesure par variante avec une courte phrase déclarative. Temps de synthèse de 85 ms pour classic, 106 ms pour robot et 77 ms pour robot_bright. Le niveau RMS brut est supérieur de 4,5 dB environ pour robot_bright face à classic sur cette phrase. Ces mesures ne prédisent pas la qualité perçue ni la puissance électrique du haut-parleur.
