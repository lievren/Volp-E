@echo off
echo Configuration Wi-Fi Samsung sur Volp-E. Le mot de passe sera masque.
echo Modele : adapter le compte et les chemins a votre installation.
echo Ferme d'abord toute conversation vocale depuis la telecommande.
ssh -t -o HostKeyAlias=volpe.local -o StrictHostKeyChecking=yes -o ConnectTimeout=10 volpe@volpe.local "sudo -n python3 /home/volpe/volpe-v11-audit/pi_hotspot_setup.py --prepare --state /home/volpe/volpe-embedded/mobile/wifi"
pause
