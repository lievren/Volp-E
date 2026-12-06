"""Run the actual UI script against inert DOM/HTTP stubs, never a browser/robot."""
import json,shutil,subprocess,unittest,tempfile,threading
from pathlib import Path
from dataclasses import replace
from volpe.calibration_ui import SCRIPT

@unittest.skipUnless(shutil.which('node'),'Node required for JS state tests')
class CalibrationUITests(unittest.TestCase):
    def test_heartbeats_do_not_flash_buttons_and_late_reply_cannot_undo_stop(self):
        harness=r'''
const vm=require('node:vm'),assert=require('node:assert/strict');
const changes=[],elements=new Map();let now=10000;
function element(id){if(!elements.has(id)){let disabled=true;elements.set(id,{id,textContent:'',value:'1500',checked:true,validity:{valid:true},dataset:{},get disabled(){return disabled},set disabled(v){v=!!v;if(v!==disabled)changes.push(id);disabled=v}})}return elements.get(id)}
const steps=[-50,-10,-5,-1,1,5,10,50].map(x=>{const e=element('step'+x);e.dataset.calStep=String(x);return e});
const marks=['minimum_us','centre_us','maximum_us'].map(x=>{const e=element(x);e.dataset.calMark=x;return e});
let state={supported:true,active:false,commanded_us:null,sequence:0,marks:{},saved:null,session_max_seconds:1800,remaining_seconds:1798};
const ctx=vm.createContext({$,Object,Date:class extends Date{static now(){return now}},ERROR_LABELS:{},online:true,auth:{authenticated:true},selectedTab:'conversation',document:{hidden:false,querySelectorAll:s=>s==='[data-cal-step]'?steps:s==='[data-cal-mark]'?marks:[...steps,...marks],addEventListener(){}},window:{addEventListener(){}},confirm:()=>true,setTimeout:()=>0,
 request:async(path,data)=>{if(data.action==='begin')state={...state,active:true,commanded_us:data.initial_us,sequence:0};if(data.action==='step')state={...state,commanded_us:state.commanded_us+data.delta,sequence:state.sequence+1};if(data.action==='stop')state={...state,active:false};return {...state,...(data.action==='begin'?{session:'a'.repeat(32)}:{})}}});
function $(id){return element(id)}
vm.runInContext(CODE,ctx);
(async()=>{
 await ctx.calAction('begin',{initial_us:1500,mechanically_prepared:true});
 changes.length=0;
 for(let i=0;i<20;i++){now+=300;await ctx.calKeep()}
 assert.equal(changes.filter(x=>x.startsWith('step')).length,0,'heartbeat changed button disabled state');
 assert.equal(steps[0].disabled,false);
 await ctx.calAction('step',{delta:50,sequence:1});assert.equal(state.commanded_us,1550);
 now+=250;ctx.calButtons();assert.equal(steps[0].disabled,false);
 let resolve;ctx.request=async(path,data)=>data.action==='keep'?new Promise(r=>resolve=r):({...state,active:false});
 const pending=ctx.calKeep();await Promise.resolve();
 await ctx.calAction('stop');assert.equal(steps[0].disabled,true);
 resolve({...state,active:true});await pending;
 assert.equal(steps[0].disabled,true,'late keep rearmed stopped session');
 assert.equal(vm.runInContext('calSession',ctx),null);
 // A stalled Conversation poll must not disable healthy calibration controls.
 ctx.online=false;
 ctx.request=async(path,data)=>{if(path==='/auth/state')return {authenticated:true};if(data?.action==='stop')state={...state,active:false};if(data?.action==='begin')state={...state,active:true,commanded_us:1500};return {...state,...(data?.action==='begin'?{session:'b'.repeat(32)}:{})}};
 vm.runInContext('calBusy=true',ctx);
 await ctx.calRecover();assert.equal(vm.runInContext('calBusy',ctx),false);
 assert.equal(element('cal-unloaded').checked,false,'recovery must require fresh physical confirmation');
 element('cal-unloaded').checked=true;ctx.calButtons();assert.equal(element('cal-begin').disabled,false);
 await ctx.calAction('begin',{initial_us:1500,mechanically_prepared:true});
 assert.equal(steps[0].disabled,false,'Conversation offline must not block healthy calibration');
})().catch(e=>{console.error(e);process.exitCode=1});
'''.replace('CODE',json.dumps(SCRIPT))
        result=subprocess.run(['node','-e',harness],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_real_http_plus_fifty_then_minus_fifty_does_not_require_reload(self):
        from volpe.config import load_config
        from volpe.core import BrainCore
        from volpe.gaze_settings import GazeSettings
        from volpe.api import CoreServer
        with tempfile.TemporaryDirectory() as folder:
            cfg=replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
                memory_path=Path(folder)/'memory.db',eyes_simulation=True,eyes_firmware='0.8',
                gaze=GazeSettings(travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400))
            core=BrainCore.from_config(cfg)
            server=CoreServer(('127.0.0.1',0),core)
            thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01});thread.start()
            harness=r'''
const vm=require('node:vm'),assert=require('node:assert/strict'),elements=new Map();
function $(id){if(!elements.has(id))elements.set(id,{textContent:'',value:'1500',checked:true,validity:{valid:true},dataset:{},disabled:true});return elements.get(id)}
const steps=[-50,-10,-5,-1,1,5,10,50].map(n=>{const e=$('step'+n);e.dataset.calStep=String(n);return e});
const marks=['minimum_us','centre_us','maximum_us'].map(n=>{const e=$(n);e.dataset.calMark=n;return e});
const ctx=vm.createContext({$,Date,ERROR_LABELS:{},online:true,auth:{authenticated:true},selectedTab:'conversation',document:{hidden:false,querySelectorAll:s=>s==='[data-cal-step]'?steps:s==='[data-cal-mark]'?marks:[...steps,...marks],addEventListener(){}},window:{addEventListener(){}},confirm:()=>true,setTimeout:()=>0,
 request:async(path,data)=>{const r=await fetch(BASE+path,{...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})});const value=await r.json();if(!r.ok)throw Object.assign(Error(value.code||'HTTP error'),{code:value.code});return value}});
vm.runInContext(CODE,ctx);const wait=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 await ctx.calAction('begin',{initial_us:1500,mechanically_prepared:true});
 for(let i=0;i<3;i++){await wait(300);await ctx.calKeep()}
 await ctx.calAction('step',{delta:50,sequence:1});await wait(250);ctx.calButtons();
 assert.equal(steps[0].disabled,false,$('cal-message').textContent);
 assert.ok($('cal-position').textContent.includes('1550'));
 ctx.online=false;
 for(let i=0;i<6;i++){await wait(300);await ctx.calKeep();assert.equal(steps[0].disabled,false,$('cal-message').textContent)}
 await ctx.calAction('step',{delta:-50,sequence:2});await wait(250);ctx.calButtons();
 assert.equal(steps[0].disabled,false,$('cal-message').textContent);
 assert.ok($('cal-position').textContent.includes('1500'));
 await ctx.calAction('stop');assert.equal(steps[0].disabled,true);
})().catch(e=>{console.error(e);process.exitCode=1});
'''.replace('BASE',json.dumps('http://127.0.0.1:'+str(server.server_port))).replace('CODE',json.dumps(SCRIPT))
            try:
                result=subprocess.run(['node','-e',harness],capture_output=True,text=True,timeout=20)
                self.assertEqual(result.returncode,0,result.stderr)
            finally:
                server.shutdown();thread.join(3);server.server_close();core.close()
