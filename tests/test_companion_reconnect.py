"""Replay a transient Companion read failure without a real microphone."""
import shutil
import subprocess
import unittest

from volpe.conversation_ui import HTML


@unittest.skipUnless(shutil.which("node"), "Node required")
class CompanionReconnectTests(unittest.TestCase):
    def test_poll_recovers_without_restarting_or_stopping_audio(self):
        refresh = HTML.split("async function refresh(){", 1)[1].split("\n", 1)[0]
        poll = HTML.split("async function poll(){", 1)[1].split("}poll();", 1)[0]
        script = "async function refresh(){" + refresh + "\nasync function poll(){" + poll + "}" + """
const assert = require('assert');
const nodes = {}, calls = [], auth = {authenticated:true, required:true};
const $ = id => nodes[id] ||= {};
let online = true, delay, retry, state;
function setTimeout(fn, ms){retry=fn;delay=ms}
function buttons(){}
function syncHome(){}
function refreshComponents(){}
function render(s){online=true;state=s}
async function request(path,data){
  calls.push([path,data]);
  if(calls.length===1)throw new Error('offline');
  return {session:{active:true}};
}
(async()=>{
  await poll();
  assert(!online);
  assert($('activity').textContent.includes('active'));
  assert.equal(delay,2500);
  await retry();
  assert(online && state.session.active);
  assert.equal(delay,1000);
  assert.deepStrictEqual(calls,Array(2).fill(['/conversation/state',undefined]));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node"], input=script.encode(), check=True, timeout=10)
