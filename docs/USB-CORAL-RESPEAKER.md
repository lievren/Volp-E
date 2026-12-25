# Lecture ReSpeaker pendant le suivi Coral

Pi 3A+, noyau 6.1.21-v8+, contrôleur dwc_otg, hub alimenté, Uno V0.14 et XVF3800 USB stéréo 16 kHz. La configuration décrite ici est spécifique au Pi testé.

## Symptômes et essai

Avec le masque 15, la sortie USB pouvait bloquer. Ouvrir le flux avant le Coral a permis la lecture, mais le Brain a perdu l’Uno avec EyesTimeoutError et le noyau a signalé un délai FSM NP. Vision arrêtée, les cinq STATUS pendant une lecture ont réussi.

Après sauvegarde du fichier de démarrage, le paramètre dwc_otg.fiq_fsm_mask=3 a été ajouté sur sa ligne unique. Ce réglage conserve les bits 0 et 1 du pilote et retire notamment le traitement FIQ des transferts isochrones haute vitesse. Voir le [pilote Raspberry Pi 6.1](https://github.com/raspberrypi/linux/blob/rpi-6.1.y/drivers/usb/host/dwc_otg/dwc_otg_driver.c#L1340-L1347). Vérifier /sys/module/dwc_otg/parameters/fiq_fsm_mask après redémarrage. Ne pas appliquer automatiquement sur une autre plateforme.

Le démarrage de la vision a été retardé manuellement pour l’essai. Une fois le Coral actif, dix lectures silencieuses successives ont abouti avec 372 images et 281 commandes, sans erreur de regard. Une phrase V4 était audible. Deux avertissements FSM NP ont été observés lors du redémarrage des services. Huit lectures silencieuses via AudioManager ont ensuite réussi sans nouvelle alerte. Un démarrage à froid complet et une endurance de plusieurs heures restent à contrôler.

## Validation depuis l’application

Lors du premier essai, le Brain a signalé des erreurs réseau pendant la transcription. Au second essai, deux réponses Obsidienne V4 ont été entendues sur le ReSpeaker. Le délai entre la fin de parole et le lancement de la lecture était de 4,41 s puis 3,14 s. En fin de session, le suivi était actif à 6,05 images/s, sans erreur de commande du regard. Le microphone était coupé.

Voir aussi le [diagnostic des faisceaux du XVF3800](DIAGNOSTIC-XVF3800.md). La localisation acoustique reste à reprendre après assemblage du châssis.

## Exploitation

La configuration audio_output_device utilise plughw:CARD=Array,DEV=0. Le Brain vérifie la carte et les contrôles PCM, limite les crêtes avant l’analyse pour la bouche et restaure les deux réglages du mixeur après chaque lecture. Après un arrêt forcé ou une déconnexion, vérifier les niveaux avec amixer -c Array scontents avant de reprendre. Une limite de crête numérique ne constitue pas une protection thermique du haut-parleur.

Surveiller les compteurs de /gaze/state, la fraîcheur des images, les retours de lecture et journalctl -k -b. Surveiller aussi la température, les erreurs ALSA et la disponibilité de l’application. Les mesures durant la maintenance ne démontrent pas que tous les hubs ou toutes les charges seront stables.

## Retour arrière

Hors conversation et servos hors tension, rétablir audio_output_device à plughw:CARD=Headphones,DEV=0 dans le fichier de configuration actif et relancer le Brain. Rétablir la version précédente du code si nécessaire avec tools/pi_audit_deploy.py --rollback et le répertoire de sauvegarde correspondant. Le déploiement des services ne restaure pas le JSON.

Pour annuler le réglage du pilote, vérifier que /boot/cmdline.txt ne diffère de /boot/cmdline.volpe-before-usb.bak que par le paramètre ajouté, retirer uniquement celui-ci et redémarrer après autorisation. Le réglage précédent peut réintroduire le blocage. Éviter alors la lecture sur Array avec la vision active.
