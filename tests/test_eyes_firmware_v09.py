"""Exercise actual V0.9 sketch against inert PWM: all six channels and priorities."""
import shutil,subprocess,tempfile,unittest
from pathlib import Path
from tests import test_eyes_firmware_v05 as base

PWM=r'''
bool calibrationExpected=false;
int verticalWrites=0,lastY=0,offMask=0;
struct Adafruit_PWMServoDriver {
 static int writes;
 Adafruit_PWMServoDriver(int address){assert(address==0x40);}
 void begin(){} void setPWMFreq(int hz){assert(hz==50);}
 void setPWM(int ch,int a,int b){assert(ch>=0&&ch<=5&&a==0&&b==4096);offMask|=1<<ch;writes++;}
 void writeMicroseconds(int ch,int us){
  assert(ch>=0&&ch<=5);
  if(ch==0)assert(us>=1100&&us<=2400);
  if(ch==3){assert(calibrationExpected?(us>=500&&us<=2500):(us>=1070&&us<=1710));lastY=us;verticalWrites++;}
  writes++;
 }
};
int Adafruit_PWMServoDriver::writes=0;
'''
HARNESS=base.HARNESS[:base.HARNESS.index('int main()')]+r'''
int main(){
 setup();assert(!demarre&&verticalWrites==0&&offMask==63);
 assert(command("CAPS")=="OK:CAPS:GAZE_X_V1,GAZE_XY_V1,CAL3_V1\n");
 assert(command("GAZE:XY:500:500")=="ERR:NOT_STARTED\n");
 command("START");assert(lastY==1480&&verticalPosition==0);
 command("MODE:TRACKING");command("GAZE:XY:1000:1000");
 float old=verticalPosition;
 for(int i=0;i<350;i++){
  if(i%10==0)command("GAZE:XY:1000:1000");tick(1);
  assert(verticalPosition>=old-.00001f&&verticalPosition-old<=.0081f);old=verticalPosition;
 }
 assert(lastY==1710&&pos[0]>.999f&&verticalPosition>.999f);
 float x=gazeCible,y=verticalCible;
 assert(command("GAZE:XY:0:1001")=="ERR:ARG\n");assert(gazeCible==x&&verticalCible==y);
 assert(command("GAZE:XY:01:500")=="ERR:ARG\n");
 assert(command("GAZE:XY:500:600:700")=="ERR:ARG\n");
 cligner();tick(30);assert(verticalCible==y&&verticalPosition>.999f);
 command("GAZE:XY:500:0");tick(5);float velocity=verticalVitesse;
 command("GAZE:XY:500:0");assert(verticalVitesse==velocity);
 for(int i=0;i<350;i++){if(i%10==0)command("GAZE:XY:500:0");tick(1);}
 assert(lastY==1070&&verticalPosition<-.999f);
 tick(51);assert(!tracking&&idle&&verticalCible==0);tick(160);assert(abs(lastY-1480)<=1);
 command("LOOK:UP");tick(180);assert(verticalPosition>.45f);
 command("LOOK:DOWN");tick(180);assert(verticalPosition<-.45f);
 command("EXPR:LISTENING");float held=verticalPosition;tick(100);assert(verticalPosition==held);
 command("EXPR:NEUTRAL");tick(180);assert(abs(lastY-1480)<=1);
 command("EXPR:HAPPY");assert(verticalCible>0);command("EXPR:TIRED");assert(verticalCible<0);
 command("STOP");int writes=Adafruit_PWMServoDriver::writes;tick(100);
 assert(Adafruit_PWMServoDriver::writes==writes&&offMask==63);
 calibrationExpected=true;
 command("CAL3:BEGIN:1000");assert(calibration3&&!demarre&&lastY==1000);
 assert(command("START")=="ERR:CAL_MODE\n");tick(101);assert(!calibration3&&!demarre);
 command("STOP");calibrationExpected=false;
 command("START");assert(lastY==1480);command("STOP");
}
'''

@unittest.skipUnless(shutil.which('g++'),'host C++ compiler required')
class VerticalFirmwareTests(unittest.TestCase):
    def test_normal_tracking_expressions_blink_quiet_stop_and_calibration(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);(p/'Wire.h').write_text(base.ARDUINO);(p/'Adafruit_PWMServoDriver.h').write_text(PWM)
            source=(base.ROOT/'firmware/volpe_eyes_v09/volpe_eyes_v09.ino').read_text()
            (p/'test.cpp').write_text(source+'\n'+HARNESS)
            compiled=subprocess.run(['g++','-std=c++11','-O1','-Wall','-Wextra','-I',str(p),str(p/'test.cpp'),'-o',str(p/'test')],capture_output=True,text=True,timeout=45)
            self.assertEqual(compiled.returncode,0,compiled.stderr)
            result=subprocess.run([str(p/'test')],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
