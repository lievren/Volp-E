# Volp-E — diagnostic du XVF3800 en USB

Mesures sur le Pi 3A+, production inchangée. Capture locale de 60 s jetée immédiatement, sans transcription. Aucun changement de firmware, de paramètres DSP ni de calibration. Accès USB temporaire retiré après les essais.

## Configuration lue

- USB 2886:001a, VERSION 2.1.1, deux canaux 16 kHz S16_LE.
- Quatre entrées micro déclarées en carré, coordonnées ±33,3 mm sur chaque axe, z nul. Une référence distante déclarée. Ces lectures ne valident ni chaque capsule ni la présence effective d’une référence d’écho.
- AEC_FIXEDBEAMSONOFF 0, AEC_FIXEDBEAMSGATING 0, AUDIO_MGR_SELECTED_CHANNELS [3, 3].
- AEC_HPFONOFF 2, AEC_ASROUTONOFF 1, AUDIO_MGR_MIC_GAIN 90, PP_AGCONOFF 1, PP_AGCMAXGAIN 64, PP_AGCDESIREDLEVEL 0,0045. Valeurs brutes, sans conversion en dB.

## Observations

Les cinq premières secondes prévues en silence ont donné 17 indicateurs de parole sur 24 lectures complètes. La direction dominante du centre est proche de 228°. Les mesures latérales restent souvent similaires ou sautent entre des angles très éloignés. La caméra perd la cible sur plusieurs intervalles. Le faisceau libre varie, la sélection automatique revient fréquemment vers 228°. Aucun alignement fiable ne peut être déduit. Le VAD interne seul ne doit pas remplacer le filtre stéréo du Brain.

Les lectures DSP successives de paramètres différents renvoient parfois un statut 64 malgré une longueur correcte. Hors capture, une répétition de la même commande après 20 ms a réussi pour 60/60 lectures de mode fixe et géométrie. Pour les prochains diagnostics, vérifier taille et statut, répéter la commande identique avant de changer de paramètre, limiter les essais et rejeter les réponses incomplètes. Ce résultat ne prouve pas un défaut de la liaison USB et ne concerne pas nécessairement DOA_VALUE seul.

## Suite

Garder la priorité acoustique désactivée. Comparer silence et voix à position fixe avec puis sans animation. Répéter à plusieurs angles visibles, loin des surfaces réfléchissantes. Vérifier si la direction suit la rotation de la carte. Ne pas déduire un défaut matériel de ces seules mesures.

[Commandes officielles](https://github.com/respeaker/reSpeaker_XVF3800_USB_4MIC_ARRAY/blob/master/python_control/xvf_host.py) · [Versions USB](https://github.com/respeaker/reSpeaker_XVF3800_USB_4MIC_ARRAY/blob/master/xmos_firmwares/usb/readme.md)
