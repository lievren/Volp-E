"""Compile the actual proposed sketch against inert host stubs, never a serial port.

This exercises control logic, not AVR binary size, timing or electrical behavior.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ARDUINO = r'''
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string>
#include <sstream>
#include <vector>
#include <cassert>
using byte = unsigned char;
using std::min; using std::max;
template<class T> T constrain(T x,T lo,T hi){return min(hi,max(lo,x));}
#define F(x) x
#define A0 0
unsigned long clock_ms=0;
unsigned long millis(){return clock_ms;}
long random(long lo,long hi){return (lo+hi)/2;}
void randomSeed(int){} int analogRead(int){return 1;}
struct SerialStub {
 std::string output;
 void begin(int){} int available(){return 0;} char read(){return 0;}
 template<class T> void print(T x){std::ostringstream s;s<<x;output+=s.str();}
 template<class T> void println(T x){print(x);output+='\n';}
} Serial;
struct WireStub{void begin(){}} Wire;
'''

PWM = r'''
struct Adafruit_PWMServoDriver {
 static int writes;
 Adafruit_PWMServoDriver(int address){assert(address==0x40);}
 void begin(){} void setPWMFreq(int hz){assert(hz==50);}
 void setPWM(int ch,int a,int b){assert(ch==0||ch==1||ch==2||ch==4||ch==5);writes++;}
 void writeMicroseconds(int ch,int us){
   assert(ch==0||ch==1||ch==2||ch==4||ch==5);
   if(ch==0)assert(us>=1300&&us<=2200);
   writes++;
 }
};
int Adafruit_PWMServoDriver::writes=0;
'''

HARNESS = r'''
std::string command(const char* text){
 char line[48];strncpy(line,text,47);line[47]=0;Serial.output.clear();traiter(line);return Serial.output;
}
void tick(int count){for(int i=0;i<count;i++){clock_ms+=20;loop();}}
int main(){
 setup(); assert(!demarre);
 assert(command("CAPS")=="OK:CAPS:GAZE_X_V1\n");
 assert(command("GAZE:X:500")=="ERR:NOT_STARTED\n");
 command("START"); assert(command("MODE:TRACKING")=="OK:TRACKING\n");
 assert(command("STATUS")=="STATUS:TRACKING\n");
 assert(command("GAZE:Y:500")=="ERR:ARG\n");
 assert(command("GAZE:X:1001")=="ERR:RANGE\n");
 assert(command("GAZE:X:99999999999999999999999")=="ERR:RANGE\n");
 assert(command("GAZE:X:01")=="ERR:ARG\n");
 assert(command("GAZE:X:-1")=="ERR:ARG\n");
 assert(command("EXPR:INVALID")=="ERR:EXPRESSION\n" && tracking);
 assert(command("LOOK:INVALID")=="ERR:DIRECTION\n" && tracking);
 assert(command("GAZE:X:1000")=="OK:GAZE:X:1000\n");
 cligner();
 float previous=pos[0];
 for(int i=0;i<160;i++){
   if(i%10==0) command("GAZE:X:1000");
   tick(1); assert(pos[0]>=previous-0.00001f);
   assert(pos[0]-previous<=0.0141f); previous=pos[0];
 }
 assert(pos[0]>.999f && blinkPhase==0);
 // Renewing identical target must not reset velocity/interpolation.
 command("GAZE:X:0");tick(10);float v=gazeVitesse;
 command("GAZE:X:0");assert(gazeVitesse==v);
 // Blink scheduler still operates in TRACKING, never returns to an old x.
 prochainBlink=millis();tick(1);assert(blinkPhase!=0 && tracking);
 for(int i=0;i<200;i++){if(i%10==0)command("GAZE:X:0");tick(1);}
 assert(pos[0]<-.999f && tracking);
 tick(51);assert(!tracking && idle);tick(40);assert(fabs(pos[0])<.001f);
 command("MODE:TRACKING");command("GAZE:X:900");tick(3);
 command("MODE:INTERACTION");assert(!tracking && !idle);
 assert(command("GAZE:X:900")=="ERR:MODE\n");
 command("STOP");int writes=Adafruit_PWMServoDriver::writes;
 tick(100);assert(Adafruit_PWMServoDriver::writes==writes);
 assert(command("GAZE:X:500")=="ERR:NOT_STARTED\n");
 return 0;
}
'''


@unittest.skipUnless(shutil.which('g++'), 'host g++ compiler unavailable; run on Linux')
class FirmwareTests(unittest.TestCase):
    sketch='firmware/volpe_eyes_v05/volpe_eyes_v05.ino'
    pwm_stub=PWM
    def test_actual_sketch_limits_blink_lease_and_stop_with_inert_pwm(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / 'Wire.h').write_text(ARDUINO)
            (path / 'Adafruit_PWMServoDriver.h').write_text(self.pwm_stub)
            source = (ROOT / self.sketch).read_text()
            (path / 'test.cpp').write_text(source + '\n' + HARNESS)
            subprocess.run(['g++', '-std=c++11', '-O1', '-Wall', '-Wextra', '-I', str(path),
                            str(path / 'test.cpp'), '-o', str(path / 'firmware-test')],
                           check=True, capture_output=True, timeout=45)
            subprocess.run([str(path / 'firmware-test')], check=True, capture_output=True, timeout=10)


if __name__ == '__main__':
    unittest.main()
