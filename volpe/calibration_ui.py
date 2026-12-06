"""Manual calibration panel; no held-key repeat, sweep, or persisted live session."""
HTML='''<section id="calibration-panel" class="card" role="tabpanel" aria-labelledby="tab-calibration" hidden>
<style>.cal-live{position:sticky;top:0;z-index:3;background:#111e25;border-bottom:1px solid #3a535e;padding:8px 0 12px}.cal-live p:empty{display:none}.cal-live-actions{display:flex;gap:8px;flex-wrap:wrap}.cal-live-actions button{flex:1}.cal-live-actions .emergency{margin:0;width:auto}</style>
<h1>Calibration des moteurs</h1><div class="cal-live"><p id="cal-state" role="status">Vérification…</p><p id="cal-position">Aucune impulsion demandée.</p>
<p id="cal-help" role="status"></p><p id="cal-message" class="error-detail" role="alert"></p>
<div class="cal-live-actions"><button id="cal-stop" class="emergency" disabled>STOP — couper les impulsions</button><button id="cal-recover" class="secondary" disabled>Arrêter et débloquer l’onglet</button></div></div>
<p><strong>Canal 3, regard vertical</strong>. Les autres servos restent arrêtés pendant la calibration. Aucun balayage automatique. Enregistrer conserve les mesures ; leur application aux mouvements normaux nécessite un profil de firmware correspondant.</p>
<p>Les valeurs sont des <strong>consignes sans retour de position</strong>. L’enveloppe 500–2500 µs n’est pas une course mécanique sûre. Ne cherche jamais une butée en forçant.</p>
<label>Première impulsion choisie (µs)<input id="cal-initial" type="number" min="500" max="2500" step="1" inputmode="numeric" placeholder="À choisir, aucune valeur appliquée par défaut"></label>
<p class="note">1500 µs est une valeur conventionnelle pour certains servos, pas un neutre garanti. Le premier positionnement peut être brusque.</p>
<label><input id="cal-unloaded" type="checkbox"> Le servo est désaccouplé, ou le mécanisme est déjà placé à une impulsion connue et vérifiée. Il est dégagé et je suis prêt à couper son alimentation.</label>
<div class="controls"><button id="cal-begin" disabled>Commencer la calibration isolée</button></div>
<div class="controls">
<button data-cal-step="-50" disabled>−50 µs</button><button data-cal-step="-10" disabled>−10 µs</button><button data-cal-step="-5" disabled>−5 µs</button><button data-cal-step="-1" disabled>−1 µs</button>
<button data-cal-step="1" disabled>+1 µs</button><button data-cal-step="5" disabled>+5 µs</button><button data-cal-step="10" disabled>+10 µs</button><button data-cal-step="50" disabled>+50 µs</button></div>
<p>±50 µs progresse en cinq petits pas de 10 µs. STOP peut interrompre la progression. Après STOP, remonte le palonnier hors tension dans sa position neutre ; une validation mécanique progressive restera nécessaire.</p>
<div class="controls"><button data-cal-mark="minimum_us" disabled>Mémoriser le minimum PWM</button><button data-cal-mark="centre_us" disabled>Mémoriser le neutre</button><button data-cal-mark="maximum_us" disabled>Mémoriser le maximum PWM</button></div>
<p id="cal-marks"></p><p>Les repères de travail sont conservés entre les sessions.</p><button id="cal-clear" disabled>Effacer les repères de travail</button><label><input id="cal-save-confirm" type="checkbox"> J’ai vérifié ces trois positions et conservé une marge avant les butées.</label>
<button id="cal-save" disabled>Enregistrer les trois valeurs</button><p id="cal-saved"></p>
<p id="cal-remaining"></p><p class="note">Quitter cet onglet, masquer l’application ou perdre la connexion arrête le maintien. Sans confirmation reçue, le firmware coupe le canal 3 en deux secondes. La durée maximale figure ci-dessus. STOP coupe le couple : soutiens les pièces si nécessaire.</p>
</section>'''

SCRIPT=r'''
let calSession=null,calState=null,calBusy=false,calDue=0,calStepDue=0,calReading=false,calKeepPromise=null,calEpoch=0,calLastAck=0,calOnline=false,calRecovering=false;
Object.assign(ERROR_LABELS,{calibration_firmware_required:'La calibration nécessite le firmware Eyes V0.7 validé et installé.',calibration_busy:'Une calibration est déjà en cours. Arrête-la avant de changer de mode.',calibration_expired:'Session expirée : le maintien est coupé par le firmware. Recommence avec le servo désaccouplé.',calibration_session_invalid:'Cette page ne possède plus la session de calibration.',calibration_sequence:'Étape périmée : aucune répétition automatique. Arrête et vérifie la position.',calibration_marks_invalid:'Il faut trois positions distinctes dans l’ordre minimum < neutre < maximum.',calibration_unconfirmed:'Position non confirmée. Coupe l’alimentation des servos si un maintien subsiste.'});
function calButtons(){const ready=calOnline&&auth?.authenticated&&!calBusy&&!calRecovering&&(typeof last==='undefined'||!last?.sleep?.active),supported=calState?.supported;
 $('cal-begin').disabled=!ready||!supported||calState?.active||!$('cal-unloaded').checked||!$('cal-initial').validity.valid||$('cal-initial').value==='';
 $('cal-stop').disabled=!auth?.authenticated;
 $('cal-recover').disabled=calRecovering;
 $('cal-clear').disabled=!ready||!supported||calState?.active;
 for(const b of document.querySelectorAll('[data-cal-step],[data-cal-mark]'))b.disabled=!ready||!calSession||!calState?.active||(b.dataset.calStep&&Date.now()<calStepDue);
 const m=calState?.marks||{};$('cal-save').disabled=!ready||!calSession||!calState?.active||!$('cal-save-confirm').checked||!(m.minimum_us<m.centre_us&&m.centre_us<m.maximum_us);
 $('cal-help').textContent=calRecovering?'Arrêt et vérification en cours…':!auth?.authenticated?'Associe cet appareil depuis Conversation.':!calOnline?'Liaison de calibration à vérifier : utilise « Arrêter et débloquer ».':calBusy?'Commande en cours ; STOP reste disponible.':!supported?'La calibration n’est pas disponible avec ce firmware.':calState?.active?(calSession?'Utilise les petits pas puis mémorise les positions.':'Cette session appartient à une autre page. Utilise « Arrêter et débloquer » pour la reprendre ici.'):!$('cal-initial').value?'Indique la première impulsion, puis confirme la préparation mécanique.':!$('cal-initial').validity.valid?'La première impulsion doit être un entier entre 500 et 2500 µs.':!$('cal-unloaded').checked?'Pour recommencer sans recharger : coche à nouveau la confirmation de préparation mécanique, puis appuie sur Commencer.':'Prêt : appuie sur Commencer pour une nouvelle session. Les repères sont conservés.';
 $('cal-begin').textContent=calState?.commanded_us!==null&&calState?.commanded_us!==undefined?'Recommencer une session':'Commencer la calibration isolée'}
function calRender(s){calOnline=true;if(calState?.active&&!s.active){$('cal-unloaded').checked=false;$('cal-save-confirm').checked=false}calState=s;if(!s.active)calSession=null;
 $('cal-state').textContent=!s.supported?'Firmware V0.7 requis — aucun déplacement possible actuellement.':s.active?'Calibration isolée active':'Calibration arrêtée — aucune reprise automatique.';
 $('cal-position').textContent=typeof s.commanded_us==='number'?'Dernière consigne acquittée : '+s.commanded_us+' µs (position physique non mesurée).':'Aucune impulsion demandée.';
 $('cal-marks').textContent=Object.entries(s.marks||{}).map(([k,v])=>({minimum_us:'Minimum',centre_us:'Neutre',maximum_us:'Maximum'})[k]+' : '+v+' µs').join(' · ');
 $('cal-remaining').textContent='Durée maximale : '+Math.round((s.session_max_seconds||600)/60)+' min'+(s.active?' · temps restant : '+Math.floor(s.remaining_seconds/60)+':'+String(s.remaining_seconds%60).padStart(2,'0'):'');
 const saved=s.saved;$('cal-saved').textContent=(saved?'Valeurs enregistrées : '+saved.minimum_us+' / '+saved.centre_us+' / '+saved.maximum_us+' µs. ':'Aucune calibration enregistrée. ')+(s.normal_motion_enabled?'Axe vertical disponible dans les modes normaux. Enregistrer ne modifie pas le profil actif.':'Axe vertical limité à la calibration.');calButtons()}
function calFailure(e){calSession=null;calEpoch++;calBusy=false;calOnline=false;calState=calState?{...calState,active:false}:null;$('cal-message').textContent=e.message+' Aucun déplacement ne sera rejoué. Utilise « Arrêter et débloquer l’onglet ».';calButtons()}
async function calKeep(){if(calBusy||calKeepPromise||!calSession)return;const epoch=calEpoch,token=calSession;
 calKeepPromise=(async()=>{try{const result=await request('/calibration/control',{action:'keep',session:token},1000);if(epoch!==calEpoch)return;calLastAck=Date.now();calRender(result)}
 catch(e){if(epoch!==calEpoch||e.code==='maintenance_busy')return;if(['timeout','network'].includes(e.code)&&Date.now()-calLastAck<1700)return;calFailure(e)}})();
 try{await calKeepPromise}finally{calKeepPromise=null}}
async function calAction(action,extra={}){if(calBusy&&action!=='stop')return;if(action==='begin'||action==='stop')calEpoch++;const epoch=calEpoch,token=calSession;
 if(action==='stop')calSession=null;calBusy=true;calButtons();$('cal-message').textContent='';
 try{if(action!=='stop'&&calKeepPromise)await calKeepPromise;if(epoch!==calEpoch)return;
 const result=await request('/calibration/control',{action,...(['begin','stop','clear_marks'].includes(action)?{}:{session:token}),...extra});
 if(epoch!==calEpoch)return;calLastAck=Date.now();if(action==='begin')calSession=result.session;calRender(result);
 if(action==='step'){calStepDue=Date.now()+200;setTimeout(calButtons,210)}if(action==='save')$('cal-message').textContent='Calibration enregistrée. Aucun suivi vertical activé.';return result}
 catch(e){if(epoch!==calEpoch)return;if(e.code==='maintenance_busy')$('cal-message').textContent='Une opération est en cours. Aucun déplacement ajouté.';else calFailure(e)}
 finally{if(epoch===calEpoch){calBusy=false;calButtons()}}}
function leaveCalibration(){if(calSession)calAction('stop')}
async function calRecover(){if(calRecovering)return;calRecovering=true;calEpoch++;calSession=null;calBusy=false;calButtons();
 try{auth=await request('/auth/state');if(!auth.authenticated)throw Error('Cet appareil doit être associé dans Conversation.');const result=await calAction('stop');if(!result)throw Error('Arrêt non confirmé : vérifie la liaison Arduino avant de reprendre.');calRender(await request('/calibration/state'));$('cal-unloaded').checked=false;$('cal-message').textContent='Onglet rétabli, calibration arrêtée. Vérifie la première impulsion et confirme la préparation pour recommencer.'}
 catch(e){calOnline=false;$('cal-message').textContent=e.message}finally{calRecovering=false;calBusy=false;calButtons()}}
$('cal-initial').oninput=calButtons;$('cal-unloaded').onchange=calButtons;$('cal-save-confirm').onchange=calButtons;
$('cal-begin').onclick=()=>calAction('begin',{initial_us:Number($('cal-initial').value),mechanically_prepared:$('cal-unloaded').checked});
$('cal-stop').onclick=()=>calAction('stop');
$('cal-recover').onclick=calRecover;
$('cal-clear').onclick=()=>{if(confirm('Effacer les repères de travail ? Le profil enregistré reste conservé.'))calAction('clear_marks',{confirmed:true})};
for(const b of document.querySelectorAll('[data-cal-step]'))b.onclick=()=>calAction('step',{delta:Number(b.dataset.calStep),sequence:calState.sequence+1});
for(const b of document.querySelectorAll('[data-cal-mark]'))b.onclick=()=>calAction('mark',{mark:b.dataset.calMark});
$('cal-save').onclick=()=>calAction('save',{confirmed:$('cal-save-confirm').checked});
document.addEventListener('visibilitychange',()=>{if(document.hidden)leaveCalibration()});
window.addEventListener('pagehide',()=>{if(calSession){calSession=null;fetch('/calibration/control',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-Volpe-CSRF':auth?.csrf||''},body:JSON.stringify({action:'stop'})}).catch(()=>{})}});
async function calPoll(){try{if(selectedTab==='calibration'&&!document.hidden&&auth?.authenticated&&!calBusy&&!calRecovering){if(calSession)await calKeep();else if(!calReading&&Date.now()>calDue){calDue=Date.now()+2000;calReading=true;const epoch=calEpoch;try{const result=await request('/calibration/state');if(epoch===calEpoch)calRender(result)}finally{calReading=false}}}}catch(e){calOnline=false;$('cal-state').textContent=e.message;calButtons()}finally{setTimeout(calPoll,300)}}calPoll();
'''
