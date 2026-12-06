"""Masked Wi-Fi provisioning for the audited Bullseye/wpa_supplicant system.

Default is read-only. Preparation adds a DISABLED profile and preserves a private
backup. A separate explicit test arms an independent return timer before switching.
No password enters arguments, logs, the repository, or the Brain/mobile API.
"""
import argparse
import getpass
import hashlib
import json
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

CONFIG = Path('/etc/wpa_supplicant/wpa_supplicant.conf')
TAG = 'volpe-samsung-hotspot'


class WifiError(RuntimeError):
    pass


class WpaControl:
    def __init__(self, path='/run/wpa_supplicant/wlan0'):
        self.directory = tempfile.TemporaryDirectory(prefix='volpe-wpa-')
        self.socket = socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM)
        try:
            self.socket.settimeout(4)
            self.socket.bind(str(Path(self.directory.name)/'control'))
            self.socket.connect(path)
            if self.request('PING')!='PONG':raise WifiError('supplicant_unavailable')
        except BaseException:
            self.close();raise

    def request(self, command):
        if '\n' in command or '\r' in command or len(command)>4096:raise WifiError('invalid_control_request')
        self.socket.send(command.encode('utf-8'))
        return self.socket.recv(16384).decode('utf-8',errors='replace').strip()

    def ok(self, command):
        if self.request(command)!='OK':raise WifiError('supplicant_command_refused')

    def close(self):
        self.socket.close();self.directory.cleanup()

    def __enter__(self):return self
    def __exit__(self,*_):self.close()


def status(ctrl):
    return dict(line.split('=',1) for line in ctrl.request('STATUS').splitlines() if '=' in line)


def ids(ctrl):
    return [int(line.split('\t')[0]) for line in ctrl.request('LIST_NETWORKS').splitlines()
            if line.split('\t')[0].isdigit()]


def find_ssid(ctrl, value):
    found = [number for number in ids(ctrl) if ctrl.request('GET_NETWORK %d ssid'%number)==value]
    if len(found)!=1:raise WifiError('ambiguous_or_missing_profile')
    return found[0]


def private_json(path,data):
    temporary = path.with_name(path.name+'.tmp-'+secrets.token_hex(4))
    try:
        with temporary.open('x') as target:json.dump(data,target,indent=2)
        temporary.chmod(0o600);os.replace(str(temporary),str(path))
    finally:
        if temporary.exists():temporary.unlink()


def fingerprint(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_config_in_use():
    pids=subprocess.check_output(['pgrep','-x','wpa_supplicant'],text=True,timeout=3).split()
    for pid in pids:
        values=[v.decode() for v in Path('/proc',pid,'cmdline').read_bytes().split(b'\0') if v]
        for index,value in enumerate(values):
            source=values[index+1] if value=='-c' and index+1<len(values) else value[2:] if value.startswith('-c') and len(value)>2 else None
            if source and Path(source).resolve()==CONFIG.resolve():return
    raise WifiError('configuration_source_not_verified')


def prepare(ctrl,ssid,password,state,config=CONFIG):
    encoded = ssid.encode('utf-8')
    if not 1<=len(encoded)<=32 or any(c in ssid for c in '\0\r\n'):
        raise WifiError('invalid_ssid')
    if not 8<=len(password)<=63 or not password.isascii() or any(not 32<=ord(c)<=126 for c in password):
        raise WifiError('invalid_password')
    if 'WPA-PSK' not in ctrl.request('GET_CAPABILITY key_mgmt').split():raise WifiError('wpa2_unavailable')
    before = status(ctrl)
    if before.get('wpa_state')!='COMPLETED' or not before.get('id','').isdigit():raise WifiError('home_not_connected')
    home = ctrl.request('GET_NETWORK '+before['id']+' ssid')
    home_priority=ctrl.request('GET_NETWORK '+before['id']+' priority')
    try:priority=int(home_priority)-10
    except ValueError:raise WifiError('home_priority_unknown') from None
    if priority < -2147483647:raise WifiError('home_priority_unsupported')
    if state.is_symlink() or config.is_symlink():raise WifiError('symlink_refused')
    state.mkdir(mode=0o700,parents=True,exist_ok=True)
    if (state/'state.json').exists():raise WifiError('profile_already_prepared')
    if os.name=='posix' and state.stat().st_mode&0o077:raise WifiError('private_directory_required')
    backup = state/'before-setup.conf'
    if not backup.exists():
        with config.open('rb') as source, backup.open('xb') as target:shutil.copyfileobj(source,target)
        backup.chmod(0o600)
    reply = ctrl.request('ADD_NETWORK')
    if not reply.isdigit():raise WifiError('add_profile_failed')
    number = int(reply)
    try:
        psk = hashlib.pbkdf2_hmac('sha1',password.encode('ascii'),encoded,4096,32).hex()
        for key,value in (('ssid',encoded.hex()),('psk',psk),('key_mgmt','WPA-PSK'),
                          ('priority',str(priority)),('id_str','"'+TAG+'"'),('disabled','1')):
            ctrl.ok('SET_NETWORK %d %s %s'%(number,key,value))
        hotspot = ctrl.request('GET_NETWORK %d ssid'%number)
        if hotspot==home:raise WifiError('hotspot_matches_home')
        ctrl.ok('SAVE_CONFIG')
        config.chmod(0o600)
        if status(ctrl).get('id')!=before['id']:raise WifiError('unexpected_connection_change')
        private_json(state/'state.json',{'home_ssid':home,'hotspot_ssid':hotspot,'hotspot_id':number,
            'prepared_config_sha256':fingerprint(config),'roaming_enabled':False})
        return {'profile_added_disabled':True,'connection_changed':False,'password_displayed':False}
    except BaseException:
        ctrl.request('REMOVE_NETWORK %d'%number)
        ctrl.request('SAVE_CONFIG')
        raise


def core(path,data=None):
    req=urllib.request.Request('http://127.0.0.1:8766'+path,
        data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=4) as response:return json.load(response)


def assert_not_listening():
    value=core('/conversation/state')
    if value['session']['active'] or value['health']['listening']['microphone_enabled'] or value['phase']!='IDLE':
        raise WifiError('stop_conversation_first')


def restore(ctrl,state,config=CONFIG):
    data=json.loads((state/'state.json').read_text())
    if fingerprint(config)!=data['prepared_config_sha256']:raise WifiError('configuration_changed_review_required')
    try:core('/conversation/stop',{})
    except OSError:pass
    # Reload the saved home-enabled/hotspot-disabled configuration. The test's
    # SELECT_NETWORK is deliberately never saved, so reboot also restores home.
    ctrl.ok('RECONFIGURE')
    ctrl.ok('REASSOCIATE')
    private_json(state/'return.json',{'return_home_requested':True,'timestamp':time.time()})


def arm_test(ctrl,state,config=CONFIG):
    data=json.loads((state/'state.json').read_text())
    if fingerprint(config)!=data['prepared_config_sha256']:raise WifiError('configuration_changed_review_required')
    current=status(ctrl)
    if (current.get('wpa_state')!='COMPLETED' or not current.get('id','').isdigit()
            or ctrl.request('GET_NETWORK '+current['id']+' ssid')!=data['home_ssid']):
        raise WifiError('home_not_connected')
    find_ssid(ctrl,data['home_ssid']);find_ssid(ctrl,data['hotspot_ssid'])
    token=secrets.token_hex(4)
    timer='volpe-hotspot-return-'+token
    common=['/usr/bin/python3',str(Path(__file__).resolve()),'--state',str(state)]
    subprocess.run(['systemd-run','--collect','--unit='+timer,'--on-active=180s',
                    '--timer-property=AccuracySec=1s',*common,'--restore'],check=True,capture_output=True)
    subprocess.run(['systemctl','is-active','--quiet',timer+'.timer'],check=True)
    data['return_timer']=timer
    private_json(state/'state.json',data)
    subprocess.run(['systemd-run','--collect','--unit=volpe-hotspot-test-'+token,
        '--property=RuntimeMaxSec=175s',*common,'--execute-test'],check=True,capture_output=True)
    return {'test_scheduled':True,'return_home_after_seconds':180}


def execute_test(ctrl,state):
    data=json.loads((state/'state.json').read_text())
    subprocess.run(['systemctl','is-active','--quiet',data['return_timer']+'.timer'],check=True)
    assert_not_listening()
    number=find_ssid(ctrl,data['hotspot_ssid'])
    ctrl.ok('SELECT_NETWORK %d'%number)
    started=time.monotonic()
    result={'hotspot_connected':False,'https_verified_on_hotspot':False,'events':[],'errors':0}
    previous=None
    while time.monotonic()-started<155:
        try:
            current=status(ctrl)
            attached=(current.get('wpa_state')=='COMPLETED' and
                current.get('id','').isdigit() and
                ctrl.request('GET_NETWORK '+current['id']+' ssid')==data['hotspot_ssid'])
            result['hotspot_connected']|=attached
            value=core('/conversation/state')
            event={'hotspot':attached,'network_mode':value['health']['network']['mode'],
                   'session_mode':value['session']['mode'],'microphone':value['health']['listening']['microphone_enabled']}
            if event!=previous:
                result['events'].append({'elapsed':round(time.monotonic()-started,1),**event})
                result['events']=result['events'][-64:];previous=event
            if attached:
                rows=json.loads(subprocess.check_output(['ip','-j','-4','address','show','dev','wlan0'],timeout=3))
                addresses=[a['local'] for row in rows for a in row.get('addr_info',[]) if a.get('family')=='inet']
                result['hotspot_ipv4']=addresses
                if addresses and not result['https_verified_on_hotspot']:
                    try:
                        context=ssl.create_default_context(cafile=str(state.parent/'tls/ca.crt'))
                        with urllib.request.urlopen('https://'+addresses[0]+':9443/auth/state',context=context,timeout=3) as response:
                            result['https_verified_on_hotspot']=response.status==200
                    except OSError:pass
            private_json(state/'test.json',result)
        except (OSError,ValueError,KeyError):result['errors']+=1
        time.sleep(2)
    result['observer_finished']=True
    private_json(state/'test.json',result)


def enable_roaming(ctrl,state,config=CONFIG):
    data=json.loads((state/'state.json').read_text())
    if data.get('return_timer') and subprocess.run(['systemctl','is-active','--quiet',data['return_timer']+'.timer']).returncode==0:
        raise WifiError('wait_for_return_timer')
    test=json.loads((state/'test.json').read_text())
    if not test.get('hotspot_connected') or not test.get('https_verified_on_hotspot') or not (state/'return.json').exists():
        raise WifiError('hotspot_test_not_validated')
    if fingerprint(config)!=data['prepared_config_sha256']:raise WifiError('configuration_changed_review_required')
    current=status(ctrl)
    if not current.get('id','').isdigit() or ctrl.request('GET_NETWORK '+current['id']+' ssid')!=data['home_ssid']:
        raise WifiError('return_home_first')
    ctrl.ok('ENABLE_NETWORK %d'%find_ssid(ctrl,data['hotspot_ssid']))
    ctrl.ok('SAVE_CONFIG');config.chmod(0o600)
    data['roaming_enabled']=True;data['prepared_config_sha256']=fingerprint(config)
    private_json(state/'state.json',data)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',required=True,type=Path)
    modes=parser.add_mutually_exclusive_group()
    for name in ('prepare','test','restore','execute-test','enable-roaming'):
        modes.add_argument('--'+name,action='store_true')
    args=parser.parse_args()
    try:
        if os.name!='posix':raise WifiError('linux_required')
        if any((args.prepare,args.test,args.restore,args.execute_test,args.enable_roaming)) and os.geteuid()!=0:
            raise WifiError('sudo_required')
        if any((args.prepare,args.test,args.restore,args.execute_test,args.enable_roaming)):
            verify_config_in_use()
        with WpaControl() as ctrl:
            if args.prepare:
                assert_not_listening()
                print('Ajout d’un profil Samsung désactivé : aucune bascule réseau maintenant.')
                print('Le point d’accès doit accepter WPA2. Le Wi-Fi domestique sera conservé et sauvegardé.')
                ssid=input('Nom exact du point d’accès Samsung : ')
                password=getpass.getpass('Mot de passe Wi-Fi (saisie masquée) : ')
                if input('Tape ENREGISTRER pour ajouter ce profil : ')!='ENREGISTRER':raise WifiError('cancelled')
                print(json.dumps(prepare(ctrl,ssid,password,args.state)))
            elif args.test:
                assert_not_listening()
                print('Test de 3 minutes : SSH sera interrompu, retour au Wi-Fi domestique programmé avant bascule.')
                if input('Point d’accès prêt, code de secours conservé ? Tape TESTER : ')!='TESTER':raise WifiError('cancelled')
                print(json.dumps(arm_test(ctrl,args.state)))
            elif args.restore:restore(ctrl,args.state)
            elif args.execute_test:execute_test(ctrl,args.state)
            elif args.enable_roaming:
                assert_not_listening();enable_roaming(ctrl,args.state)
                print(json.dumps({'automatic_hotspot_available':True,'home_priority_preserved':True}))
            else:
                info=status(ctrl)
                print(json.dumps({'read_only':True,'connected':info.get('wpa_state')=='COMPLETED',
                    'profile_count':len(ids(ctrl)),'wpa2_supported':'WPA-PSK' in ctrl.request('GET_CAPABILITY key_mgmt').split()}))
    except KeyboardInterrupt:
        print('Opération interrompue. Aucun mot de passe affiché.')
        return 1
    except Exception as error:
        # Never print a control command, credential, traceback or exception body.
        reason=str(error) if isinstance(error,WifiError) else type(error).__name__
        print('Opération non terminée : '+reason+'. Aucun mot de passe affiché.')
        return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
