"""Exercise Companion recovery without USB or a running Brain."""
import shutil
import subprocess
import unittest

from volpe.conversation_ui import HTML


@unittest.skipUnless(shutil.which("node"), "Node required")
class GazeRecoveryTests(unittest.TestCase):
    def test_explicit_resume(self):
        helpers = HTML[HTML.index("function eyesOffline"):HTML.index("function buttons()")]
        handler = HTML.split("$('tracking').onclick=", 1)[1].split("\n};", 1)[0] + "\n};"
        script = helpers + "const click=" + handler + """
const assert=require('assert');
let last={eyes:{connection:'disconnected'},gaze:{enabled:true,mode:'TRACKING'}};
let allow=false, sent=[];
function confirm(){return allow}
function command(path,data){sent.push([path,data.enabled])}
assert.equal(gazeAction(last),'Relancer les yeux');
click();
assert.deepEqual(sent,[]);
allow=true;
click();
assert.deepEqual(sent,[['/companion/gaze',true]]);
last.eyes.connection='connected';
assert(!eyesOffline(last));
click();
assert.equal(sent[1][1],false);
last.gaze.mode='STOP';
assert.equal(gazeAction(last),'Réarmer le suivi');
last.gaze.simulation=true;
last.eyes.connection='disconnected';
assert(!eyesOffline(last));
"""
        subprocess.run(["node"], input=script.encode(), check=True, timeout=10)
