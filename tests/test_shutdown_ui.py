"""Exercise the Companion shutdown state machine without hardware."""
import shutil
import subprocess
import unittest

from volpe.control_ui import SCRIPT


@unittest.skipUnless(shutil.which('node'), 'Node required')
class ShutdownUiTests(unittest.TestCase):
    def test_failure_then_explicit_retry_only(self):
        fixture = """
const assert=require('assert'), nodes={}, calls=[], ERROR_LABELS={};
const $=id=>nodes[id] ||= {replaceChildren(){}};
const document={querySelectorAll:()=>[],createElement:()=>({append(){},childNodes:[]})};
const auth={required:true,authenticated:true}, selectedTab='home';
const last={power:{active:true,phase:'error',failure:'shutdown_servo_stop_unconfirmed'}};
const crypto={randomUUID:()=> 'b'.repeat(32)};
async function request(path,body){calls.push([path,body])}
"""
        check = """
(async()=>{
 const job={request_id:'a'.repeat(32),target:'shutdown',status:'running',at:0};
 const state={available:true,jobs:[job]};
 shutdownId=job.request_id;
 renderControl(state);
 assert($('poweroff').disabled);
 job.status='failed';
 renderControl(state);
 assert(!$('poweroff').disabled);
 assert($('poweroff-message').textContent.includes('Arduino'));
 assert.equal(shutdownId,null);
 $('poweroff').onclick();
 assert.equal(calls.length,0);
 await $('poweroff-apply').onclick();
 assert.equal(calls.length,1);
 assert.equal(calls[0][1].request_id,'b'.repeat(32));
 assert(calls[0][1].confirmed);
 assert($('poweroff').disabled);
 last.power={active:true,phase:'latched'};
 assert(!canRetryShutdown(last.power));
 assert(shutdownNotice(last.power).includes('interrompue'));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(['node'], input=(fixture+SCRIPT+check).encode(), timeout=10, check=True)
