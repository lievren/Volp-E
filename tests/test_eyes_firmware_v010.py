"""Actual candidate sketch, inert PWM: dynamic lids and no redundant writes."""
import shutil,subprocess,tempfile,unittest
from pathlib import Path
from tests import test_eyes_firmware_v05 as base
from tests import test_eyes_firmware_v09 as vertical

PWM=vertical.PWM.replace('int verticalWrites=0,lastY=0,offMask=0;',
                        'int verticalWrites=0,lastY=0,offMask=0; int pulses[6]={0};')
PWM=PWM.replace('  writes++;\n }','  pulses[ch]=us;writes++;\n }')
PWM=PWM.replace('assert(ch>=0&&ch<=5);', '''assert(ch>=0&&ch<=5);
  const int low[6]={1100,1742,1386,1070,874,1740};
  const int high[6]={2400,2127,1694,1710,1175,2300};
  if(ch!=3)assert(us>=low[ch]&&us<=high[ch]);''')
MAIN=base.HARNESS[:base.HARNESS.index('int main()')]+r'''
int main(){
 setup();assert(!demarre&&offMask==63);
 command("START");int neutral[6];for(int i=0;i<6;i++)neutral[i]=pulses[i];
 prochainBlink=millis()+1000000;
 command("MODE:TRACKING");
 for(int i=0;i<350;i++){if(i%10==0)command("GAZE:XY:500:1000");tick(1);}
 assert(lastY==1710&&lidFollow>.999f);
 // Up opens both upper lids, closes both lower lids, respecting individual PWM directions.
 assert(pulses[1]>neutral[1]&&pulses[4]<neutral[4]);
 assert(pulses[2]>neutral[2]&&pulses[5]<neutral[5]);
 int stable=Adafruit_PWMServoDriver::writes;
 for(int i=0;i<30;i++){if(i%10==0)command("GAZE:XY:500:1000");tick(1);}
 assert(Adafruit_PWMServoDriver::writes==stable);
 cligner();tick(8);for(byte i=1;i<NB;i++)assert(fabs(positionPaupiere(i)-MARGE)<.0001f);
 for(int i=0;i<350;i++){if(i%10==0)command("GAZE:XY:500:0");tick(1);}
 assert(lastY==1070&&lidFollow<-.999f&&blinkPhase==0);
 assert(pulses[1]<neutral[1]&&pulses[4]>neutral[4]);
 assert(pulses[2]<neutral[2]&&pulses[5]>neutral[5]);
 for(byte i=1;i<NB;i++)assert(positionPaupiere(i)>=MARGE&&positionPaupiere(i)<=1-MARGE);
 // Expression overrides tracking; restored tracking uses CURRENT Y, not a blink snapshot.
 command("EXPR:HAPPY");assert(!tracking);tick(200);assert(lidFollow==0);
 command("MODE:TRACKING");
 for(int i=0;i<350;i++){if(i%10==0)command("GAZE:XY:500:1000");tick(1);}
 for(byte i=1;i<NB;i++)assert(fabs(pos[i]-REPOS)<.0001f);
 cligner();
 for(int i=0;i<35;i++){if(i%10==0)command("GAZE:XY:500:1000");tick(1);}
 assert(blinkPhase==0&&lidFollow>.999f);
 command("EXPR:LISTENING");tick(100);int quiet=Adafruit_PWMServoDriver::writes;tick(100);
 assert(Adafruit_PWMServoDriver::writes==quiet);
 command("STOP");int stopped=Adafruit_PWMServoDriver::writes;tick(100);assert(stopped==Adafruit_PWMServoDriver::writes);
 assert(offMask==63);
}
'''


@unittest.skipUnless(shutil.which('g++'),'host C++ compiler required')
class DynamicLidFirmwareTests(unittest.TestCase):
    def compile_run(self,harness):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);(p/'Wire.h').write_text(base.ARDUINO);(p/'Adafruit_PWMServoDriver.h').write_text(PWM)
            source=(base.ROOT/'firmware/volpe_eyes_v010/volpe_eyes_v010.ino').read_text()
            (p/'test.cpp').write_text(source+'\n'+harness)
            compiled=subprocess.run(['g++','-std=c++11','-O1','-Wall','-Wextra','-I',str(p),str(p/'test.cpp'),'-o',str(p/'test')],capture_output=True,text=True,timeout=45)
            self.assertEqual(compiled.returncode,0,compiled.stderr)
            result=subprocess.run([str(p/'test')],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_dynamic_baseline_blink_expression_and_quiet_output(self):self.compile_run(MAIN)
    def test_inherits_all_vertical_protocol_stop_and_calibration_safety(self):self.compile_run(vertical.HARNESS)
