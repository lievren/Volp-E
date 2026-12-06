"""Temporary four-lid opening test. Simulation by default; no normal limits saved."""
import argparse
import json
import signal
import subprocess
from .config import load_config
from .eyes import EyesController,lid_test_limit
import time


def run(eyes,extra=100,*,clock=time.monotonic,sleep=time.sleep):
    limit=lid_test_limit(eyes.firmware_version)
    if not limit:raise ValueError('approved V0.11 or V0.12 profile required before opening serial')
    if type(extra) is not int or not 0<=extra<=limit:raise ValueError('extra opening exceeds approved firmware profile')
    eyes.connect()
    if eyes.firmware_mode!='STOP':raise RuntimeError('STOP must be confirmed before the lid test')
    deadline=clock()+24
    def send(command):return eyes.send_lid_calibration_intent(command).raw
    def hold(seconds):
        end=clock()+seconds
        while clock()<end:
            if clock()>=deadline:raise TimeoutError('lid test deadline')
            send('LIDCAL:KEEP');sleep(.2)
    try:
        send('LIDCAL:CAPS');send('LIDCAL:BEGIN')
        send('LIDCAL:OPEN:0');hold(2.2)
        for n in [*range(10,extra,10),extra] if extra else []:
            send('LIDCAL:OPEN:'+str(n));hold(.4)
        hold(2)
        send('LIDCAL:REST');hold(3.2+max(0,extra-100)/100)
        return {'simulation':eyes.simulate,'extra_opening_us':extra,'normal_limits_saved':False}
    finally:
        result=eyes.stop()
        if result!='OK:STOP':raise RuntimeError('STOP unconfirmed: use the servo power switch')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',default='config/pi-core.json')
    parser.add_argument('--hardware',action='store_true')
    parser.add_argument('--mechanisms-clear',action='store_true')
    parser.add_argument('--extra',type=int,default=100)
    parser.add_argument('--firmware',choices=('0.11','0.12'),default='0.11',help='simulation profile only')
    args=parser.parse_args()
    if not 0<=args.extra<=250:parser.error('extra must be 0..250')
    if args.hardware:
        if not args.mechanisms_clear:parser.error('confirm mechanisms clear before hardware test')
        cfg=load_config(args.config)
        if args.extra>lid_test_limit(cfg.eyes_firmware):parser.error('approved firmware configuration required for this extension')
        if subprocess.run(['systemctl','is-active','--quiet','volpe-embedded-core.service']).returncode==0:
            parser.error('stop Core first: only one serial owner is allowed')
        eyes=EyesController.from_config(cfg)
    else:eyes=EyesController(simulate=True,firmware_version=args.firmware)
    def interrupted(*_):raise KeyboardInterrupt()
    for name in ('SIGINT','SIGTERM','SIGHUP'):
        if hasattr(signal,name):signal.signal(getattr(signal,name),interrupted)
    try:print(json.dumps(run(eyes,args.extra)))
    finally:eyes.close()


if __name__=='__main__':main()
