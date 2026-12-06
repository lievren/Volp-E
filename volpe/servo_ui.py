"""Manual maintenance controls; visiting this tab never sends a hardware intent."""
SCRIPT=r'''
function servoButtons(){
 const connected=online&&auth?.authenticated,h=last?.health,maintenance=last?.servos?.active;
 $('servo-neutral').disabled=pending||!connected||last?.servos?.neutral_supported===false||!$('servo-clear').checked||last?.sleep?.active||last?.session.active||h?.listening.microphone_enabled||h?.listening.output_busy||h?.state!=='idle';
 $('servo-release').disabled=!auth?.authenticated;
 $('servo-finish').disabled=pending||!connected||!maintenance||last?.servos?.neutral_supported===false;
 $('servo-voice-stop').disabled=!auth?.authenticated;
}
function renderServos(s){
 const state=s.servos||{},labels={off:'Mode entretien inactif',positioning:'Retour au neutre en cours',holding:'Neutre demandé — maintien actif',released:'STOP confirmé — impulsions coupées',stop_requested:'Arrêt demandé',needs_check:'Entretien conservé après redémarrage — vérifie les mécanismes',error:'État à vérifier'};
 $('servo-axes').textContent=state.vertical_enabled?'Le retour au neutre inclut l’axe vertical calibré à 1480 µs. Attends la fin du centrage avant toute manipulation.':'Le canal 3 reste désactivé hors calibration.';
 $('servo-status').textContent=labels[state.phase]||'État non renseigné';
 $('servo-connection').textContent='Arduino : '+(s.eyes.connection==='connected'?'connecté':s.eyes.connection==='simulated'?'simulation':s.eyes.connection==='disabled'?'désactivé':'connexion à la demande')+' · mode '+(s.eyes.mode||'non confirmé');
 $('servo-context').textContent=s.eyes.connection==='disabled'?'Commande matérielle temporairement désactivée. Garde les servos hors tension jusqu’à validation de la liaison USB.':s.session.active||s.health.listening.microphone_enabled?'Arrête la conversation avant le retour au neutre.':state.active?'Les conversations et le suivi sont suspendus jusqu’à la sortie du mode entretien.':'Aucun mouvement ne sera envoyé en ouvrant cet onglet.';
 if(state.last_error)$('servo-message').textContent=ERROR_LABELS[state.last_error]||'L’état des servos doit être vérifié. Utilise STOP si nécessaire.';
 servoButtons();
}
$('servo-clear').onchange=servoButtons;
$('servo-neutral').onclick=()=>{const clear=$('servo-clear').checked;$('servo-clear').checked=false;if(clear)command('/servos/control',{action:'neutral',mechanisms_clear:true})};
$('servo-release').onclick=()=>command('/servos/control',{action:'release'},true);
$('servo-finish').onclick=()=>command('/servos/control',{action:'finish'});
$('servo-voice-stop').onclick=()=>command('/conversation/stop',{},true);
'''
