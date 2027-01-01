from .companion import LIMITS
import json

SCRIPT = 'const bounds=' + json.dumps(LIMITS) + ';\n' + r"""const subnav=document.querySelector('.subnav'), more=$('more'), menu=$('menu');
let prefsSeq=0, noteSeq=0, offset=0, chosen='HAPPY';
const micIcon=document.querySelector('#tab-conversation svg').cloneNode(true);
const labels={spontaneous:'Expressions spontanées',volume:'Volume de sortie',rate:'Débit de la voix locale',humor:'Humour',curiosity:'Curiosité',emotion:'Expressivité',
tracking_gain:'Sensibilité horizontale',vertical_gain:'Sensibilité verticale',max_speed:'Vitesse horizontale',vertical_max_speed:'Vitesse verticale',
horizontal_range_fraction:'Amplitude horizontale',vertical_range_fraction:'Amplitude verticale',vertical_anchor_fraction:'Point de visée'};
const groups={volumeBox:['volume'],traits:['humor','curiosity','emotion','spontaneous','rate'],axes:['vertical_anchor_fraction','tracking_gain','vertical_gain','max_speed','vertical_max_speed','horizontal_range_fraction','vertical_range_fraction']};
function dashboardMetrics(s){
 const m=s.system;
 $('metric-temp').textContent=measured(m.temperature_c,' °C');
 $('metric-cpu').textContent=measured(m.cpu_percent,' %');
 $('metric-ram').textContent=measured(m.memory_available_mib,' Mo',0);
 $('metric-look').textContent=measured(s.vision.fps,' i/s');
 $('updated').textContent='Relevé à '+new Date().toLocaleTimeString('fr-FR');
}
function syncHome(){
 const live=online&&auth?.authenticated, a=last?.health.listening;
 $('home-panel').classList.toggle('sleeping',!!last?.sleep?.active);
 $('homeTitle').textContent=!live?($('connection').textContent):last.sleep?.active?'En veille':last.servos?.active?'En entretien':last.session.active?'En conversation':last.health.cloud_configured?'Prêt à discuter':'En mode local';
 $('homeState').textContent=live?(last.session.active||last.servos?.active||!last.health.cloud_configured?$('activity').textContent:last.sleep?.active?'Les yeux sont fermés.':[$('microphone').textContent,last.gaze.enabled&&last.gaze.mode!=='STOP'?'Suivi actif':'Suivi en pause'].join('  ·  ')):auth?.authenticated===false?'Associe ton téléphone pour continuer.':'Vérifie le réseau. Une écoute peut rester active.';
 if(live&&eyesOffline(last)&&!last.sleep?.active&&!last.servos?.active&&last.gaze.mode!=='STOP'){
  const hint=last.phase==='IDLE'?'Regard → Relancer les yeux':'Arrête l’écoute avant la relance';
  $('homeState').textContent=(last.phase==='IDLE'?$('microphone').textContent:$('activity').textContent)+' · Suivi interrompu · '+hint;
 }
 if(live&&last.power?.active){
  $('homeTitle').textContent=['error','latched'].includes(last.power.phase)?'Extinction interrompue':'Extinction';
  $('homeState').textContent=shutdownNotice(last.power);
 }
 $('timer').classList.toggle('inactive',!live||!last.session.active);
 $('dot').classList.toggle('connected',!!live);
 if(live&&$('updated').textContent==='Mesures indisponibles'){
  $('updated').textContent='';
  const group={conversation:'volumeBox',look:'axes',personality:'traits'}[selectedTab];
  if(group)loadPrefs(group);
 }
 if(!live){
  $('clearEyes').checked=false;
  for(const b of document.querySelectorAll('.tiles b'))b.textContent='—';
  $('updated').textContent='Mesures indisponibles';
  clearNotes();
 }
 if(!micIcon.isConnected)$('microphone').prepend(micIcon);
 $('microphone').classList.toggle('active',!!(live&&a?.microphone_enabled));
 $('talkLink').lastElementChild.previousSibling.textContent=live&&last.session.active?' Revenir au dialogue ':' Ouvrir la conversation ';
 $('express').disabled=!live||last?.power?.active||eyesOffline(last)||!$('clearEyes').checked||last.session.active||last.sleep?.active||last.servos?.active||last.gaze.mode==='STOP';
 $('express').textContent=last?.session.active?'Arrête la conversation pour envoyer':'Envoyer au robot';
 for(const button of document.querySelectorAll('.sliderGroup button'))button.disabled=!live||(!button.closest("#volumeBox")&&!!last?.session.active)||!!last?.sleep?.active||!!last?.servos?.active||button.dataset.busy==='1';
}
function openPanel(name){
 if(name==='look')$('trackingBox').append($('tracking'));
 if(name==='conversation')$('interrupt').after($('tracking'));
 const maintenance=['status','servos','calibration','control'].includes(name);
 subnav.hidden=!maintenance;
 $('tab-status').classList.toggle('current',maintenance);
 subnav.firstElementChild.classList.toggle('current',name==='status');
 more.classList.toggle('current',maintenance||['personality','faces'].includes(name));
 menu.hidden=true;more.setAttribute('aria-expanded','false');
 $('notice').textContent='';$('clearEyes').checked=false;
 clearNotes();prefsSeq++;
 const group={conversation:'volumeBox',look:'axes',personality:'traits'}[name];
 if(group)loadPrefs(group);
 window.scrollTo(0,0);syncHome();
}
let probeToken='', probeTimer;
$('probe').onclick=async()=>{
 const b=$('probe'), out=$('heard');b.disabled=true;out.replaceChildren();
 try{
  if(!probeToken){
   probeToken=(await pref('probe_start')).token;
   b.textContent='Lire les transcriptions';
   say('Diagnostic prêt. Lance la conversation puis reviens ici sous 90 secondes.');
   clearTimeout(probeTimer);
   probeTimer=setTimeout(()=>{probeToken='';b.textContent='Préparer le diagnostic';out.replaceChildren()},90000);
  }else{
   const seq=noteSeq, data=await pref('probe_read',{token:probeToken});
   probeToken='';b.textContent='Préparer le diagnostic';
   if(seq!==noteSeq||document.hidden||selectedTab!=='notes'||!auth?.authenticated)return;
   if(!data.rows.length)out.textContent='Aucune phrase traitée.';
   for(const row of data.rows)out.append(el('p',[JSON.stringify(row.text),row.source,row.detail].filter(Boolean).join(' · ')));
  }
 }catch(e){say(e.message)}finally{b.disabled=false}
};
function clearNotes(){
 $('heard').replaceChildren();
 noteSeq++;$('entries').replaceChildren();$('pages').hidden=true;$('reveal').textContent='Afficher les souvenirs';
}
let noticeTimer;
function say(msg){$('notice').textContent=msg;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>{$('notice').textContent=''},6000)}
for(const id of ['message','notice'])$(id).onclick=()=>$(id).textContent='';
function pref(action,data={}){return request('/companion/preferences',{action,...data})}
function el(tag,text,cls){
 const node=document.createElement(tag);node.textContent=text;if(cls)node.className=cls;return node;
}
async function loadPrefs(group){
 const seq=++prefsSeq, box=$(group);
 box.replaceChildren();
 if(!auth?.authenticated){box.textContent='Connexion requise.';return}
 try{
  const {values,spontaneous_count,gestures,mood}=await pref('read');
  if(seq!==prefsSeq)return;
  const form=el('form','','sliderGroup'), controls=[];
  for(const k of groups[group]){
   const input=el('input',''), label=el('label',labels[k],'slab'), out=el('output','');
   input.type='range';input.id='option-'+k;input.min=bounds[k][0];input.max=bounds[k][1];input.value=values[k];
   label.htmlFor=input.id;label.append(out);
   input.oninput=()=>{out.value=k==='spontaneous'?['Désactivées','Douces','Vives'][input.value]:bounds[k][1]===2?['Discret','Équilibré','Marqué'][input.value]:input.value+(k==='rate'?' mots/min':' %')};
   input.oninput();form.append(label,input);controls.push([k,input]);
  }
  if(group==='traits')form.append(el('p','Les yeux et la bouche réagissent au visage suivi et aux réponses. Aucune prise de parole autonome. Expressions silencieuses depuis le démarrage du Brain — '+spontaneous_count,'note'));
  if(group==='traits'&&mood){
    const tones={HAPPY:'joyeuse',CURIOUS:'curieuse',SURPRISED:'étonnée',TIRED:'calme',NONE:'neutre'};
    form.append(el('p','Humeur simulée à l’ouverture · '+tones[mood],'note'));
  }
  if(group==='traits'&&gestures)form.append(el('p','Curiosité · '+gestures.curiosity+'   Observation · '+gestures.observation+'   Réflexion · '+gestures.reflection,'note'));
  const save=el('button','Enregistrer','primary');form.append(save);
  form.append(el('p',group==='volumeBox'?'Appliqué au prochain extrait vocal. 100 % correspond au niveau validé du robot.':'Les réglages se modifient au repos, hors veille et entretien.','note'));
  form.onsubmit=async e=>{
   e.preventDefault();if(save.disabled)return;
   if(group==='axes'&&!confirm('Le suivi peut déplacer les yeux. Les mécanismes sont-ils dégagés ?'))return;
   save.dataset.busy='1';save.disabled=true;
   try{await pref('save',{values:Object.fromEntries(controls.map(([k,i])=>[k,Number(i.value)]))});
    if(seq===prefsSeq)say('Réglages enregistrés sur le robot.')}
   catch(err){say(err.message)}finally{save.dataset.busy='0';syncHome()}
  };
  box.append(form);syncHome();
 }catch(e){if(seq===prefsSeq)box.textContent=e.message}
}
async function notes(at){
 const seq=++noteSeq;
 try{
  const data=await pref('list',{offset:at});
  if(seq!==noteSeq||selectedTab!=='notes'||!auth?.authenticated)return;
  if(at&&!data.notes.length)return notes(Math.max(0,at-5));
  offset=at;$('entries').replaceChildren();$('pages').hidden=false;
  $('previous').disabled=at===0;$('next').disabled=!data.more;
  $('reveal').textContent='Masquer les souvenirs';
  if(!data.notes.length)$('entries').textContent='Aucun souvenir enregistré.';
  for(const item of data.notes){
   const row=el('article',''), text=el('textarea',''), edit=el('button','Enregistrer'), remove=el('button','Supprimer','danger');
   const label=el('label',({preference:'Préférence',project:'Projet',explicit:'Information',event:'Événement',conversation:'Résumé'})[item.kind]||'Souvenir');
   text.value=item.text;text.rows=3;text.maxLength=2000;label.append(text);
   row.append(label,edit,remove);$('entries').append(row);
   if(Array.isArray(item.aliases)){
    if(item.matches>1)row.append(el('p',item.matches+' fiches portent ce nom. Aucune fusion automatique.'));
    if(item.primary)row.append(el('strong','Fiche de référence'));
    const box=el('details',''), primary=el('input',''), aliases=el('input','');
    primary.type='checkbox';primary.checked=item.primary;
    const check=el('label',' Utiliser cette fiche pour ce nom');check.prepend(primary);
    aliases.type='text';aliases.value=item.aliases.join(', ');aliases.placeholder='Ex. eStar, Histar';
    const names=el('label','Autres noms entendus, séparés par des virgules (6 maximum)');
    names.append(aliases);
    const apply=el('button','Appliquer les noms');
    box.append(el('summary','Noms et fiche de référence'),check,names,apply);row.append(box);
    apply.onclick=async()=>{
     if(seq!==noteSeq)return;
     if(text.value!==item.text){say('Enregistre le texte avant de régler les noms.');return}
     const list=aliases.value.split(',').map(v=>v.trim()).filter(Boolean);
     if(list.length>6){say('Six autres noms au maximum.');return}
     if(!confirm('Modifier les noms associés à cette fiche ? Un nom déjà attribué sera réaffecté. Les autres souvenirs seront conservés.'))return;
     apply.disabled=true;
     try{
      const r=await pref('route_project',{id:item.id,version:item.version,aliases:list,primary:primary.checked,confirm:true});
      if(seq!==noteSeq)return;
      say(r.conflict?'Fiche modifiée. Vérifie les noms.':'Noms mis à jour.');
      await notes(at);
     }catch(err){say(err.message)}finally{apply.disabled=false}
    };
   }
   async function change(del){
    if(seq!==noteSeq)return;
    if(del&&!confirm('Supprimer définitivement ce souvenir du robot ?'))return;
    if(!del&&!text.value.trim()){say('Le souvenir ne peut pas être vide.');return}
    edit.disabled=remove.disabled=true;
    try{
     const result=await pref(del?'delete':'edit',{id:item.id,version:item.version,...(del?{confirm:true}:{text:text.value})});
     if(seq!==noteSeq)return;
     say(result.conflict?'Cette note a changé. Vérifie la nouvelle version.':del?'Souvenir supprimé.':'Souvenir modifié.');
     await notes(at);
    }catch(err){say(err.message)}finally{edit.disabled=remove.disabled=false}
   }
   edit.onclick=()=>change(false);remove.onclick=()=>change(true);
  }
 }catch(e){if(seq===noteSeq)say(e.message)}
}
$('reveal').onclick=()=>$('pages').hidden?notes(0):clearNotes();
$('previous').onclick=()=>notes(offset-5);$('next').onclick=()=>notes(offset+5);
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearNotes()});
for(const [name,label,path] of [
 ['HAPPY','Joie','M139 149Q160 173 181 149'],['CURIOUS','Curiosité','M146 154Q160 160 178 149'],
 ['SURPRISED','Surprise','M154 155a6 7 0 1 1 12 0a6 7 0 1 1-12 0'],['TIRED','Fatigue','M146 158Q160 150 174 158']]){
 const b=el('button',label);$('emotions').append(b);
 b.onclick=()=>{chosen=name;$('preview').className=name;$('preview').querySelector('path[data-mouth]').setAttribute('d',path);
 for(const option of $('emotions').children)option.setAttribute('aria-pressed',String(b===option))};
 if(name===chosen)b.click();
}
$('clearEyes').onchange=syncHome;
$('express').onclick=async()=>{
 if(!$('clearEyes').checked)return;
 $('clearEyes').checked=false;syncHome();
 try{const r=await pref('expression',{name:chosen,clear:true});say(r.simulated?'Expression simulée.':'Expression envoyée.')}
 catch(e){say(e.message)}
};
$('talkLink').onclick=()=>selectTab('conversation');
for(const button of document.querySelectorAll('[data-go]'))button.onclick=()=>selectTab(button.dataset.go);
more.onclick=()=>{menu.hidden=!menu.hidden;more.setAttribute('aria-expanded',String(!menu.hidden))};
document.addEventListener('click',e=>{if(!menu.contains(e.target)&&!more.contains(e.target)){menu.hidden=true;more.setAttribute('aria-expanded','false')}});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!menu.hidden)more.click()});
selectTab('home');"""
