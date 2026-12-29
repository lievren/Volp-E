"""Static shell for Companion. No external fonts, scripts, or image requests."""
ICONS = {
    'home':'M3 10 12 3l9 7v10H15v-6H9v6H3Z',
    'conversation':'M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 11a7 7 0 0 0 14 0M12 18v4M9 22h6',
    'personality':'M3 7h4m4 0h10M3 17h10m4 0h4M7 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0M13 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
    'notes':'M4 4q4-2 8 1 4-3 8-1v15q-4-2-8 1-4-3-8-1ZM12 5v15',
    'look':'M2 12Q12-3 22 12 12 27 2 12ZM9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
    'faces':'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0M8 10v-1m8 1v-1M8 15q4 4 8 0',
    'status':'M3 12h4l3-8 4 16 3-8h4',
    'more':'M3 6h18M3 12h18M3 18h18',
    'arrow':'M5 12h14m-6-6 6 6-6 6',
    'temp':'M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0M12 12v5',
    'cpu':'M5 5h14v14H5ZM9 9h6v6H9ZM9 5V2m6 3V2M9 22v-3m6 3v-3M5 9H2m3 6H2m20 0h-3m3-6h-3',
    'ram':'M2 6h20v11H2ZM6 10v3m4-3v3m4-3v3m4-3v3M6 17v2m4-2v2m4-2v2m4-2v2',
}


def icon(key):
    return f'<svg aria-hidden="true" viewBox="0 0 24 24" class="glyph"><path d="{ICONS[key]}"/></svg>'


def tab(key, label):
    state = 'true' if key == 'home' else 'false'
    return (f'<button id="tab-{key}" role="tab" aria-controls="{key}-panel" '
            f'aria-selected="{state}">{icon(key) if key in ICONS else ""}{label}</button>')


def panel(key, body):
    return f'<section class="card" id="{key}-panel" role="tabpanel" aria-labelledby="tab-{key}" hidden>{body}</section>'


FOX = """<svg class="fox" viewBox="0 0 320 250" aria-hidden="true">
<defs>
 <linearGradient id="shell" x2=".32" y2="1"><stop stop-color="#c3f5ff"/><stop offset=".48" stop-color="#4cbaff"/><stop offset="1" stop-color="#2356db"/></linearGradient>
 <linearGradient id="visor" x2=".3" y2="1"><stop stop-color="#16395f"/><stop offset="1" stop-color="#060e25"/></linearGradient>
 <g id="half"><path d="M160 199 94 174 52 138 65 119 58 41Q58 29 69 35L128 73 160 68" fill="url(#shell)"/>
 <path d="M71 52 112 81 78 111Z" fill="#0b306b"/><path d="M76 63 101 82 82 93Z" fill="#60eaff"/>
 <path d="m52 138 53 16 55 45-66-25Z" fill="#477bf7"/><path d="m94 174 30-12 36 37Z" fill="#a2ebff"/>
 <path d="M160 68 128 73 83 109 128 99 160 115" fill="#9adcff" opacity=".5"/></g>
</defs>
<circle cx="160" cy="125" r="111" fill="none" stroke="#449cff" opacity=".24"/>
<circle cx="160" cy="125" r="122" fill="none" stroke="#5ed8ff" stroke-dasharray="1 8" stroke-width="3" opacity=".42"/>
<use href="#half"/><use href="#half" transform="translate(320 0) scale(-1 1)"/>
<path d="M160 103C117 91 78 101 81 128Q84 155 122 164L160 184 198 164Q236 155 239 128C242 101 203 91 160 103Z" fill="url(#visor)" stroke="#9beaff" stroke-width="2"/>
<g class="robotEyes" fill="#71f6ff"><rect x="110" y="115" width="17" height="32" rx="8"/><rect x="193" y="115" width="17" height="32" rx="8"/></g>
<path data-mouth="" d="M146 153Q160 166 174 153" stroke="#62eaff" stroke-width="5" stroke-linecap="round" stroke-dasharray="1 6" fill="none"/>
</svg>"""

NAV = '<nav class="tabs" role="tablist" aria-label="Volp-E Companion">' + ''.join(
    tab(k, v) for k, v in [('home','Accueil'),('conversation','Conversation'),('notes','Mémoire'),
                           ('look','Regard'),('personality','Personnalité'),('faces','Expressions'),
                           ('status','Maintenance')]) + '<button id="more" aria-expanded="false" aria-controls="menu">'+icon('more')+'Plus</button></nav>'

HOME = panel('home', f"""
<div class="hero">{FOX}<div class="heroText"><div class="kicker">VOLP-E &nbsp; / &nbsp; COMPANION</div>
<h1 id="homeTitle">Connexion en cours</h1><p id="homeState" aria-live="polite">Vérification du robot…</p>
<button class="primary" id="talkLink">{icon('conversation')} Conversation {icon('arrow')}</button></div></div>
<div class="sectionHead"><h2>État du robot</h2><button class="link" data-go="status">Détails {icon('arrow')}</button></div>
<div class="tiles">""" + ''.join(f'<div>{icon(key)}<span>{label}</span><b id="metric-{key}">—</b></div>'
    for key,label in [('temp','Température'),('cpu','Processeur'),('ram','Mémoire libre'),('look','Vision')]) +
    """</div><p id="updated" class="note"></p>
<div class="sectionHead"><h2>Accès rapide</h2></div><div class="shortcuts">""" +
    ''.join(f'<button data-go="{key}">{icon(key)}{label}{icon("arrow")}</button>'
            for key,label in [('faces','Expressions'),('personality','Personnalité')]) + '</div>')

MAINTENANCE = '<div class="tabs subnav" role="tablist" aria-label="Maintenance" hidden><button data-go="status">Diagnostic</button>' + ''.join(
    tab(k,v) for k,v in [('servos','Commandes servos'),('calibration','Calibration'),('control','Contrôle')]) + '</div>'

EXTRA = panel('personality', """<h1>Personnalité</h1><p>Choisis le ton des réponses et le débit de la voix locale Obsidienne V4.</p><div id="traits"></div>""") + panel('look', """
<h1>Regard</h1><p>Ces réglages modifient le suivi dans les limites calibrées. Pour abaisser le regard, augmente le point de visée. Le nouveau châssis utilise 35 %.</p>
<div id="trackingBox"></div><div id="axes"></div>""") + panel('notes', """
<h1>Mémoire</h1><p>Les souvenirs sont partagés sur le robot. Les modifier ou les supprimer efface aussi le contexte court du dialogue. Les sauvegardes précédentes restent intactes.</p>
<button id="reveal" class="primary">Afficher les souvenirs</button><div id="entries"></div>
<div class="controls" id="pages" hidden><button id="previous">Précédents</button><button id="next">Suivants</button></div>
<h2>Diagnostic vocal</h2><p>Les trois prochaines phrases traitées restent en mémoire vive pendant 90 secondes au maximum pour ce diagnostic. Utilise des phrases fictives. L’écoute se lance séparément.</p>
<button id="probe">Préparer le diagnostic</button><div id="heard"></div>""") + panel('faces', f"""
<h1>Expressions</h1><p>Choisis une expression pour la prévisualiser ici. Seul le bouton d’envoi déclenche le robot.</p>
<div id="preview">{FOX.replace('shell','faceShell').replace('visor','faceVisor').replace('half','faceHalf')}</div><div id="emotions"></div>
<label class="confirmation"><input id="clearEyes" type="checkbox"> Les mécanismes sont dégagés</label>
<button class="primary" id="express" disabled>Envoyer au robot</button>""")
