"""Administrative tab: explicit, authenticated, never tied to Brain availability."""
SCRIPT=r'''
const CONTROL_LABELS={pi:'Raspberry Pi',brain:'Brain Embedded',mouth:'MouthEngine',vision:'Vision / Coral',mobile:'Interface mobile',shutdown:'Extinction de Volp-E'};
const CONTROL_POWER_OFF=new Set(['pi','brain','vision']);let controlBusy=false,controlDue=0,controlState=null,controlReading=false,controlRequestId=null;
Object.assign(ERROR_LABELS,{control_not_installed:'Le relais de contrôle système n’est pas encore installé.',control_https_required:'Utilise l’interface HTTPS associée pour ces commandes.',control_unavailable:'Le relais système ne répond pas. Vérifie son état avant toute nouvelle demande.',control_busy:'Un redémarrage est déjà en cours ou programmé.',control_rate_limited:'Trop de demandes de redémarrage. Attends une minute.',control_id_conflict:'Cette demande a déjà été utilisée pour une autre action.',control_power_off_required:'Confirme que l’alimentation des servos est coupée avant ce redémarrage.',control_schedule_failed:'Le redémarrage n’a pas pu être programmé.',control_invalid_request:'La demande de redémarrage est invalide.',control_peer_invalid:'Le relais local ne peut pas être vérifié.'});
let shutdownId=null,shutdownPending=false,shutdownAttemptAt=0;
function shutdownNotice(power){
 if(!power?.active)return '';
 if(power.phase==='error'&&power.failure==='shutdown_servo_stop_unconfirmed')
  return 'Extinction interrompue. L’Arduino n’a pas confirmé l’arrêt des servos. Garde le Pi alimenté, vérifie la liaison USB puis confirme une nouvelle tentative dans Contrôle.';
 if(power.phase==='error'||power.phase==='latched')
  return 'Extinction interrompue. Les mouvements restent verrouillés. Garde le Pi alimenté et vérifie les actions récentes dans Contrôle.';
 if(power.phase==='prepared')return 'Servos arrêtés. Extinction du Raspberry non confirmée.';
 return 'Préparation de l’extinction. Les interactions sont suspendues.';
}
function canRetryShutdown(power){
 return power?.phase==='error'&&power.failure==='shutdown_servo_stop_unconfirmed';
}
function controlButtons(){const busy=(controlState?.jobs||[]).some(j=>['scheduled','running','reboot_requested','poweroff_requested'].includes(j.status));const ready=controlState?.available&&auth?.required&&auth?.authenticated;for(const button of document.querySelectorAll('[data-restart]'))button.disabled=controlBusy||busy||!ready;const power=last?.power;
 $('poweroff').textContent=canRetryShutdown(power)?'Réessayer l’extinction':'Éteindre Volp-E';
 $('poweroff').disabled=controlBusy||busy||shutdownPending||!ready||!!(power?.active&&!canRetryShutdown(power))}
function renderControl(state){controlState=state;$('control-state').textContent=state.available?'Contrôle système disponible':ERROR_LABELS[state.reason]||'Contrôle système indisponible';
 const jobs=document.createElement('div');for(const job of state.jobs||[]){const p=document.createElement('p');const names={scheduled:'Programmé',running:'En cours',reboot_requested:'Redémarrage demandé',poweroff_requested:'Extinction demandée',power_cycle_observed:'Nouveau démarrage observé',unconfirmed:'Résultat non confirmé',completed:'Commande terminée',failed:'Échec',interrupted:'Interrompu'};p.textContent=new Date(job.at*1000).toLocaleTimeString('fr-FR')+' · '+(CONTROL_LABELS[job.target]||job.target)+' · '+(names[job.status]||job.status)+(job.error?' · '+job.error:'');jobs.append(p)}if(!jobs.childNodes.length){const p=document.createElement('p');p.textContent='Aucune action récente.';jobs.append(p)}$('control-jobs').replaceChildren(jobs);const jobsList=state.jobs||[];
 const failed=jobsList.find(j=>j.request_id===shutdownId&&['failed','interrupted','unconfirmed','power_cycle_observed'].includes(j.status));
 const running=jobsList.some(j=>j.target==='shutdown'&&['scheduled','running','poweroff_requested'].includes(j.status));
 if(!running&&!shutdownId)shutdownPending=false;
 if(shutdownPending&&shutdownId&&Date.now()-shutdownAttemptAt>10000&&!(state.jobs||[]).some(j=>j.request_id===shutdownId))shutdownPending=false;if(failed){shutdownPending=false;shutdownId=null;$('poweroff-message').textContent=ERROR_LABELS[failed.error]||'Extinction non confirmée.'}if(!running&&last?.power?.active&&last.power.phase!=='prepared')$('poweroff-message').textContent=shutdownNotice(last.power);
 if(running){shutdownPending=true;$('poweroff-message').textContent='Arrêt en cours. La perte de connexion ne confirme pas la fin de l’extinction. Attends la fin de la séquence d’arrêt et vérifie physiquement le Pi avant de retirer son alimentation.'}controlButtons()}
async function refreshControl(force=false){if(selectedTab!=='control'||controlBusy||controlReading||(!force&&Date.now()<controlDue))return;controlDue=Date.now()+5000;
 if(!auth?.authenticated){$('control-state').textContent='Associe cet appareil depuis Conversation pour accéder aux commandes.';controlState=null;controlButtons();return}
 controlReading=true;try{renderControl(await request('/system/state'))}catch(e){controlState=null;$('control-state').textContent=e.message;controlButtons()}finally{controlReading=false}}
function selectRestart(target){controlRequestId=crypto.randomUUID().replaceAll('-','');$('restart-target').value=target;$('restart-name').textContent=CONTROL_LABELS[target];$('restart-confirm').checked=false;$('restart-power').checked=false;$('restart-power-row').hidden=!CONTROL_POWER_OFF.has(target);$('restart-confirmation').hidden=false;$('restart-apply').disabled=true;$('control-message').textContent='';}
function restartReady(){$('restart-apply').disabled=controlBusy||!$('restart-confirm').checked||(CONTROL_POWER_OFF.has($('restart-target').value)&&!$('restart-power').checked)}
for(const button of document.querySelectorAll('[data-restart]'))button.onclick=()=>selectRestart(button.dataset.restart);
$('restart-confirm').onchange=restartReady;$('restart-power').onchange=restartReady;$('restart-cancel').onclick=()=>{$('restart-confirmation').hidden=true};
$('restart-apply').onclick=async()=>{if($('restart-apply').disabled)return;const target=$('restart-target').value;const requestId=controlRequestId;controlBusy=true;controlButtons();restartReady();
 try{const result=await request('/system/control',{target,request_id:requestId,confirmed:true,power_off_confirmed:$('restart-power').checked});$('control-message').textContent=(CONTROL_LABELS[target]||target)+' : demande '+(result.duplicate?'déjà prise en compte.':'programmée. Une coupure de connexion est attendue.');$('restart-confirmation').hidden=true}
 catch(e){$('control-message').textContent=e.message+' Une réponse perdue ne prouve pas l’annulation : consulte les actions récentes avant de réessayer.'}
 finally{controlBusy=false;controlButtons();restartReady();refreshControl(true)}};
$('control-refresh').onclick=()=>refreshControl(true);
ERROR_LABELS.control_prepare_failed='L’arrêt sécurisé n’a pas été confirmé : les interactions peuvent rester bloquées. Vérifie le robot avant de réessayer.';
ERROR_LABELS.shutdown_in_progress='Les interactions sont verrouillées. Consulte l’état de l’extinction dans Contrôle.';
$('poweroff').onclick=()=>{$('poweroff-apply').disabled=false;shutdownId=shutdownId||crypto.randomUUID().replaceAll('-','');$('poweroff-confirmation').hidden=false};
$('poweroff-cancel').onclick=()=>{$('poweroff-confirmation').hidden=true};
$('poweroff-apply').onclick=async()=>{
 if(controlBusy||shutdownPending||!shutdownId)return;
 controlBusy=true;shutdownPending=true;shutdownAttemptAt=Date.now();controlButtons();$('poweroff-apply').disabled=true;
 try{await request('/system/control',{target:'shutdown',request_id:shutdownId,confirmed:true,power_off_confirmed:false});$('poweroff-confirmation').hidden=true;$('poweroff-message').textContent='Arrêt demandé. La liaison va être interrompue ; cela ne prouve pas que l’extinction est terminée. Vérifie physiquement la fin de l’arrêt avant de retirer l’alimentation.'}
 catch(e){$('poweroff-message').textContent=e.message+' Vérifie les actions récentes : une réponse perdue ne prouve pas l’annulation.'}
 finally{controlBusy=false;controlButtons();refreshControl(true)}
};
'''
