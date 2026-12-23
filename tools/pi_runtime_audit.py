"""Read-only, bounded production inventory. Never opens audio/serial or calls AI.

Output excludes environment values, transcripts, memories, keys and raw journals.
Run on the Pi: python3 tools/pi_runtime_audit.py --output /PRIVATE/audit.json --samples 6.
"""
import argparse,hashlib,json,os,platform,re,shutil,subprocess,time
from pathlib import Path
from urllib.request import urlopen

UNITS=tuple('volpe-embedded-'+n+'.service' for n in ('core','mouth','vision','mobile'))

def command(args,timeout=6):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
        return p.stdout[:65536].strip() if p.returncode==0 else None
    except (OSError,subprocess.SubprocessError):return None

def text(path):
    try:
        with Path(path).open('rb') as f:return f.read(65536).decode('utf-8',errors='replace').strip('\0\n ')
    except OSError:return None

def api(path):
    try:
        with urlopen('http://127.0.0.1:8766'+path,timeout=8) as r:return json.load(r)
    except Exception:return None

def unit_info(unit):
    out=command(['systemctl','show',unit,'--no-pager','-p','Id,ActiveState,SubState,MainPID,NRestarts,WorkingDirectory,ExecStart,Restart,RestartUSec,TimeoutStopUSec,MemoryCurrent'])
    d=dict(line.split('=',1) for line in (out or '').splitlines() if '=' in line)
    exe=d.pop('ExecStart','');m=re.search(r'--config\s+([^\s;]+)',exe)
    if m:d['config_path']=m.group(1)
    pid=d.get('MainPID','0')
    status=text('/proc/'+pid+'/status') or ''
    d['process']={line.split(':',1)[0]:line.split(':',1)[1].strip() for line in status.splitlines()
        if line.startswith(('State:','Threads:','VmRSS:','VmSwap:'))}
    root=Path(d.get('WorkingDirectory') or '/nonexistent')
    manifest=root/'release-manifest.json'
    if not manifest.exists():manifest=root/'manifest.json'
    if manifest.exists():
        try:
            data=json.loads(manifest.read_text());d['manifest']={k:data.get(k) for k in ('release_id','git_head','working_tree_dirty')}
        except (OSError,ValueError):pass
    return d

def collect(samples=6,interval=5):
    info={'schema':1,'utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
          'platform':platform.platform(),'python':platform.python_version(),
          'os_release':text('/etc/os-release'),'model':text('/proc/device-tree/model'),
          'kernel':platform.release(),'samples':[],'services':{u:unit_info(u) for u in UNITS}}
    core=info['services'][UNITS[0]];path=core.get('config_path')
    if path:
        try:
            cfg=json.loads(Path(path).read_text());root=Path(core['WorkingDirectory'])
            safe=('eyes_firmware','serial_baudrate','eyes_start_on_boot','microphone_enabled','ai_provider',
                  'microphone_device','audio_output_device','local_tts_rate','local_tts_amplitude')
            info['production_config']={k:cfg.get(k) for k in safe}
            info['production_config'].update(gaze=cfg.get('gaze',{}),listening=cfg.get('listening',{}))
            version=cfg.get('eyes_firmware','');folder='volpe_eyes_v'+version.replace('.','')
            source=root/'firmware'/folder/(folder+'.ino')
            if source.exists():
                body=source.read_text();info['firmware']={'source':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
                    'declarations':re.findall(r'const (?:int|float|bool) (?:MIN_US|MAX_US|CENTRE_X|MARGE|REPOS|Y_MIN_US|LID_OPEN_US|LID_Y_GAIN|OUVRE_PLUS)[^;]+;',body)}
        except (OSError,ValueError,KeyError):info['config_error']='unavailable'
    for _ in range(samples):
        state=api('/components/state')
        if state:
            info['samples'].append({k:state.get(k) for k in ('system','eyes','gaze','vision','audio','behavior','mouth')})
        if len(info['samples'])<samples:time.sleep(interval)
    info['usb']=[]
    for dev in sorted(Path('/sys/bus/usb/devices').glob('*'))[:128]:
        vid,pid=text(dev/'idVendor'),text(dev/'idProduct')
        if vid:info['usb'].append({'path':dev.name,'vid':vid,'pid':pid,'product':text(dev/'product'),'speed':text(dev/'speed')})
    info['alsa_cards']=text('/proc/asound/cards');info['aplay']=command(['aplay','-l']);info['arecord']=command(['arecord','-l'])
    info['throttled']=command(['vcgencmd','get_throttled']);info['swap']=text('/proc/swaps')
    info['boot_time']=command(['systemd-analyze','time']);info['failed_units']=command(['systemctl','--failed','--no-legend','--no-pager'])
    info['diskstats']=text('/proc/diskstats');info['mounts']=command(['findmnt','-n','-o','TARGET,FSTYPE,OPTIONS','/'])
    # Counts only: old application journals can contain private conversation text.
    log=command(['journalctl','-k','--since=-1 hour','--no-pager','-o','cat']) or ''
    info['kernel_error_counts']={key:len(re.findall(pattern,log,re.I)) for key,pattern in {
        'usb_reset':r'reset .*speed USB','usb_transfer':r'transfer.*(?:failed|error|timed out)',
        'undervoltage':r'under.?voltage','filesystem':r'(?:EXT4-fs error|I/O error|mmc.*error)'}.items()}
    info['tools']={n:bool(shutil.which(n)) for n in ('systemctl','vcgencmd','aplay','arecord','espeak-ng','lsusb','zramctl')}
    return info

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--samples',type=int,default=6);p.add_argument('--interval',type=float,default=5)
    args=p.parse_args()
    if not 1<=args.samples<=60 or not 1<=args.interval<=30:p.error('bounded samples/interval required')
    os.umask(0o077);data=collect(args.samples,args.interval)
    with args.output.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,ensure_ascii=False)
    print(json.dumps({'saved':str(args.output),'samples':len(data['samples']),'no_hardware_commands':True}))

if __name__=='__main__':main()
