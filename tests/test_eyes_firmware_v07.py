"""Actual V0.7 C++ source, inert PWM, explicit channel-3 watchdog tests."""
import shutil,subprocess,tempfile,unittest
from pathlib import Path
from tests import test_eyes_firmware_v05 as base

PWM=base.PWM.replace('assert(ch==0||ch==1||ch==2||ch==4||ch==5);writes++;','assert(ch>=0&&ch<=5);if(ch==3){assert(a==0&&b==4096);}writes++;')
PWM=PWM.replace('assert(ch==0||ch==1||ch==2||ch==4||ch==5);','assert(ch>=0&&ch<=5);if(ch==3){assert(calibration3&&us>=500&&us<=2500);}')
# PWM stub is parsed before firmware globals. Use an independent counter instead.
PWM=PWM.replace('assert(calibration3&&us>=500&&us<=2500);','assert(us>=500&&us<=2500);calWrites++;')
PWM='int calWrites=0;\n'+PWM.replace('us>=1300&&us<=2200','us>=1100&&us<=2400')
PREFIX=base.HARNESS[:base.HARNESS.index('int main()')]
HARNESS=PREFIX+r'''
int main(){
 setup();assert(!demarre && !calibration3 && calWrites==0);
 assert(command("CAPS")=="OK:CAPS:GAZE_X_V1,CAL3_V1\n");
 assert(command("CAL3:BEGIN:0499")=="ERR:CAL_ARG\n");
 assert(command("CAL3:BEGIN:2501")=="ERR:CAL_ARG\n");
 assert(command("CAL3:BEGIN:99999999999999")=="ERR:CAL_ARG\n");
 assert(calWrites==0);
 command("START");assert(command("CAL3:BEGIN:1500")=="ERR:CAL_MODE\n");command("STOP");
 assert(command("CAL3:BEGIN:1500")=="OK:CAL3:BEGIN:1500\n");
 assert(calibration3 && !demarre && calWrites==1);
 assert(command("STATUS")=="STATUS:CALIBRATION\n");
 assert(command("START")=="ERR:CAL_MODE\n");
 assert(command("GAZE:X:500")=="ERR:CAL_MODE\n");
 assert(command("EXPR:HAPPY")=="ERR:CAL_MODE\n");
 assert(command("CAL3:SET:1510")=="ERR:CAL_STEP\n");tick(6);
 assert(command("CAL3:SET:1520")=="ERR:CAL_STEP\n");
 assert(command("CAL3:SET:1510")=="OK:CAL3:SET:1510\n");
 tick(99);assert(calibration3);tick(2);assert(!calibration3 && !demarre);
 int writes=calWrites;assert(command("CAL3:SET:1511")=="ERR:CAL_INACTIVE\n");assert(calWrites==writes);
 command("CAL3:BEGIN:1500");tick(60);command("CAL3:KEEP");tick(60);assert(calibration3);
 command("STOP");assert(!calibration3 && !demarre);
 writes=calWrites;tick(200);assert(calWrites==writes);
 command("CAL3:BEGIN:1500");
 for(int i=0;i<599;i++){tick(50);assert(command("CAL3:KEEP")=="OK:CAL3:KEEP\n");}
 tick(50);
 assert(command("CAL3:KEEP")=="ERR:CAL_INACTIVE\n");assert(!calibration3);
 // Existing autonomous/tracking paths never pulse channel 3.
 writes=calWrites;command("START");command("MODE:TRACKING");
 for(int i=0;i<100;i++){if(i%10==0)command("GAZE:X:1000");tick(1);}
 command("BLINK");tick(100);command("STOP");assert(calWrites==writes);
}
'''

@unittest.skipUnless(shutil.which('g++'),'host C++ compiler required')
class CalibrationFirmwareTests(unittest.TestCase):
    sketch='firmware/volpe_eyes_v07/volpe_eyes_v07.ino'
    harness=HARNESS
    def test_real_source_calibration_watchdog_and_existing_tracking(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);(p/'Wire.h').write_text(base.ARDUINO);(p/'Adafruit_PWMServoDriver.h').write_text(PWM)
            source=(base.ROOT/self.sketch).read_text()
            (p/'test.cpp').write_text(source+'\n'+self.harness)
            subprocess.run(['g++','-std=c++11','-O1','-Wall','-Wextra','-I',str(p),str(p/'test.cpp'),'-o',str(p/'test')],check=True,capture_output=True,timeout=45)
            subprocess.run([str(p/'test')],check=True,capture_output=True,timeout=10)
