"""Dependency-free component tab; all dynamic content uses textContent."""
SCRIPT = r'''
const measured=(v,unit='',digits=1)=>typeof v==='number'&&Number.isFinite(v)?v.toLocaleString('fr-FR',{maximumFractionDigits:digits})+unit:'Non mesuré';
const known=v=>v===null||v===undefined?'Non renseigné':String(v);
const yesno=v=>v===true?'Oui':v===false?'Non':'Non mesuré';
const duration=v=>typeof v==='number'?Math.floor(v/3600)+' h '+Math.floor(v%3600/60)+' min':'Non mesuré';
function component(title,badge,rows,tone=''){
 const section=document.createElement('section');section.className='component';
 const head=document.createElement('h2');head.textContent=title;
 const tag=document.createElement('span');tag.className='badge '+tone;tag.textContent=badge;head.append(tag);section.append(head);
 const dl=document.createElement('dl');for(const [label,value] of rows){const row=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=known(value);row.append(dt,dd);dl.append(row)}section.append(dl);return section;
}
function renderComponents(s){
 dashboardMetrics(s);
 const sys=s.system,a=s.audio,g=s.gaze,v=s.vision,ai=s.ai,u=ai.usage,l=ai.limits,m=s.mouth,r=m.renderer,b=s.behavior,mem=s.memory;
 const recent=typeof v.frame_age_seconds==='number'&&v.frame_age_seconds<2.5;
 const cards=[];
 const perf=s.performance;if(perf){const labels={endpointing:'Fin de parole',stt:'Transcription',memory:'Mémoire',context:'Contexte',provider:'Réponse IA complète',tts:'Synthèse',end_speech_to_playback_launch:'Fin de parole → lancement audio',mouth_sync:'Bouche → accusé de rendu',return_to_listening:'Retour en écoute'};const rows=Object.entries(labels).map(([k,label])=>{const v=perf.stats[k];return [label,v&&v.count?measured(v.median_ms,' ms médiane')+' · '+measured(v.p95_ms,' ms p95')+' · '+v.count+' mesures':'Pas encore mesuré']});cards.push(component('Délais conversationnels',perf.turns+' échanges observés',rows))}
 cards.push(component('Brain Embedded',s.brain.phase,[['État',s.brain.state],['Depuis son démarrage',duration(s.brain.uptime_seconds)],['Session vocale',s.session.mode],['Attention confirmée',yesno(s.session.attention_confirmed)]],'good'));
 cards.push(component('Raspberry Pi',sys.memory_available_mib===null?'Mesures partielles':'Mesures système',[
 ['CPU global',measured(sys.cpu_percent,' %')],['RAM disponible / totale',measured(sys.memory_available_mib,' Mo')+' / '+measured(sys.memory_total_mib,' Mo')],['Swap utilisé',measured(sys.swap_used_mib,' Mo')],['Température',measured(sys.temperature_c,' °C')],['Disque libre / total',measured(sys.disk_free_gib,' Go')+' / '+measured(sys.disk_total_gib,' Go')],['Depuis le démarrage du Pi',duration(sys.uptime_seconds)],['Âge de la mesure',measured(sys.sample_age_seconds,' s')]],sys.memory_available_mib!==null&&sys.memory_available_mib<70?'warn':''));
 const serviceNames={'volpe-embedded-core.service':'Brain','volpe-embedded-mouth.service':'Bouche','volpe-embedded-vision.service':'Vision','volpe-embedded-mobile.service':'Interface mobile'};
 const serviceRows=[];for(const [id,name] of Object.entries(serviceNames)){const p=sys.services[id];serviceRows.push([name,p?known(p.active)+' / '+known(p.substate)+' · '+known(p.restarts)+' redémarrages · '+measured(p.rss_mib,' Mo RAM')+' · '+measured(p.cpu_percent_one_core,' % d’un cœur'):'Non mesuré'])}
 cards.push(component('Services',Object.keys(sys.services).length?'État systemd':'Non mesuré',serviceRows));
 cards.push(component('Réseau et accès',ai.network.mode,[['Adresse Wi-Fi actuelle',sys.wifi_ipv4.length?sys.wifi_ipv4.join(' · '):'Non mesurée'],['Accès mobile HTTPS',location.protocol==='https:'?'Connexion HTTPS de cette page':'Accès local PC'],['Partage Samsung','En cas de problème avec .local, utiliser l’IP affichée par le Samsung']]));
 const channelLabels={text:'Conversation',stt:'Transcription',tts:'Synthèse cloud'};
 const reasonLabels={request_rate_limit:'Fréquence des requêtes',daily_requests:'Nombre de requêtes du jour',daily_audio:'Quota audio du jour',daily_budget:'Budget du jour',monthly_budget:'Budget du mois',per_request_budget:'Coût estimé de la tentative',budget_review_required:'Révision du budget nécessaire',response_length_limit:'Réponse trop longue',authentication:'Authentification API'};
 const channels=Object.entries(ai.network.channels).map(([name,c])=>[channelLabels[name]||name,known(c.state)+(c.reason?' · '+(reasonLabels[c.detail]||reasonLabels[c.reason]||c.reason):'')+(c.retry_in_seconds>0?' · nouvel essai dans '+Math.ceil(c.retry_in_seconds)+' s':'')]);
 cards.push(component('Intelligence artificielle',ai.configured?'Configurée':'Non configurée',[
 ['Modèle texte',ai.text_model],['Modèle de transcription',ai.transcription_model],...channels]));
 cards.push(component('Consommation API',u.blocked?'Bloquée':'Limites actives',[
 ['Requêtes dans cette minute',ai.rate?measured(ai.rate.requests_this_minute,'',0)+' / '+measured(ai.rate.limit,'',0):'Non mesuré'],['Requêtes aujourd’hui',measured(u.requests_today,'',0)+' / '+measured(l.requests_per_day,'',0)],['Audio cloud restant',measured(u.audio_seconds_remaining,' s')+' / '+measured(l.audio_seconds_per_day,' s',0)],['Réservé aujourd’hui',measured(u.reserved_usd_today,' USD',4)+' / '+measured(l.daily_usd,' USD',2)],['Réservé ce mois',measured(u.reserved_usd_month,' USD',4)+' / '+measured(l.monthly_usd,' USD',2)],['Plafond par tentative',measured(l.per_request_usd,' USD',2)],['Comptabilité','Estimations locales, pas la facture du fournisseur']],u.blocked?'warn':''));
 const counts=a.metrics||{};
 cards.push(component('Microphone et écoute',a.microphone_enabled?'Micro ouvert':'Micro coupé',[
 ['Capture',a.capture],['Périphérique configuré',a.input_device],['Parole détectée',yesno(a.speech_active)],['Traitement en cours',yesno(a.processing)],['Prise de parole maximale',measured(a.max_utterance_seconds,' s',0)],['Segments en attente',measured(a.queued_segments,'',0)],['Audio temporaire',measured(a.buffered_bytes/1024,' Ko')],['Transcriptions / demandes acceptées',known(counts.transcriptions||0)+' / '+known(counts.accepted||0)],['Segments trop longs',known(a.too_long||0)],['Contexte refusé',known(counts.context_rejected||0)],['Dernier problème',a.input_error==='utterance_too_long'?'Prise de parole trop longue':a.input_error||'Aucun signalé']]));
 cards.push(component('Voix et haut-parleur',a.output_busy?'Lecture en cours':a.silent?'Mode silencieux':'Au repos',[
 ['Sortie configurée',a.output_device],['Débit TTS configuré',measured(a.tts_rate,' mots/min',0)],['Amplitude TTS configurée',measured(a.tts_amplitude,' %',0)],['Erreur de lecture',a.output_error||'Aucune signalée'],['Volume acoustique réel','Non mesuré ; dépend du haut-parleur et de sa molette']]));
 cards.push(component('Yeux / Arduino',s.eyes.connection,[['Firmware configuré',s.eyes.firmware_profile],['Bannière vérifiée',yesno(s.eyes.firmware_verified)],['Mode confirmé',s.eyes.mode],['Liaison série',measured(s.eyes.baudrate,' bauds',0)],['Canal vertical 3',s.eyes.vertical_enabled?'Activé par le profil, hors STOP':'Désactivé'],['Neutre vertical',measured(s.eyes.vertical_calibration?.centre_us,' µs',0)]],s.eyes.connection==='disconnected'?'warn':''));
 cards.push(component('Suivi du regard',known(g.mode),[
 ['Activation',yesno(g.enabled)],['Simulation',yesno(g.simulation)],['Suivi vertical configuré',yesno(g.vertical_actuation)],['Consigne verticale estimée',measured(g.vertical_estimated_us,' µs',0)],['Amplitude verticale',measured(typeof g.vertical_range_fraction==='number'?g.vertical_range_fraction*100:null,' %',0)],['Phase',g.phase],['Plage autorisée',measured(g.horizontal_range_fraction*100,' %',0)],['Sensibilité caméra',measured(g.tracking_gain,' ×')],['Vitesse maximale de consigne',measured(typeof g.max_speed==='number'?g.max_speed*100:null,' % de course/s')],['Fréquence maximale',measured(g.command_hz,' commandes/s')],['Consigne estimée',measured(g.estimated_us,' µs',0)],['Commandes réelles envoyées',measured(g.physical_commands_sent,'',0)],['Erreurs de sortie',measured(g.output_errors,'',0)],['Capture → intention',measured(typeof g.detection_to_intent_seconds==='number'?g.detection_to_intent_seconds*1000:null,' ms')],['Dernier problème',g.last_error||'Aucun signalé'],['Latence physique des servos','Non mesurée']]));
 cards.push(component('Caméra et vision',recent?'Flux récent':'Flux absent ou ancien',[
 ['Source du détecteur',v.source],['FPS détectés',measured(v.fps,' images/s')],['Inférence',measured(v.inference_ms,' ms')],['Capture',measured(v.capture_ms,' ms')],['Âge de la dernière image',measured(v.frame_age_seconds,' s')],['Personnes détectées',recent?known(v.persons):'Inconnu (flux ancien)'],['Images reçues / rejetées',known(v.frames)+' / '+known(v.rejected_frames)],['Périphérique vidéo présent',yesno(sys.camera_device_present)]],recent?'good':'warn'));
 cards.push(component('Google Coral',recent&&(v.source||'').startsWith('coral-')?'Flux Coral actif':sys.coral_usb_present?'USB présent':'Non confirmé',[
 ['Périphérique USB détecté',yesno(sys.coral_usb_present)],['Utilisation rapportée',v.source||'Non renseignée'],['Affichage de la bouche','Indépendant du Coral']]));
 cards.push(component('MouthEngine',m.connected?'Connecté':'Déconnecté',[
 ['Retour graphique récent',yesno(m.renderer_fresh)],['État affiché',r?.state],['Ouverture affichée',measured(r?.opening,'',2)],['État demandé',m.requested?.state],['Luminosité demandée',measured(typeof m.requested?.brightness==='number'?m.requested.brightness*100:null,' %',0)],['FPS graphiques réels','Non mesurés par cette interface']],m.connected?'good':'warn'));
 cards.push(component('Comportements',b.mode,[['Initiatives spontanées',b.initiatives_enabled?'Activées':'Désactivées'],['Mode nuit',yesno(b.night)],['Événements en attente',known(b.queued_events)],['Phase audio',b.audio_phase]]));
 cards.push(component('Mémoire locale',mem.available?'SQLite disponible':'Indisponible',[
 ['Éléments mémorisés',known(mem.entries)+' / '+known(mem.max_entries)],['Taille de la base',measured(mem.database_kib,' Ko')],['Messages temporaires en RAM',known(mem.ram_history_messages)],['Confidentialité','Aucun contenu de mémoire ou de conversation affiché']]));
 cards.push(component('Extensions', 'Pas de télémétrie',[['ESP32','Pas encore intégré'],['Mesures physiques','Aucune température de servo, force ou distance réelle disponible']]));
 $('component-list').replaceChildren(...cards);$('status-time').textContent='État reçu à '+new Date(s.generated_at*1000).toLocaleTimeString('fr-FR')+' · mesures disponibles uniquement';$('status-error').textContent='';
}
async function refreshComponents(force=false){
 if(!statusVisible||statusBusy||(!force&&Date.now()<statusDue))return;
 if(!auth?.authenticated){$('status-time').textContent='Association requise : ouvre Conversation pour associer cet appareil.';return}
 statusBusy=true;statusDue=Date.now()+5000;
 try{renderComponents(await request('/components/state'))}
 catch(e){$('status-time').textContent='État non actualisé : les dernières mesures peuvent être anciennes.';$('status-error').textContent=e.message}
 finally{statusBusy=false}
}
function selectTab(name){if(selectedTab==='calibration'&&name!=='calibration')leaveCalibration();selectedTab=name;statusVisible=name==='status'||name==='home';for(const key of tabNames){const selected=key===name;$(key+'-panel').hidden=!selected;$('tab-'+key).setAttribute('aria-selected',String(selected));$('tab-'+key).tabIndex=selected?0:-1}openPanel(name);if(statusVisible)refreshComponents(true);if(name==='control')refreshControl(true)}
const tabNames=Array.from(document.querySelectorAll('.tabs [role=tab]'),el=>el.id.slice(4));
for(const key of tabNames){$('tab-'+key).onclick=()=>selectTab(key);$('tab-'+key).onkeydown=e=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){e.preventDefault();const index=tabNames.indexOf(selectedTab),next=e.key==='Home'?0:e.key==='End'?tabNames.length-1:(index+(e.key==='ArrowRight'?1:tabNames.length-1))%tabNames.length;selectTab(tabNames[next]);$('tab-'+tabNames[next]).focus()}}}
$('status-refresh').onclick=()=>refreshComponents(true);
'''
