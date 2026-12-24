"""Bounded, content-free monotonic conversation traces; no files or extra thread."""
import contextvars,math,secrets,threading,time
from collections import deque

CURRENT=contextvars.ContextVar('volpe_performance_trace',default=None)
STAGES={'onset','confirmed','last_voice','segment_ready','stt_start','stt_end','memory_start','memory_end','first_sentence',
        'context_start','context_end','request_start','first_token','response_end','tts_start','tts_ready',
        'playback_launch','playback_end','mouth_requested','mouth_rendered','listening_ready','turn_end'}
PAIRS={'speech_confirmation':('onset','confirmed'),'endpointing':('last_voice','segment_ready'),
       'capture':('onset','segment_ready'),'stt':('stt_start','stt_end'),
       'memory':('memory_start','memory_end'),'context':('context_start','context_end'),
       'provider':('request_start','response_end'),'first_token':('request_start','first_token'),
       'tts':('tts_start','tts_ready'),'playback_setup':('tts_ready','playback_launch'),
       'end_speech_to_playback_launch':('last_voice','playback_launch'),
       'mouth_sync':('playback_launch','mouth_rendered'),'return_to_listening':('playback_end','listening_ready'),
       'sentence_ready':('request_start','first_sentence'),
       'playback_before_completion':('playback_launch','response_end'),
       'turn':('segment_ready','turn_end')}

class ConversationPerformance:
    def __init__(self,clock=time.monotonic,capacity=128):
        if type(capacity) is not int or not 1<=capacity<=512:raise ValueError('bounded performance capacity required')
        self.clock=clock;self._lock=threading.RLock();self.records=deque(maxlen=capacity)
        self._mouth=None;self._listening=None

    def begin(self,origin='text'):
        current=CURRENT.get()
        if current is not None and current[0] is self:return None
        if origin not in {'text','audio','benchmark'}:raise ValueError('unknown trace origin')
        record={'id':secrets.token_hex(8),'origin':origin,'provider':None,'outcome':'running','events':{}}
        if origin!='audio':record['events']['segment_ready']=self.clock()
        return CURRENT.set((self,record))

    def _current(self):
        current=CURRENT.get();return current[1] if current is not None and current[0] is self else None

    def mark(self,stage,at=None):
        if stage not in STAGES:raise ValueError('unknown performance stage')
        record=self._current()
        if record is None:return
        at=self.clock() if at is None else at
        if type(at) not in (int,float) or not math.isfinite(at):return
        with self._lock:
            if stage == 'playback_end':
                record['events'][stage] = float(at)  # Last clip, first start.
            else:
                record['events'].setdefault(stage,float(at))

    def provider(self,name):
        record=self._current()
        if record is not None and name in {'fake','cloud','gateway','offline','memory','sensor','local_command'}:
            with self._lock:record['provider']=name

    def finish(self,token,outcome='completed'):
        if token is None:return
        record=self._current()
        self.mark('turn_end')
        with self._lock:
            record['outcome']=outcome if outcome in {'completed','cancelled','failed'} else 'failed'
            self.records.append(record)
        CURRENT.reset(token)

    def expect_listening(self):
        with self._lock:self._listening=self._current()

    def listening_ready(self):
        with self._lock:
            if self._listening is not None:self._listening['events'].setdefault('listening_ready',self.clock());self._listening=None

    def expect_mouth(self,seq):
        with self._lock:self._mouth=(self._current(),seq)

    def mouth_feedback(self,feedback):
        with self._lock:
            if self._mouth is None:return
            record,seq=self._mouth
            if record is not None and feedback.get('state')=='speaking' and feedback.get('seq',-1)>=seq:
                record['events'].setdefault('mouth_rendered',feedback['at']);self._mouth=None

    @staticmethod
    def durations(record):
        events=record['events'];result={}
        for name,(a,b) in PAIRS.items():
            value=(events[b]-events[a])*1000 if a in events and b in events else None
            result[name]=round(value,3) if value is not None and value>=0 else None
        return result

    def snapshot(self):
        with self._lock:
            records=[{'id':r['id'],'origin':r['origin'],'provider':r['provider'],'outcome':r['outcome'],
                      'durations_ms':self.durations(r)} for r in self.records]
        stats={}
        for name in PAIRS:
            values=sorted(r['durations_ms'][name] for r in records if r['durations_ms'][name] is not None)
            n=len(values)
            stats[name]={'count':n,'median_ms':round((values[(n-1)//2]+values[n//2])/2,3) if n else None,
                         'p95_ms':values[math.ceil(n*.95)-1] if n else None}
        return {'capacity':self.records.maxlen,'turns':len(records),'stats':stats,'recent':records[-10:],
                'physical_audio_measured':False,'first_token_available':stats['first_token']['count']>0}
