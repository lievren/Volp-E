# Déploiement Contrôle et suivi — 5 décembre 2026

Déployé avec l'accord du propriétaire sur le Raspberry Pi 3A+.
Release Core/Mobile : `f7a41a9adb1a9ab0322c`.
Archive SHA-256 : `e5102281057afd0ccfbf852f2d8e71ed48341346a2e8dcc295fca35042712404`.

## Modifications actives

- Quatrième onglet Contrôle : redémarrages Pi, Brain, bouche, vision et interface.
- Relais local root appartenant à root, socket Unix réservée au groupe renaud,
  opérations fixes, authentification HTTPS et CSRF, confirmations explicites.
- Profil `pi-core-companion-v12-fluid-gaze.json` : gain 1,5, vitesse 0,28,
  fréquence maximale 10 Hz, filtre 0,12 s, zone morte 0,008 et delta 0,003.
- Course autorisée inchangée : 1300–2200 µs, centre 1680 µs ; canal 3 exclu.
- Firmware V0.5 inchangé. La proposition 1100–2400 µs n'est pas activée.

## Vérifications réellement effectuées

Les 55 tests ciblés ont réussi sur le Pi avant activation. Configuration et
manifestes vérifiés ; unités systemd analysées avant installation.
STOP acquitté avant changement de services, puis STATUS:STOP vérifié après
reconnexion. Aucune commande de mouvement de test n'a été envoyée.

Un redémarrage réel de MouthEngine a été demandé par HTTPS avec une association
temporaire, révoquée après le test. L'action a été terminée et le PID de la bouche
est passé de 515 à 1552 ; les PID Core/Mobile/Vision sont restés identiques pendant
ce test. La bouche s'est reconnectée et ses accusés de rendu sont à nouveau frais.
Le compteur de commandes physiques du suivi reste nul depuis le déploiement.
Le microphone et les initiatives restent désactivés ; yeux en STOP.
La page HTTPS livre bien les quatre onglets. Les associations existantes sont conservées.

Mesure ponctuelle après le test : Coral 6,23 images/s, environ 167 Mo disponibles,
RSS Core 33 Mo, bouche 42,4 Mo, vision 15,5 Mo, interface 23,8 Mo. Le swap était
utilisé ; ces valeurs RSS ne représentent pas à elles seules tous les besoins
mémoire. Aucune mesure prolongée de FPS bouche ou de latence mécanique du nouveau
profil n'a été réalisée. Les limites et compteurs API sont conservés.

Pi, Brain, Vision et Mobile n'ont pas été redémarrés par les nouveaux boutons
pendant la validation ; seuls leurs appels simulés et protections sont testés.
Core et Mobile ont été redémarrés pour déployer la version, sans reboot du Pi.
L'appréciation physique du nouveau suivi reste à effectuer avec mécanismes dégagés.

## Retour arrière

Les anciennes unités sont conservées dans
`/home/volpe/volpe-v11-audit/control-fluid-preview/*.service.before` ; ancienne
release `2f569327132c8b83a300` et ancien profil sont conservés.
Avant restauration : arrêter les interactions et obtenir STOP, couper l'alimentation
des servos si un redémarrage risque de réinitialiser leurs liaisons USB.
Restaurer les deux unités depuis leurs copies `.before`, exécuter daemon-reload,
puis redémarrer Core et Mobile. Ne pas réactiver les mouvements automatiquement.
Le relais se désactive indépendamment avec `sudo systemctl disable --now volpe-control.socket`.
Conserver ses données d'audit ; aucune suppression de mémoire utilisateur nécessaire.

Rapport technique détaillé sur le Pi :
`/home/volpe/volpe-v11-audit/control-fluid-live-validation.json`.
