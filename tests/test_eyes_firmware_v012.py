"""Actual V0.12 candidate with inert PWM: no hardware access."""
import shutil,subprocess,tempfile,unittest
from pathlib import Path
from tests import test_eyes_firmware_v05 as base
from tests import test_eyes_firmware_v09 as vertical
from tests import test_eyes_firmware_v010 as lids

PWM=vertical.PWM.replace('int verticalWrites=0,lastY=0,offMask=0;',
                        'int verticalWrites=0,lastY=0,offMask=0; bool testingLids=false; int pulses[6]={0};')
PWM=PWM.replace('  writes++;\n }','  pulses[ch]=us;writes++;\n }')
PWM=PWM.replace('assert(ch>=0&&ch<=5);', '''assert(ch>=0&&ch<=5);
  if(testingLids)assert(ch==1||ch==2||ch==4||ch==5);
  const int low[6]={1100,1742,1135,1070,624,1740};
  const int high[6]={2400,2377,1694,1710,1175,2550};
  if(ch!=3)assert(us>=low[ch]&&us<=high[ch]);''')

MAIN=base.HARNESS[:base.HARNESS.index('int main()')]+r'''
int main(){
 setup();assert(!demarre&&!lidCalActive&&offMask==63);
 assert(command("LIDCAL:CAPS")=="OK:LIDCAL:BOUNDED_250_V1\n");
 testingLids=true;
 assert(command("LIDCAL:BEGIN")=="OK:LIDCAL:BEGIN\n");
 assert(lidCalActive&&!demarre&&!calibration3);
 assert(command("START")=="ERR:CAL_MODE\n");
 assert(command("CAL3:BEGIN:1480")=="ERR:CAL_MODE\n");
 assert(command("STATUS")=="STATUS:CALIBRATION\n");
 assert(command("LIDCAL:OPEN:100")=="ERR:CAL_STEP\n");
 command("LIDCAL:OPEN:0");
 for(int i=0;i<100;i++){if(i%10==0)command("LIDCAL:KEEP");tick(1);}
 for(int n=10;n<=250;n+=10){
  std::string cmd="LIDCAL:OPEN:"+std::to_string(n);
  assert(command(cmd.c_str())=="OK:"+cmd+"\n");
  int previous[NB];for(byte i=1;i<NB;i++)previous[i]=lidCalCurrent[i];
  for(int frame=0;frame<10;frame++){
   tick(1);
   for(byte i=1;i<NB;i++){assert(abs(lidCalCurrent[i]-previous[i])<=2);previous[i]=lidCalCurrent[i];}
  }
 }
 for(byte i=1;i<NB;i++){
  assert(pulses[CANAL[i]]==ouvertureTest(i,250));
  assert(abs(pulses[CANAL[i]]-valeurServo(i,1.0f-MARGE))==250);
 }
 std::cout<<"endpoints "<<pulses[1]<<" "<<pulses[2]<<" "<<pulses[4]<<" "<<pulses[5]<<"\n";
 unsigned long at=lidCalAt;int goal=lidCalTarget[1];
 assert(command("LIDCAL:OPEN:251")=="ERR:CAL_ARG\n");
 assert(command("LIDCAL:OPEN:01")=="ERR:CAL_ARG\n");
 assert(command("LIDCAL:OPEN:-1")=="ERR:CAL_ARG\n");
 assert(lidCalAt==at&&lidCalTarget[1]==goal);
 command("LIDCAL:REST");
 for(int i=0;i<250;i++){if(i%10==0)command("LIDCAL:KEEP");tick(1);}
 for(byte i=1;i<NB;i++)assert(pulses[CANAL[i]]==valeurServo(i,REPOS));
 tick(101);assert(!lidCalActive&&!demarre);int count=Adafruit_PWMServoDriver::writes;
 tick(100);assert(Adafruit_PWMServoDriver::writes==count);
 command("LIDCAL:BEGIN");
 for(int i=0;i<1501;i++){if(i%10==0)command("LIDCAL:KEEP");tick(1);}
 assert(!lidCalActive&&!demarre);
 command("LIDCAL:BEGIN");command("STOP");assert(!lidCalActive&&offMask==63);
 testingLids=false;calibrationExpected=true;
 command("CAL3:BEGIN:1480");assert(command("LIDCAL:BEGIN")=="ERR:CAL_MODE\n");command("STOP");
 calibrationExpected=false;command("START");assert(command("LIDCAL:BEGIN")=="ERR:CAL_MODE\n");command("STOP");
}
'''

@unittest.skipUnless(shutil.which('g++'),'host C++ compiler required')
class GroupFirmwareTests(unittest.TestCase):
    def compile_run(self,main):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);(p/'Wire.h').write_text(base.ARDUINO+'\n#include <iostream>\n');(p/'Adafruit_PWMServoDriver.h').write_text(PWM)
            source=(base.ROOT/'firmware/volpe_eyes_v012/volpe_eyes_v012.ino').read_text()
            (p/'test.cpp').write_text(source+'\n'+main)
            result=subprocess.run(['g++','-std=c++11','-O1','-Wall','-Wextra','-I',str(p),str(p/'test.cpp'),'-o',str(p/'test')],capture_output=True,text=True,timeout=45)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run([str(p/'test')],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            if result.stdout:print(result.stdout.strip())
    def test_bounded_four_lid_test_deadman_slew_and_stop(self):self.compile_run(MAIN)
    def test_existing_vertical_and_calibration_behavior(self):self.compile_run(vertical.HARNESS)
    def test_existing_dynamic_lids_and_quiet_listening(self):self.compile_run(lids.MAIN)
