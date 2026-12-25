"""Read-only, bounded diagnostics. No probes of audio, serial, camera or paid APIs."""
import ipaddress
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

UNITS=tuple('volpe-embedded-'+name+'.service' for name in ('core','mouth','vision','mobile'))


class SystemTelemetry:
    """One small cached sample, no history, subprocess queue or background worker."""
    def __init__(self, disk_path, clock=time.monotonic, proc=Path('/proc'), sys=Path('/sys')):
        self.disk_path,self.clock,self.proc,self.sys=Path(disk_path),clock,proc,sys
        self._lock=threading.Lock();self._at=None;self._cache={};self._cpu=None;self._processes={}

    @staticmethod
    def _read(path):
        with path.open('rb') as source:return source.read(16384).decode('utf-8',errors='replace').strip('\0\n ')

    def snapshot(self):
        with self._lock:
            now=self.clock()
            if self._at is None or now-self._at>=5:
                self._cache=self._collect(now);self._at=now
            return {**self._cache,'sample_age_seconds':round(max(0,now-self._at),1)}

    def _collect(self, now):
        result={'cpu_percent':None,'memory_total_mib':None,'memory_available_mib':None,
                'swap_used_mib':None,'temperature_c':None,'uptime_seconds':None,
                'disk_free_gib':None,'disk_total_gib':None,'services':{},'wifi_ipv4':[],
                'coral_usb_present':None,'camera_device_present':None}
        try:
            values={line.split(':')[0]:int(line.split()[1]) for line in self._read(self.proc/'meminfo').splitlines()}
            result.update(memory_total_mib=round(values['MemTotal']/1024,1),
                memory_available_mib=round(values['MemAvailable']/1024,1),
                swap_used_mib=round((values['SwapTotal']-values['SwapFree'])/1024,1))
        except (OSError,ValueError,KeyError):pass
        try:
            raw=[int(v) for v in self._read(self.proc/'stat').splitlines()[0].split()[1:9]]
            total,idle=sum(raw),raw[3]+raw[4]
            if self._cpu and total>self._cpu[0]:
                result['cpu_percent']=round(max(0,min(100,100*(1-(idle-self._cpu[1])/(total-self._cpu[0])))),1)
            self._cpu=(total,idle)
        except (OSError,ValueError,IndexError):pass
        try:result['uptime_seconds']=float(self._read(self.proc/'uptime').split()[0])
        except (OSError,ValueError,IndexError):pass
        try:result['temperature_c']=round(float(self._read(self.sys/'class/thermal/thermal_zone0/temp'))/1000,1)
        except (OSError,ValueError):pass
        try:
            disk=shutil.disk_usage(self.disk_path)
            result.update(disk_free_gib=round(disk.free/2**30,2),disk_total_gib=round(disk.total/2**30,2))
        except OSError:pass
        if not (self.proc/'meminfo').exists():return result
        result['camera_device_present']=Path('/dev/video0').exists()
        try:
            found=False
            for device in list((self.sys/'bus/usb/devices').iterdir())[:128]:
                try:
                    pair=(self._read(device/'idVendor'),self._read(device/'idProduct'))
                    found|=pair in {('18d1','9302'),('1a6e','089a')}
                except OSError:continue
            result['coral_usb_present']=found
        except OSError:pass
        try:
            output=subprocess.run(['ip','-j','-4','address','show','dev','wlan0'],capture_output=True,
                                  text=True,timeout=1,check=True).stdout
            for row in json.loads(output):
                for item in row.get('addr_info',[]):
                    value=ipaddress.ip_address(item['local'])
                    if value.version==4 and value.is_private and not value.is_loopback:
                        result['wifi_ipv4'].append(str(value))
            result['wifi_ipv4']=result['wifi_ipv4'][:4]
        except (OSError,ValueError,KeyError,subprocess.SubprocessError):pass
        try:
            output=subprocess.run(['systemctl','show','--no-pager','--property=Id,ActiveState,SubState,MainPID,NRestarts',*UNITS],
                                  capture_output=True,text=True,timeout=1,check=True).stdout
            for block in output.strip().split('\n\n'):
                values=dict(line.split('=',1) for line in block.splitlines() if '=' in line)
                unit=values.get('Id')
                if unit not in UNITS:continue
                item={'active':values.get('ActiveState'),'substate':values.get('SubState'),
                      'restarts':int(values.get('NRestarts',0)),'rss_mib':None,'cpu_percent_one_core':None}
                try:
                    pid=int(values['MainPID'])
                    raw=self._read(self.proc/str(pid)/'stat').rsplit(')',1)[1].split()
                    ticks=int(raw[11])+int(raw[12]);rss=int(raw[21])*os.sysconf('SC_PAGE_SIZE')
                    item['rss_mib']=round(rss/2**20,1)
                    previous=self._processes.get(unit)
                    if previous and previous[0]==pid and now>previous[2]:
                        item['cpu_percent_one_core']=round(max(0,100*(ticks-previous[1])/os.sysconf('SC_CLK_TCK')/(now-previous[2])),1)
                    self._processes[unit]=(pid,ticks,now)
                except (OSError,ValueError,IndexError,KeyError,AttributeError):pass
                result['services'][unit]=item
        except (OSError,subprocess.SubprocessError):pass
        return result


def components_state(core):
    """Explicit metadata allowlist: never return keys, transcript, memory text or files."""
    health=core.health();gaze=core.gaze.snapshot() if core.gaze else {}
    audio=health['listening'];cloud=core.provider.cloud;settings=getattr(cloud,'settings',None)
    budget=getattr(cloud,'budget',None)
    limits={name:getattr(settings,name,None) for name in ('requests_per_minute','requests_per_day',
        'daily_usd','monthly_usd','per_request_usd','audio_seconds_per_day')}
    age=gaze.get('last_frame_age_seconds')
    fresh=isinstance(age,(float,int)) and 0<=age<=2
    metrics=gaze.get('vision_metrics',{}) if fresh else {k:None for k in gaze.get('vision_metrics',{})}
    return {'ok':True,'generated_at':time.time(),
        'performance':core.performance.snapshot(),
        'brain':{'state':core.state,'phase':core.companion_state()['phase'],
                 'uptime_seconds':round(max(0,core.clock()-core._started_at),1)},
        'system':core._telemetry.snapshot(),'session':core.voice_session.snapshot(),
        'audio':{**audio,'input_device':core.audio.microphone_device,'output_device':core.audio.output_device,
                 'tts_rate':core.audio.local_tts_rate,'tts_amplitude':core.audio.local_tts_amplitude,
                 'voice_profile':core.audio.local_voice_profile,
                 'max_utterance_seconds':core.audio.settings.max_segment_ms/1000},
        'eyes':{'connection':core.eyes.status,'mode':core.eyes.firmware_mode,
                'firmware_profile':core.eyes.firmware_version,'firmware_verified':core.eyes._firmware_verified,
                'baudrate':core.eyes.baudrate,'vertical_enabled':core.eyes.firmware_version in {'0.9','0.10','0.11','0.12','0.13','0.14'},
                'vertical_calibration':{'minimum_us':1050,'centre_us':1480,'maximum_us':1730,'margin_us':20} if core.eyes.firmware_version in {'0.9','0.10','0.11','0.12','0.13','0.14'} else None},
        'gaze':{key:gaze.get(key) for key in ('enabled','mode','phase','simulation','resource_ok',
            'horizontal_range_fraction','position','filtered_x','estimated_us','physical_commands_sent',
            'simulated_commands','output_errors','last_error','detection_to_intent_seconds',
            'tracking_gain','max_speed','command_hz','filter_seconds','vertical_actuation','position_y',
            'vertical_estimated_us','vertical_range_fraction')},
        'vision':{'fresh':fresh,'frame_age_seconds':gaze.get('last_frame_age_seconds'),'frames':gaze.get('frames'),
            'rejected_frames':gaze.get('rejected_frames'),'persons':sum(d.get('kind')=='person' for d in gaze.get('detections',[])) if fresh else None,
            **metrics},
        'mouth':core.mouth.status() if core.mouth else {'connected':False},
        'ai':{'configured':cloud is not None,'network':health['network'],'usage':core.ai_usage(),
              'rate':budget.rate_status() if budget is not None else None,
              'limits':limits,'text_model':getattr(settings,'text_model',None),
              'transcription_model':getattr(settings,'transcription_model',None)},
        'behavior':health['behavior'],'memory':core.memory.statistics(),
        'extensions':{'esp32':'no_telemetry','speaker_acoustics':'not_measured',
                      'mouth_actual_fps':'not_measured','servo_physical_latency':'not_measured'}}
