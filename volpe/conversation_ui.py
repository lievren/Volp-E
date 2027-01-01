"""Small offline control page; audio capture stays on the robot, never the browser."""
from .component_ui import SCRIPT
from .servo_ui import SCRIPT as SERVO_SCRIPT
from .control_ui import SCRIPT as CONTROL_SCRIPT
from .calibration_ui import HTML as CALIBRATION_HTML, SCRIPT as CALIBRATION_SCRIPT

from .companion_view import HOME, NAV, EXTRA, MAINTENANCE, icon
from .companion_style import STYLE
from .companion_script import SCRIPT as COMPANION_SCRIPT

HTML = '''<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Volp-E Companion</title>
<meta name="theme-color" content="#080f13"><link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/icon192.png">
<style>
:root{color-scheme:dark;font-family:system-ui,sans-serif;background:#080f13;color:#e8f5f4}
*{box-sizing:border-box}body{margin:0;padding:36px 20px;min-height:100vh;display:grid;place-items:center}
main{width:min(100%,620px)}header{display:flex;align-items:center;gap:12px;margin-bottom:30px}
.logo{color:#54e3d2;font-size:28px;font-weight:750;letter-spacing:2px}header span{color:#9aafba;font-size:14px}
.card{background:#111e25;border:1px solid #253b44;border-radius:24px;padding:32px}
.indicator{width:12px;height:12px;border-radius:50%;background:#71818a;display:inline-block;margin-right:9px}
.live{background:#54e3d2;box-shadow:0 0 16px #54e3d255}.lost{background:#ff9d80}
h1{font-size:clamp(26px,5vw,36px);margin:16px 0 12px;letter-spacing:-.8px}p{color:#adc1ca;line-height:1.6}
#timer{font-size:46px;font-variant-numeric:tabular-nums;font-weight:650;margin:20px 0 6px;color:#54e3d2}
.controls{display:flex;gap:12px;flex-wrap:wrap;margin-top:26px}button,select{font:inherit;border-radius:12px;padding:14px;border:1px solid #3a535e}
button{cursor:pointer;font-weight:650;flex:1}#start{background:#54e3d2;color:#052320;border:0}
#stop{background:#392328;color:#ffd9d2}select{background:#0a151b;color:#e8f5f4;margin-left:8px}
button:disabled{opacity:.4;cursor:default}button:focus-visible,select:focus-visible,a:focus-visible{outline:3px solid #fff;outline-offset:4px}
.choice{display:flex;align-items:center;justify-content:space-between;margin-top:24px;color:#adc1ca}
.note{font-size:13px;margin-top:22px}#message{min-height:26px;color:#ffd0a5;margin-bottom:0}
footer{font-size:13px;color:#91a9b4;padding:20px 4px;line-height:1.7}a{color:#7de1d7}
@media(max-width:420px){.card{padding:24px}.controls{flex-direction:column}}
.status-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:22px 0}.status-grid div{background:#0b161c;padding:12px;border-radius:12px;font-size:13px;color:#adc1ca}.status-grid b{display:block;color:#edf7f5;margin-top:5px}
[hidden]{display:none!important}input{width:100%;padding:14px;font:inherit;border-radius:10px;background:#081318;color:white;border:1px solid #3a535e;margin:10px 0}details{margin:18px 0}summary{cursor:pointer;color:#adc1ca}.emergency{position:sticky;bottom:12px;display:block;width:100%;margin-top:18px;background:#842f38;color:#fff;border-color:#b0545f;box-shadow:0 6px 20px #0008;min-height:54px}.secondary{background:#18313a;color:#e8f5f4}#paircode{font-size:30px;letter-spacing:6px;color:#54e3d2}small{color:#adc1ca}
</style></head><body><main>
<style>
.tabs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:16px}.tabs button{background:#12232c;color:#adc1ca;min-width:0}.tabs button[aria-selected="true"]{background:#54e3d2;color:#052320;border-color:#54e3d2}@media(min-width:560px){.tabs{grid-template-columns:repeat(4,minmax(0,1fr))}}
.component{padding:18px 0;border-top:1px solid #253b44}.component h2{font-size:18px;margin:0 0 12px;display:flex;gap:10px;align-items:center;justify-content:space-between}.badge{font-size:12px;font-weight:500;padding:5px 9px;background:#18313a;border-radius:20px;color:#adc1ca}.badge.good{color:#80edba}.badge.warn{color:#ffd0a5}
.component dl{margin:0}.component dl div{display:flex;justify-content:space-between;gap:16px;padding:7px 0;font-size:13px}.component dt{color:#adc1ca}.component dd{margin:0;text-align:right;overflow-wrap:anywhere;max-width:62%}.status-head{display:flex;align-items:center;justify-content:space-between;gap:12px}.status-head button{flex:0;font-size:13px;padding:10px}#status-time{font-size:13px;color:#adc1ca}.error-detail{color:#ffd0a5;overflow-wrap:anywhere}
</style>
/* STYLE */
<header><div class="logo">VOLP-E <small>COMPANION 1.5</small></div><div><i id="dot" class="indicator" aria-hidden="true"></i><span id="connection">Connexion au robot…</span></div>
</header>
/* NAV */
<div id="menu" hidden>/* MORE */</div>
<form id="login" hidden><p>Associe ce téléphone avec le code temporaire ou ton code de secours personnel.</p><label>Code d’association ou de secours<input id="code" type="password" autocomplete="current-password" maxlength="24" required></label><button class="secondary">Associer le téléphone</button></form>
<p id="message" role="alert"></p>
<p id="notice" role="status"></p>
/* HOME */
/* EXTRA */
/* MAINTENANCE */
<section id="conversation-panel" class="card" role="tabpanel" aria-labelledby="tab-conversation">
<h1 id="title">Un moment pour discuter.</h1>
<p id="activity" role="status" aria-live="polite">Vérification du microphone et du Brain.</p>
<div id="timer" aria-label="Temps d’écoute restant">—</div>
<div id="microphone">État du microphone en cours de vérification</div>
<div class="status-grid"><div>Brain<b id="brain">—</b></div><div>Internet / IA<b id="internet">—</b></div><div>Intention des yeux<b id="eyes">—</b></div><div>Suivi visuel<b id="gaze">—</b></div></div>
<label class="choice">Mode de conversation<select id="duration"><option value="30">30 secondes</option><option value="60">60 secondes</option><option value="continuous">Continu</option></select></label>
<div class="controls"><button id="start" disabled>Démarrer la conversation</button><button id="stop">Arrêter l’écoute et la voix</button></div>
<div class="controls"><button id="attention" class="secondary" hidden>Je parle à Volp-E</button><button id="interrupt" class="secondary">Interrompre la réponse</button><button id="tracking" class="secondary" disabled>Suivi du regard</button></div>
<p><label><input type="checkbox" disabled style="width:auto"> Interventions spontanées — préparation uniquement</label></p>
<div id="volumeBox"></div><p id="limits" class="note" role="status"></p>
<p class="note">En démarrant, tu confirmes parler à Volp-E. Préviens les personnes autour de toi. Les segments de parole captés, y compris les autres voix, sont envoyés à l’API cloud, dans les limites configurées. Aucun audio n’est enregistré durablement.</p>
</section>
<section id="status-panel" class="card" role="tabpanel" aria-labelledby="tab-status" hidden>
<div class="status-head"><h1>État du robot</h1><button id="status-refresh" class="secondary">Actualiser</button></div>
<p id="status-time" role="status">Connecte-toi au robot pour voir son état.</p>
<p class="note">Mesures disponibles, actualisées toutes les 5 secondes. Aucun test ne lance le micro, une réponse cloud ou un mouvement des yeux. Les compteurs d’activité repartent au redémarrage du Brain ; les compteurs API sont conservés.</p>
<div id="component-list"></div><p id="status-error" class="error-detail" role="status"></p>
<details><summary>Dernier refus de commande</summary><p id="command-diagnostic">Aucun refus observé depuis l’ouverture de cette page.</p></details>
</section>
<section id="servos-panel" class="card" role="tabpanel" aria-labelledby="tab-servos" hidden>
<h1>Commandes servos</h1><p id="servo-status" role="status" aria-live="polite">État en cours de vérification.</p><p id="servo-connection" class="note"></p><p id="servo-context"></p>
<p>Pour le démontage et le remontage : retour aux positions <strong>neutres calibrées</strong> du robot, regard centré et paupières au repos. Ce n’est pas un réglage universel à 90°. Le canal 3 reste désactivé.</p>
<p>Depuis STOP, le premier positionnement peut être direct. Dégage les mécanismes avant de le demander. Le maintien au neutre laisse les servos sous effort : coupe leur alimentation avant toute dépose et ne force pas les pièces à la main.</p>
<label style="display:flex;gap:12px;align-items:flex-start"><input id="servo-clear" type="checkbox" style="width:auto;margin-top:5px">Les mécanismes sont dégagés ; j’autorise le retour au neutre.</label>
<div class="controls"><button id="servo-neutral" class="secondary" disabled>Mettre et maintenir au neutre</button></div>
<div class="controls"><button id="servo-release" class="secondary" disabled>STOP — relâcher les servos</button><button id="servo-finish" class="secondary" disabled>Quitter l’entretien</button></div>
<p class="note">STOP coupe les impulsions PWM ; ce n’est pas une coupure électrique. Quitter l’entretien laisse les yeux en STOP. Tu pourras ensuite réactiver le suivi depuis Conversation.</p>
<button id="servo-voice-stop" class="secondary" disabled>Arrêter l’écoute et la voix</button>
<p id="servo-message" class="error-detail" role="alert"></p><p class="note">Le robot confirme les commandes reçues, sans capteur de position mécanique. Aucune calibration ni aucun firmware n’est modifié.</p>
</section>
<section id="control-panel" class="card" role="tabpanel" aria-labelledby="tab-control" hidden>
<div class="status-head"><h1>Contrôle de Volp-E</h1><button id="control-refresh" class="secondary">Actualiser</button></div>
<p id="control-state" role="status">Vérification du relais système…</p>
<p>Ces commandes nécessitent une <a href="https://volpe.local:9443">interface HTTPS associée</a>. Le relais reste indépendant du Brain : son redémarrage peut être demandé même si la conversation ne répond plus.</p>
<div class="controls"><button data-restart="pi" class="secondary" disabled>Redémarrer le Raspberry</button><button data-restart="brain" class="secondary" disabled>Redémarrer le Brain</button></div>
<p class="note">Le Brain regroupe AudioManager, AIProvider, MemoryManager, OfflineController, BehaviorEngine et les contrôleurs des yeux. Son redémarrage coupe la conversation et efface son dialogue temporaire en RAM ; les souvenirs enregistrés et les compteurs API restent conservés.</p>
<div class="controls"><button data-restart="mouth" class="secondary" disabled>Redémarrer la bouche</button><button data-restart="vision" class="secondary" disabled>Redémarrer la vision</button><button data-restart="mobile" class="secondary" disabled>Redémarrer l’interface</button></div>
<p class="note">Pi : interruption de quelques minutes. Brain : quelques secondes. Bouche : affichage momentanément interrompu. Vision : détection suspendue. Interface : reconnexion du téléphone nécessaire.</p>
<section id="restart-confirmation" hidden class="component"><h2>Redémarrer <span id="restart-name"></span></h2><input id="restart-target" type="hidden">
<label id="restart-power-row" style="display:flex;gap:10px"><input id="restart-power" type="checkbox" style="width:auto">J’ai coupé l’alimentation des servos pour ce redémarrage.</label>
<label style="display:flex;gap:10px"><input id="restart-confirm" type="checkbox" style="width:auto">Je confirme l’action et l’interruption indiquée.</label>
<div class="controls"><button id="restart-apply" class="secondary" disabled>Confirmer le redémarrage</button><button id="restart-cancel" class="secondary">Annuler</button></div></section>
<button id="poweroff" class="emergency" disabled>Éteindre Volp-E</button>
<section id="poweroff-confirmation" class="component" hidden><h2>Éteindre Volp-E ?</h2><p>Le robot va arrêter ses activités et procéder à une extinction sécurisée.</p><div class="controls"><button id="poweroff-cancel" class="secondary">Annuler</button><button id="poweroff-apply" class="emergency">Éteindre</button></div></section>
<p id="poweroff-message" role="status" class="note"></p>
<p id="control-message" role="alert" class="error-detail"></p><h2>Actions récentes</h2><div id="control-jobs"></div>
</section>
/* CALIBRATION */
<div id="safety"><button id="sleep" class="secondary" disabled>Mode veille</button><button id="emergency" class="emergency" disabled>Arrêt prioritaire</button>
</div><p id="sleep-status" class="note" role="status"></p>
<details id="pairing" hidden><summary>Associer un téléphone</summary><p>Installe d’abord le certificat local sur ton téléphone : <a href="/mobile/ca.crt" download="Volp-E-CA.crt">Télécharger le certificat public</a>. Le code temporaire n’est valable qu’une fois, pendant 10 minutes.</p><button id="pair" class="secondary">Afficher un code temporaire</button><button id="recovery" class="secondary">Créer / remplacer mon code de secours</button><p id="paircode" style="overflow-wrap:anywhere"></p><small id="pairhelp">Le code de secours est privé : conserve-le dans ton gestionnaire de mots de passe pour te connecter après un changement d’adresse IP, sans PC. Sur le téléphone : https://volpe.local:9443, ou l’adresse IP vérifiée du Raspberry.</small></details>
<details><summary>Adresse du robot et reconnexion</summary><p>Après un changement de réseau, les noms .local peuvent être indisponibles. Saisis une adresse HTTPS connue du robot ; aucune recherche réseau ni modification Wi-Fi n’est effectuée.</p><form id="addressform"><label>Adresse du Raspberry<input id="address" type="url" placeholder="https://volpe.local:9443" required></label><button class="secondary">Ouvrir cette adresse</button></form><small id="httpsnote"></small></details>
<footer>Utilise le micro du robot, à environ 40–50 cm. Attends « Tu peux parler » puis laisse Volp-E répondre. Les animations dépendent du profil audio.<br>
Les modes 30/60 secondes se coupent à l’échéance. En mode continu, fermer cette page ne coupe pas le micro : utilise Arrêter. Après une longue pause ou un contexte ambigu, confirme à nouveau ton attention avant un envoi cloud.<br>
<span id="usage">Consommation en cours de vérification.</span><button id="logout" class="secondary" hidden>Déconnecter ce téléphone</button></footer>
</main><script>
const $=id=>document.getElementById(id);let pending=false,online=false,last=null,auth=null,statusVisible=false,statusBusy=false,statusDue=0,selectedTab='conversation';
const ERROR_LABELS={eyes_unavailable:'Les yeux ne peuvent pas être mis au calme : vérifie la liaison USB de l’Arduino puis réessaie.',quiet_eyes_unsupported:'Le firmware des yeux ne permet pas une écoute silencieuse sûre.',brain_unavailable:'Le Brain est temporairement indisponible. Attends sa reconnexion.',conversation_busy:'Une interaction est déjà en cours. Arrête-la avant de lancer une nouvelle session.',csrf_expired:'La session de contrôle doit être actualisée. Recharge cette page puis réessaie.'};
Object.assign(ERROR_LABELS,{servo_maintenance:'Le mode entretien est actif. Quitte-le dans Commandes servos avant de reprendre.',servo_unavailable:'La commande des servos n’a pas pu être confirmée. Vérifie la liaison Arduino et son alimentation.',maintenance_busy:'Une commande d’entretien est déjà en cours.',maintenance_interrupted:'Le retour au neutre a été interrompu par STOP.',stop_conversation_for_maintenance:'Arrête l’écoute et la voix avant le retour au neutre.',maintenance_state_unwritable:'L’état d’entretien n’a pas pu être sauvegardé. Vérifie le stockage du Raspberry.',maintenance_state_unreadable:'L’état d’entretien sauvegardé doit être vérifié. Les reprises automatiques sont bloquées.'});
ERROR_LABELS.maintenance_firmware_unsupported='Le retour au neutre d’entretien nécessite le profil Eyes V0.5 validé pour ce robot.';
ERROR_LABELS.servo_stop_unconfirmed='STOP non confirmé : considère les servos comme encore actifs. Coupe leur alimentation avant toute manipulation mécanique.';
ERROR_LABELS.servo_neutral_unconfirmed='Retour au neutre non confirmé. Les servos peuvent continuer à bouger : utilise STOP et coupe leur alimentation si l’arrêt n’est pas confirmé.';
async function request(path,data,timeoutMs=8000){const control=new AbortController(),timer=setTimeout(()=>control.abort(),timeoutMs);
 try{const r=await fetch(path,{cache:'no-store',signal:control.signal,...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json',...(auth?.csrf?{'X-Volpe-CSRF':auth.csrf}:{})},body:JSON.stringify(data)})});
 let v;try{v=await r.json()}catch(e){throw Object.assign(Error('Réponse du robot illisible. Réessaie après reconnexion.'),{status:r.status,code:'invalid_response'})}if(!r.ok||v.ok===false){if(r.status===401||v.code==='csrf_expired')auth=null;const message=ERROR_LABELS[v.code]||({401:'Ce téléphone doit être associé de nouveau.',403:'Accès refusé : vérifie l’adresse utilisée et l’association du téléphone.',409:'Volp-E est déjà occupé. Arrête l’interaction en cours avant de réessayer.',429:'Trop de requêtes. Consulte les limites dans État du robot.',500:'Un service local a rencontré une erreur. Consulte État du robot.',503:'Un composant du robot est temporairement indisponible.'})[r.status]||'Commande refusée par le robot.';throw Object.assign(Error(message),{status:r.status,code:v.code||'http_'+r.status})}return v}catch(e){if(e.name==='AbortError'||e instanceof TypeError){const code=path==='/interactions/stop'?'servo_stop_unconfirmed':path==='/sleep/control'?'sleep_unconfirmed':path==='/servos/control'?(data?.action==='neutral'?'servo_neutral_unconfirmed':'servo_stop_unconfirmed'):null;if(code)throw Object.assign(Error(ERROR_LABELS[code]),{code})}if(e.name==='AbortError')throw Object.assign(Error('Le robot n’a pas répondu à temps. Vérifie son état avant de renvoyer une commande.'),{code:'timeout'});if(e instanceof TypeError)throw Object.assign(Error('Le robot est injoignable à cette adresse. Vérifie le réseau et son adresse IP.'),{code:'network'});throw e}finally{clearTimeout(timer)}}
function eyesOffline(s){
 return !!s && !s.gaze.simulation && (s.eyes?.connection==='disconnected'||s.eyes?.mode==='STOP'||s.gaze.last_error==='awaiting_explicit_start');
}
function gazeAction(s){
 if(s.gaze.mode==='STOP')return 'Réarmer le suivi';
 if(eyesOffline(s))return 'Relancer les yeux';
 return s.gaze.enabled?'Désactiver le suivi':'Activer le suivi';
}
function buttons(){const h=last?.health,connected=online&&auth?.authenticated;$('start').disabled=pending||!connected||last?.power?.active||last?.servos?.active||last?.sleep?.active||!h?.cloud_configured||last?.session.active||h?.listening.microphone_enabled||h?.state!=='idle'||h?.listening.output_busy||last?.usage.blocked;$('duration').disabled=pending||!!last?.session.active;$('stop').disabled=!auth?.authenticated;$('emergency').disabled=!auth?.authenticated;$('interrupt').disabled=!connected;$('tracking').disabled=pending||!connected||last?.power?.active||last?.servos?.active||last?.sleep?.active||(eyesOffline(last)&&last.phase!=='IDLE')||(!last?.gaze.simulation&&!last?.gaze.hardware_compatible);$('attention').hidden=!last?.session.active||last?.session.attention_confirmed;servoButtons();sleepButton();syncHome()}
function turnNotice(a,network,active){
 const stt=network.channels.stt||{};
 const text=network.channels.text||{};
 const failed=[stt,text].find(c=>c.state==='offline'&&c.reason!=='budget');
 const messages={
  expired:'La demande a expiré. Repose ta question.',
  attention:'Destinataire incertain. Adresse-toi directement à Volp-E.',
  network:'Connexion au service interrompue. Vérifie Internet.',
  authentication:'Accès refusé. Vérifie les identifiants du service.',
  configuration:'Vérifie la configuration du service cloud.',
  service:'Service distant indisponible.',
  protocol:'Réponse du service invalide.',
  budget:'Limite atteinte. Consulte les plafonds dans État du robot.',
  transcription_failed:'Transcription indisponible. Vérifie le service vocal.',
  response_failed:'Réponse interrompue. Vérifie l’état du Brain.',
  empty_transcript:'Aucun mot reconnu. Reformule près du micro.',
  invalid_transcript:'Transcription invalide. Réessaie en une phrase courte.'
 };
 if(active&&['error','reconnecting'].includes(a.capture))
  return 'Microphone indisponible. Vérifie le câble USB du ReSpeaker.';
 if(failed){
  const delay=Math.ceil(failed.retry_in_seconds||0);
  if(failed.retry_in_seconds===0&&['network','service'].includes(failed.reason))
   return messages[failed.reason]+' Tu peux réessayer avec une nouvelle phrase.';
  return (failed===stt?'Transcription':'Réponse')+' · '+(messages[failed.reason]||'Service indisponible.')+
   (delay>0?' Nouvel essai possible dans '+delay+' s.':'');
 }
 if(a.processing||a.output_busy||a.speech_active)return '';
 if(a.input_error==='utterance_too_short')return 'Son trop bref pour reconnaître une phrase. Parle plus près du micro.';
 if(a.input_error||stt.reason==='budget'||(a.output_error&&a.turn_error==='response_failed'))return '';
 if(a.turn_error==='network'&&stt.state==='online')return 'Transcription rétablie. Repose ta question.';
 if(a.turn_error==='network'&&stt.state==='unknown')return 'Dernière transcription interrompue. Réessaie avec une nouvelle phrase.';
 return messages[a.turn_error]||'';
}
function render(s){last=s;online=true;const h=s.health,a=h.listening,active=s.session.active;
 renderServos(s);renderSleep(s);
 if(s.power?.active)$('sleep-status').textContent=shutdownNotice(s.power);
 controlButtons();
 $('connection').textContent='Robot connecté';$('dot').className='indicator'+(a.microphone_enabled?' live':'');
 $('microphone').textContent=a.microphone_enabled?'Microphone du robot ouvert':'Microphone coupé';
 $('timer').textContent=active?(s.session.mode==='continuous'?Math.floor(s.session.elapsed_seconds/60)+':'+String(Math.floor(s.session.elapsed_seconds%60)).padStart(2,'0')+' · continu':Math.ceil(s.session.remaining_seconds)+' s'):'—';
 $('brain').textContent=s.phase||h.state;$('internet').textContent=({online:'Service IA disponible',offline:'Mode local',recovering:'Reconnexion',degraded:'Service limité'})[h.network.mode]||'Vérification';
 $('eyes').textContent=eyesOffline(s)?'Yeux à réarmer':s.eyes.expression||s.eyes.mode||'Non rapportée';
 $('gaze').textContent=s.gaze.mode==='STOP'?'Arrêt prioritaire':eyesOffline(s)?'Suivi interrompu · relance requise':(s.gaze.enabled?'Activé · ':'Désactivé · ')+(s.gaze.simulation?'simulation':s.gaze.mode||'inconnu');
 $('tracking').textContent=gazeAction(s);
 $('pairing').hidden=auth?.required||!s.pairing_available;
 let text='Prêt pour une nouvelle conversation.';
 if(s.servos?.active)text='Mode entretien actif : quitte-le dans Commandes servos pour reprendre la conversation.';
 else if(!h.cloud_configured)text='La conversation cloud n’est pas configurée.';
 else if(a.output_busy||h.state==='responding')text='Volp-E te répond…';
 else if(active&&['error','reconnecting'].includes(a.capture))text='Reconnexion au microphone…';
 else if(a.transcribing)text='Volp-E transcrit ta phrase…';
 else if(h.state==='thinking'||a.processing)text='Volp-E réfléchit…';
 else if(active&&a.speech_active===true)text='Volp-E t’écoute…';
 else if(active&&!s.session.attention_confirmed)text='En attente : confirme que tu parles à Volp-E. Aucun nouvel audio n’est envoyé dans cet état.';
 else if(active&&h.network.channels.stt?.state==='offline'){
  const stt=h.network.channels.stt;
  text=stt.retry_in_seconds<=0&&['network','service'].includes(stt.reason)?
   'Nouvel essai possible.':'Transcription en ligne indisponible.';
 }
 else if(active&&a.capture==='listening')text='Tu peux parler.';
 else if(active)text='Préparation du microphone…';
 else if(s.usage.blocked)text='Une limite de consommation est atteinte.';
 $('activity').textContent=shutdownNotice(s.power)||text;
 const channels=Object.values(h.network.channels),limited=channels.find(c=>c.reason==='budget'),broken=channels.find(c=>c.reason==='protocol');
 let notice='';if(limited){const labels={request_rate_limit:'Limite de fréquence des requêtes',daily_audio:'Quota quotidien d’audio cloud atteint',daily_budget:'Plafond financier quotidien atteint',monthly_budget:'Plafond financier mensuel atteint',daily_requests:'Nombre quotidien de requêtes atteint'};notice=labels[limited.detail]||'Une limite API est atteinte';if(limited.detail==='request_rate_limit')notice+=' — nouvel essai '+(limited.retry_in_seconds>0?'dans '+Math.ceil(limited.retry_in_seconds)+' s':'possible maintenant');$('internet').textContent='Limite API';}
 else if(broken&&broken===h.network.channels.tts)notice='Réponse du service invalide. Les fonctions locales restent disponibles.';
 if(a.input_error==='utterance_too_long')notice+=' Ta prise de parole dépasse la limite de '+(a.max_utterance_seconds||60)+' s et n’a pas été envoyée. Reformule plus brièvement.';
 const outputErrors={voice_failed:'Voix indisponible. Vérifie la sortie audio et le ReSpeaker.',playback_timeout:'La lecture vocale a dépassé son délai.',synthesis_timeout:'La préparation de la voix a dépassé son délai.',clip_too_long:'La voix dépasse la durée maximale configurée.'};if(a.output_error)notice+=' Dernière erreur vocale · '+(outputErrors[a.output_error]||'Sortie vocale indisponible.');const diagnostic=turnNotice(a,h.network,active);
 $('limits').textContent=[notice.trim(),diagnostic].filter(Boolean).join(' ');
 $('usage').textContent='Réservation estimée aujourd’hui : '+Number(s.usage.reserved_usd_today||0).toFixed(4)+' USD (ce n’est pas la facture)'+(s.usage.audio_seconds_remaining===undefined?'':' · Audio cloud restant : '+Math.floor(s.usage.audio_seconds_remaining)+' s');buttons()}
async function refresh(){try{if(!auth)auth=await request('/auth/state');$('login').hidden=auth.authenticated;$('logout').hidden=!auth.required||!auth.authenticated;if(!auth.authenticated){online=false;$('connection').textContent='Téléphone à associer';$('activity').textContent='Le microphone ne sera pas ouvert par cette page sans association.';buttons();return}render(await request('/conversation/state'))}catch(e){online=false;$('connection').textContent='Connexion au robot perdue';$('dot').className='indicator lost';$('activity').textContent='État inconnu. Une écoute continue peut rester active sur le robot.';$('microphone').textContent='Impossible de vérifier le microphone';$('timer').textContent='—';buttons()}}
async function command(path,data,priority=false){if(pending&&!priority)return;pending=true;$('message').textContent='';$('servo-message').textContent='';buttons();try{const result=await request(path,data);if(path==='/mobile/pairing'||path==='/mobile/recovery')$('paircode').textContent=result.code;await refresh()}catch(e){$('message').textContent=e.message;$('servo-message').textContent=e.message;$('command-diagnostic').textContent=new Date().toLocaleTimeString('fr-FR')+' · '+path+' · '+(e.status?'HTTP '+e.status+' · ':'')+(e.code||'unknown')+' — '+e.message}finally{pending=false;buttons()}}
Object.assign(ERROR_LABELS,{robot_sleeping:'Volp-E est en veille. Utilise Réveiller Volp-E pour reprendre.',sleep_firmware_required:'La veille nécessite le firmware Eyes V0.14 validé.',sleep_unconfirmed:'La veille ou le réveil n’a pas pu être confirmé. Utilise STOP si nécessaire.',sleep_interrupted:'Opération interrompue par STOP.',sleep_state_unwritable:'Impossible de sauvegarder la veille sur le Raspberry.',sleep_state_unreadable:'État de veille sauvegardé illisible : réveil explicite nécessaire.'});
function sleepButton(){const s=last?.sleep;$('sleep').textContent=s?.active?'Réveiller Volp-E':'Mode veille';$('sleep').disabled=pending||!online||!auth?.authenticated||!s?.supported||last?.servos?.active||last?.power?.active}
function renderSleep(s){const v=s.sleep||{},labels={awake:'Volp-E est éveillé.',closing:'Fermeture des paupières…',sleeping:'En veille : yeux fermés, mouvements et microphone suspendus.',waking:'Réveil en cours…',latched:'Veille conservée après redémarrage ; position des paupières à confirmer.',stopped:'Veille conservée après STOP ; réveil explicite nécessaire.',error:'Veille à vérifier : utilise STOP ou Réveiller Volp-E.'};$('sleep-status').textContent=v.supported===false?'Veille indisponible sur ce firmware.':labels[v.phase]||'';if(v.last_error)$('sleep-status').textContent=ERROR_LABELS[v.last_error]||labels.error;sleepButton()}
$('sleep').onclick=()=>command('/sleep/control',{action:last?.sleep?.active?'wake':'sleep'});
$('start').onclick=()=>command('/audio/session',$('duration').value==='continuous'?{mode:'continuous',attention_confirmed:true}:{seconds:Number($('duration').value),attention_confirmed:true});
$('stop').onclick=()=>command('/conversation/stop',{},true);
$('emergency').onclick=()=>command('/interactions/stop',{},true);
$('interrupt').onclick=()=>command('/conversation/interrupt',{},true);
$('attention').onclick=()=>command('/conversation/attention',{});
$('tracking').onclick=()=>{
 const restart=eyesOffline(last)||last.gaze.mode==='STOP';
 if(restart&&!confirm('Les yeux peuvent bouger immédiatement. Les mécanismes sont-ils dégagés ?'))return;
 return command('/companion/gaze',{enabled:restart||!last.gaze.enabled});
};
$('pair').onclick=()=>command('/mobile/pairing',{});
$('recovery').onclick=()=>command('/mobile/recovery',{});
$('login').onsubmit=async e=>{e.preventDefault();try{await request('/auth/pair',{code:$('code').value});$('code').value='';auth=null;await refresh()}catch(err){$('message').textContent='Code incorrect, expiré ou trop de tentatives.'}};
$('logout').onclick=async()=>{await command('/auth/logout',{});auth=null;await refresh()};
try{$('address').value=localStorage.getItem('volpe-address')||'https://volpe.local:9443'}catch(e){}
$('addressform').onsubmit=e=>{e.preventDefault();try{const u=new URL($('address').value);if(u.protocol!=='https:'||u.username||u.password||u.search||u.hash)throw Error();localStorage.setItem('volpe-address',u.origin);location.href=u.origin+'/'}catch(e){$('message').textContent='Utilise une adresse HTTPS connue, sans mot de passe ni paramètres.'}};
$('httpsnote').textContent=window.isSecureContext?'Connexion compatible avec les fonctions PWA, selon le navigateur.':'Pour installer la PWA sur Android, il faut un HTTPS reconnu par le téléphone.';
if('serviceWorker' in navigator&&window.isSecureContext)navigator.serviceWorker.register('/sw.js').catch(()=>{});
/* COMPONENT_STATUS */
/* SERVO_CONTROLS */
/* SYSTEM_CONTROL */
/* COMPANION_SCRIPT */
async function poll(){await refresh();syncHome();await refreshComponents();setTimeout(poll,online?1000:2500)}poll();
async function controlPoll(){await refreshControl();setTimeout(controlPoll,5000)}controlPoll();
</script></body></html>'''.replace('/* COMPONENT_STATUS */', SCRIPT).replace('/* SERVO_CONTROLS */', SERVO_SCRIPT).replace('/* SYSTEM_CONTROL */', CONTROL_SCRIPT)
MORE = ''.join(f'<button data-go="{key}">{icon(key)}{name}</button>'
               for key, name in [('personality','Personnalité'), ('faces','Expressions'), ('status','Maintenance')])
for marker, content in [('STYLE', STYLE), ('NAV', NAV), ('MORE', MORE), ('HOME', HOME),
                        ('EXTRA', EXTRA), ('MAINTENANCE', MAINTENANCE), ('CALIBRATION', CALIBRATION_HTML),
                        ('COMPANION_SCRIPT', CALIBRATION_SCRIPT + '\n' + COMPANION_SCRIPT)]:
    HTML = HTML.replace('/* ' + marker + ' */', content)
HTML=HTML.replace('Le canal 3 reste désactivé.</p>','<span id="servo-axes">Vérification des axes…</span></p>')
