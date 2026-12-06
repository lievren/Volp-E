"""Normal-motion candidate: actual sketch, inert PWM and simulated time only."""
import shutil,subprocess,tempfile,unittest
from pathlib import Path
from tests import test_eyes_firmware_v05 as base
from tests import test_eyes_firmware_v09 as vertical
from tests import test_eyes_firmware_v010 as dynamic

PWM=dynamic.PWM.replace('1742,1386,1070,874,1740','1742,1135,1070,624,1740').replace('2400,2127,1694,1710,1175,2300','2400,2377,1694,1710,1175,2550')
ARDUINO=base.ARDUINO.replace('long random(long lo,long hi){return (lo+hi)/2;}', '''
int forcedChoice=-1;unsigned long rng=1;
long random(long lo,long hi){
 if(lo==0&&hi==9&&forcedChoice>=0)return forcedChoice;
 rng=rng*1664525UL+1013904223UL;return lo+(rng%(hi-lo));
}''')
MAIN=base.HARNESS[:base.HARNESS.index('int main()')]+r'''
int main(){
 setup();assert(!demarre&&offMask==63);
 assert(command("LIDCAL:BEGIN")=="ERR:CAL_DISABLED\n");
 const int endpoints[NB]={1680,2377,1135,624,2550};
 for(byte i=1;i<NB;i++){
  assert(valeurServo(i,MARGE)==valeurServoHistorique(i,MARGE));
  assert(valeurServo(i,REPOS)==valeurServoHistorique(i,REPOS));
  assert(valeurServo(i,1.0f-MARGE)==endpoints[i]);
  int last=valeurServo(i,MARGE);
  for(int step=0;step<=1000;step++){
   float opening=MARGE+(1.0f-2*MARGE)*step/1000.0f;
   int us=valeurServo(i,opening);
   assert(OUVRE_PLUS[i]?us>=last:us<=last);last=us;
  }
 }
 command("START");
 // Every new autonomous pose remains bounded and returns to neutral.
 for(int choice=0;choice<9;choice++){
  command("MODE:IDLE");tick(60);forcedChoice=choice;
  prochainRegard=millis();prochainBlink=millis()+100000;
  tick(1);assert(regardExcentre&&idle&&!tracking);
  for(int frame=0;frame<300&&regardExcentre;frame++)tick(1);
  assert(!regardExcentre);
 }
 forcedChoice=-1;
 command("MODE:IDLE");
 // Two hours: bounded writes, no allocation in the firmware and STOP remains immediate.
 for(int frame=0;frame<360000;frame++){
  tick(1);assert(idle&&demarre&&!tracking);
  for(byte i=1;i<NB;i++)assert(pos[i]>=MARGE&&pos[i]<=1.0f-MARGE);
 }
 command("MODE:TRACKING");prochainBlink=millis()+100000;
 for(int i=0;i<350;i++){if(i%10==0)command("GAZE:XY:500:1000");tick(1);}
 assert(pulses[1]==2377&&pulses[4]==624);
 for(int i=0;i<350;i++){if(i%10==0)command("GAZE:XY:500:0");tick(1);}
 assert(pulses[2]==1135&&pulses[5]==2550);
 command("EXPR:LISTENING");tick(200);int quiet=Adafruit_PWMServoDriver::writes;
 tick(500);assert(quiet==Adafruit_PWMServoDriver::writes);
 command("STOP");int stopped=Adafruit_PWMServoDriver::writes;
 tick(200);assert(stopped==Adafruit_PWMServoDriver::writes&&offMask==63);
}
'''

@unittest.skipUnless(shutil.which('g++'),'host C++ compiler required')
class NormalLidFirmwareTests(unittest.TestCase):
    def compile_run(self,main):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);(p/'Wire.h').write_text(ARDUINO);(p/'Adafruit_PWMServoDriver.h').write_text(PWM)
            source=(base.ROOT/'firmware/volpe_eyes_v013/volpe_eyes_v013.ino').read_text()
            (p/'test.cpp').write_text(source+'\n'+main)
            result=subprocess.run(['g++','-std=c++11','-O1','-Wall','-Wextra','-I',str(p),str(p/'test.cpp'),'-o',str(p/'test')],capture_output=True,text=True,timeout=45)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run([str(p/'test')],capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr)
    def test_open_endpoints_idle_two_hours_tracking_quiet_and_stop(self):self.compile_run(MAIN)
    def test_vertical_calibration_and_gaze_lease_unchanged(self):self.compile_run(vertical.HARNESS)
    def test_dynamic_blinks_and_expression_priorities_unchanged(self):self.compile_run(dynamic.MAIN)
