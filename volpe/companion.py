"""Bounded runtime preferences for the paired Companion UI."""
import json
import logging
import os
import re
import random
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
LIMITS = {**GAZE, 'volume': (0, 100), 'rate': (100, 250), 'spontaneous': (0, 2),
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
        self.face_since = None
        self.next_face = 0
        self.previous_face = None
        self.face_count = 0
        self._mood = None
        self.last_visible = None
        self.returning = False
        try:
            self.apply(json.loads(self.path.read_text(encoding='utf8')), persist=False)
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            logging.getLogger(__name__).warning('companion_profile_unavailable')

    def snapshot(self):
        with self.lock:
            values = dict(volume=100, rate=self.initial_rate, humor=1, curiosity=1, emotion=1, spontaneous=0)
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
            gaze.tracker.glances.level = values.get('spontaneous', 0)
            self.values = values
            if not values.get('emotion', 1):
                self._mood = None
            return self.snapshot()

    def response_allowed(self, name):
        c = self.core
        if (not self.values.get('spontaneous') or name not in EXPRESSIONS
                or c.sleep_mode.active or c.servos.active or c.power.active
                or c.gaze.simulation or not c.gaze.settings.hardware_authorized
                or not c.gaze._hardware_compatible() or c.gaze.tracker.stopped
                or c.clock() < max(c._manual_eyes_until, c.gaze.tracker.manual_until)
                or c.clock() - self.last_expression < 5):
            return False
        self.last_expression = c.clock()
        return True

    def _face_ready(self):
        c = self.core
        g, t = c.gaze, c.gaze.tracker
        return (not g.simulation and not g._stop.is_set() and g.settings.hardware_authorized
                and g._hardware_compatible() and t.mode() == 'TRACKING'
                and t.phase == 'tracking' and t.last_seen is not None
                and 0 <= c.clock()-t.last_seen <= g.settings.frame_ttl_seconds
                and c.eyes.status == 'connected' and c.eyes.firmware_mode == 'TRACKING'
                and not (c.power.active or c.servos.active or c.sleep_mode.active)
                and c.clock() >= c._manual_eyes_until)

    def idle_face(self):
        """One silent expression on stable tracking. Never schedule a replay."""
        c = self.core
        level = self.values.get('spontaneous', 0)
        t = c.gaze.tracker
        now = c.clock()
        if not level or c._conversation.locked() or t.glances.listening or t.mode() in ('STOP','MANUAL','INTERACTION'):
            self.returning = False
            self.face_since = self.last_visible = None
            return
        if not self._face_ready():
            if (self.last_visible is not None and now-self.last_visible >= 12
                    and t.target is None and t._frame_at is not None
                    and now-t._frame_at <= t.settings.frame_ttl_seconds):
                self.returning = True
            self.face_since = None
            return
        self.last_visible = now
        if self.face_since is None:
            self.face_since = now
        if now-self.face_since < 3 or (not self.returning and now < self.next_face) or now-self.last_expression < 8:
            return
        if not c.servos.action_lock.acquire(False):
            return
        try:
            if c.voice_session.snapshot()['active'] or c.audio.output_busy() or c.audio.listening_status()['microphone_enabled']:
                self.face_since = None
                return
            if not c._conversation.acquire(False):
                return
            try:
                with c.eyes._lock:
                    if not self._face_ready() or not self.values.get('spontaneous'):
                        return
                    choices = ('CURIOUS', 'HAPPY', 'CURIOUS', 'SURPRISED') if level == 2 else ('CURIOUS','HAPPY')
                    available = [x for x in choices if x != self.previous_face]
                    mood = self.mood()
                    if self.returning:
                        name = 'CURIOUS'
                    elif mood in ('CURIOUS', 'HAPPY') and mood in available:
                        name = mood
                    else:
                        name = random.choice(available)
                    self.returning = False
                    self.next_face = now + (random.uniform(18,35) if level == 2 else random.uniform(35,65))
                    result = c.behavior.apply_expression_intent(name, c.eyes)
                if result and result.startswith('OK'):
                    self.previous_face, self.last_expression = name, now
                    self.face_count += 1
                    if name == 'CURIOUS':
                        c.gaze.tracker.glances.counts['curiosity'] += 1
                    if c.mouth:
                        c.mouth.set_state(name.lower(), duration=1.2)
            finally:
                c._conversation.release()
        finally:
            c.servos.action_lock.release()

    def mood(self):
        # Atomic immutable snapshot, also read under the eyes lock.
        state = self._mood
        if state and not self.core.sleep_mode.active:
            label, until = state
            if self.core.clock() < until:
                return label
        return 'NONE'

    def note_mood(self, expression):
        with self.lock:
            if (expression not in EXPRESSIONS or not self.values.get('emotion', 1)
                    or self.core.sleep_mode.active):
                self._mood = None
                return
            duration = 12 if expression in ('SURPRISED', 'TIRED') else 30
            if expression == self.mood():
                duration *= 1.5
            self._mood = (expression, self.core.clock() + duration)

    def prompt(self):
        v = self.values
        tone = {'HAPPY': 'joyeux', 'CURIOUS': 'curieux', 'SURPRISED': 'étonné',
                'TIRED': 'calme'}.get(self.mood())
        continuity = (f' Ton dernier message était {tone}. Garde une nuance de ce ton uniquement '
                      'si le sujet reste léger et pertinent. Sur un sujet sérieux, reste sobre '
                      'et choisis NONE. Respecte les réglages suivants.' if tone else '')
        return continuity + ''.join(options[v.get(k, 1)] for k, options in (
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
            return {'values': self.snapshot(), 'spontaneous_count':self.face_count,
                    'mood': self.mood(), 'gestures':dict(core.gaze.tracker.glances.counts)}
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
