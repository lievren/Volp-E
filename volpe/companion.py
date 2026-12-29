"""Bounded runtime preferences for the paired Companion UI."""
import json
import logging
import os
import re
from .memory_dialogue import project_id, project_label
import tempfile
import secrets
import time
import threading
from dataclasses import replace
from pathlib import Path

GAZE = {
    'tracking_gain': (50, 300), 'max_speed': (1, 100),
    'horizontal_range_fraction': (10, 100), 'vertical_range_fraction': (10, 100),
    'vertical_anchor_fraction': (0, 100), 'vertical_gain': (50, 300),
    'vertical_max_speed': (1, 20),
}
LIMITS = {**GAZE, 'volume': (0, 100), 'rate': (100, 250),
          'humor': (0, 2), 'curiosity': (0, 2), 'emotion': (0, 2)}
EXPRESSIONS = ('HAPPY', 'SURPRISED', 'TIRED', 'CURIOUS')


class Companion:
    def __init__(self, core):
        self.core = core
        self.probe = None
        self.lock = threading.RLock()
        self.path = Path(str(core.memory.path) + '.companion.json')
        self.base = core.gaze.settings
        self.initial_rate = core.audio.local_tts_rate
        self.values = {}
        self.last_expression = float('-inf')
        try:
            self.apply(json.loads(self.path.read_text(encoding='utf8')), persist=False)
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            logging.getLogger(__name__).warning('companion_profile_unavailable')

    def snapshot(self):
        with self.lock:
            values = dict(volume=100, rate=self.initial_rate, humor=1, curiosity=1, emotion=1)
            for key in GAZE:
                v = getattr(self.base, key)
                values[key] = round(100*v) if v is not None else 50
            return {**values, **self.values}

    def apply(self, changes, persist=True):
        if not isinstance(changes, dict) or any(
                k not in LIMITS or type(v) is not int or not LIMITS[k][0] <= v <= LIMITS[k][1]
                for k, v in changes.items()):
            raise ValueError('invalid preference')
        with self.lock:
            values = {**self.values, **changes}
            settings = replace(self.base, **{k: v/100 for k, v in values.items() if k in GAZE})
            if persist:
                fd, tmp = tempfile.mkstemp(dir=self.path.parent)
                try:
                    with os.fdopen(fd, 'w', encoding='utf8') as out:
                        json.dump(values, out)
                    os.replace(tmp, self.path)
                finally:
                    Path(tmp).unlink(missing_ok=True)
            gaze = self.core.gaze
            if GAZE.keys() & changes.keys():
                with gaze._lock:
                    gaze.settings = settings
                    gaze.tracker.settings = replace(gaze.tracker.settings, **{
                        k: getattr(settings, k) for k in changes if k in GAZE})
                    gaze.tracker.epoch += 1
            self.core.audio.local_tts_rate = values.get('rate', self.initial_rate)
            self.core.audio.companion_volume = values.get('volume', 100)
            self.values = values
            return self.snapshot()

    def prompt(self):
        v = self.values
        return ''.join(options[v.get(k, 1)] for k, options in (
            ('humor', (' Évite les plaisanteries.', '', ' Privilégie un humour complice quand le sujet le permet.')),
            ('curiosity', (' Évite les relances facultatives.', '', ' Explore les détails par une courte question pertinente.')),
            ('emotion', (' Garde un ton posé et choisis NONE.', '', ' Varie les intonations du texte et les expressions adaptées.')),
        ))

    def clear_probe(self, token):
        with self.lock:
            if self.probe and self.probe[0] == token:
                self.probe = None

    def probe_turn(self, text, source, detail=""):
        with self.lock:
            if self.probe and time.monotonic() < self.probe[1] and len(self.probe[2]) < 3:
                self.probe[2].append(dict(text=text[:240], source=source, detail=detail))

    def handle(self, data):
        from .core import BusyError
        if not isinstance(data, dict):
            raise ValueError('invalid action')
        action = data.get('action')
        core = self.core
        if data == {'action': 'probe_start'}:
            with self.lock:
                if self.probe or core.voice_session.snapshot()['active']:
                    raise BusyError()
                token = secrets.token_hex(16)
                self.probe = (token, time.monotonic() + 90, [])
                timer = threading.Timer(90, self.clear_probe, (token,))
                timer.daemon = True
                timer.start()
                return {'token': token}
        if action == 'probe_read' and set(data) == {'action','token'}:
            with self.lock:
                if not self.probe or self.probe[0] != data['token'] or time.monotonic() >= self.probe[1]:
                    raise ValueError('expired')
                rows = self.probe[2]
                self.probe = None
                return {'rows': rows}
        if data == {'action': 'read'}:
            return {'values': self.snapshot()}
        if action == 'list' and set(data) == {'action', 'offset'}:
            if type(data['offset']) is not int or not 0 <= data['offset'] <= 5000:
                raise ValueError('invalid offset')
            items = core.memory.list(limit=6, offset=data['offset'])
            notes = []
            routes = core.memory.project_aliases()
            groups = {}
            if any(i.kind == 'project' for i in items[:5]):
                for offset in range(0, core.memory.max_items, 100):
                    rows = core.memory.list(kind='project',subject='user',limit=100,offset=offset)
                    for row in rows:
                        if row.key:
                            name = project_id(project_label(row.text) or row.key)
                            groups.setdefault(name, []).append(row.id)
                    if len(rows)<100:
                        break
            for i in items[:5]:
                note = dict(id=i.id, text=i.text, kind=i.kind, version=i.updated_at)
                if i.kind=='project' and i.subject=='user' and i.key:
                    name = project_id(project_label(i.text) or i.key)
                    note.update(matches=len(groups.get(name, [])), primary=routes.get(name)==i.id,
                                aliases=sorted(k for k,v in routes.items() if v==i.id and k!=name))
                notes.append(note)
            return {'more': len(items)>5, 'notes': notes}
        if not core.servos.action_lock.acquire(False):
            raise BusyError()
        try:
            if core.power.active or core.servos.active or core.sleep_mode.active:
                raise BusyError()
            # Only attenuation can be changed mid-session. It applies to the next PCM clip.
            if (action == 'save' and set(data) == {'action', 'values'} and
                    isinstance(data['values'], dict) and set(data['values']) == {'volume'}):
                return {'values': self.apply(data['values'])}
            if (core.voice_session.snapshot()['active'] or core.audio.output_busy()
                    or not core._conversation.acquire(False)):
                raise BusyError()
            try:
                if action == 'save' and set(data) == {'action', 'values'}:
                    return {'values': self.apply(data['values'])}
                if action == 'expression' and set(data) == {'action','name','clear'}:
                    name = data['name']
                    if name not in EXPRESSIONS or data['clear'] is not True:
                        raise ValueError('invalid expression')
                    if core.gaze.tracker.stopped or core.clock() - self.last_expression < 2:
                        raise BusyError()
                    self.last_expression = core.clock()
                    result = core.behavior.apply_expression_intent(name, core.eyes)
                    if not result or not result.startswith('OK'):
                        raise BusyError()
                    if core.mouth:
                        core.mouth.set_state(name.lower(), duration=1.6)
                    return {'simulated': core.eyes.status == 'simulated'}
                if action == 'route_project' and set(data)=={'action','id','version','aliases','primary','confirm'}:
                    aliases = data['aliases']
                    if (data['confirm'] is not True or type(data['primary']) is not bool
                            or not isinstance(aliases,list) or len(aliases)>6
                            or any(not isinstance(a,str) or not re.fullmatch(r'[\w -]{1,60}',a)
                                   or not project_id(a) for a in aliases)):
                        raise ValueError('invalid aliases')
                    mem = core.memory
                    with mem._lock:
                        row = mem.get(data['id'])
                        if not row or row.updated_at != data['version']:
                            return {'conflict':True}
                        name = project_id(project_label(row.text) or row.key or '')
                        if not name:
                            raise ValueError('invalid name')
                        names = {project_id(a) for a in aliases} - {name}
                        if data['primary']:
                            names.add(name)
                        mem.route_project(row.id, names)
                        core.memory_dialogue.clear()
                        return {'changed':True}
                if action in ('edit', 'delete') and set(data) == {'action','id','version',
                                                                  'text' if action == 'edit' else 'confirm'}:
                    mem = core.memory
                    with mem._lock:
                        entry = mem.get(data['id'])
                        if not entry or entry.updated_at != data['version']:
                            return {'conflict': True}
                        if action == 'edit':
                            if not isinstance(data['text'], str) or any(ord(x)<32 and x not in '\n\t\r' for x in data['text']):
                                raise ValueError('invalid note')
                            mem.update(entry.id, data['text'])
                        elif data['confirm'] is True:
                            mem.delete(entry.id)
                        else:
                            raise ValueError('confirmation required')
                        core.memory_dialogue.clear()
                        return {'changed': True}
                raise ValueError('unknown action')
            finally:
                core._conversation.release()
        finally:
            core.servos.action_lock.release()
