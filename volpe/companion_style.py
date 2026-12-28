STYLE = r"""<style>
:root{background:#080e1b;color:#f2f7ff;font-family:"Segoe UI",system-ui,sans-serif;--line:#243450;--light:#9eb2d1;--sky:#64d6ff}
body{display:block;padding:0 20px 110px;background:radial-gradient(ellipse at 55% -20%,#142748,transparent 65%);min-height:100vh}
main{max-width:1200px;width:100%;margin:auto;padding-left:235px;position:relative}
header{height:88px;margin:0;justify-content:space-between;gap:8px}
.logo{color:white;font-size:21px;letter-spacing:2px;display:flex;gap:10px;align-items:center}
.logo:before{content:"";width:31px;height:29px;background:linear-gradient(140deg,#9efaff,#278aff);clip-path:polygon(0 0,34% 22%,66% 22%,100% 0,89% 65%,50% 100%,11% 65%,25% 44%,50% 70%,75% 44%,50% 50%,25% 44%,11% 65%)}
.logo small{font-size:11px;letter-spacing:1px;color:var(--light)}
#connection{font-size:13px}#dot{width:8px;height:8px}
.glyph{width:21px;height:21px;stroke:currentColor;stroke-width:1.8;stroke-linejoin:round;stroke-linecap:round;fill:none;flex:none}
button,.secondary,select,input,textarea,.tabs button{background:#15233b;border:1px solid #324565;color:#e8f2ff;min-height:44px;font-size:15px;border-radius:13px}
button{transition:background .15s;font-weight:600;cursor:pointer}button:hover:not(:disabled){background:#25416a}
button:focus-visible,input:focus-visible,textarea:focus-visible{outline:2px solid var(--sky);outline-offset:2px}
.primary,#start{display:flex;align-items:center;justify-content:center;gap:10px;background:linear-gradient(110deg,#78e5ff,#4da9ff);color:#041831;border:0;padding:15px 21px}
.primary:hover:not(:disabled),#start:hover:not(:disabled){background:#97e6ff}
.tabs:not(.subnav){display:flex;position:absolute;top:88px;left:0;flex-direction:column;width:210px}
.tabs button{display:flex;align-items:center;gap:13px;flex:none;padding:15px;text-align:left;color:var(--light);background:transparent;border:1px solid transparent}
.tabs button[aria-selected=true],.tabs button.current{color:var(--sky);background:#102948;border-color:#204A73}
.subnav{display:flex;flex-wrap:wrap;gap:4px}.subnav button{font-size:13px;padding:9px}
.card,.component,details,.tiles>div,.shortcuts button,.sliderGroup{background:#101b2e;border:1px solid var(--line);border-radius:20px;min-width:0}
.card{padding:clamp(18px,3vw,35px)}.card h1{margin-top:0}h1{line-height:1.13}h2,.sectionHead h2{font-size:19px;letter-spacing:-.45px;margin:0}
p,.note,small,footer,.component dt,summary{color:var(--light)}details,.sliderGroup{padding:17px}summary{font-weight:600}
#home-panel{background:none;padding:0;border:none}.hero,#preview{background:radial-gradient(ellipse at 73% 47%,#12509b80,transparent 55%),linear-gradient(120deg,#101f3c,#0e2548);border-radius:24px;position:relative;overflow:hidden}
.hero{display:flex;flex-direction:row-reverse;align-items:center;justify-content:space-between;border:1px solid #25436c;padding:24px 4%;min-height:315px}
.fox{width:48%;display:block;max-width:390px;filter:drop-shadow(0 6px 17px #0785ff40)}
.robotEyes,[data-mouth]{filter:drop-shadow(0 0 6px #20dbff)}
.robotEyes{transform-origin:160px 131px;animation:blink 5.2s infinite}
@keyframes blink{0%,95%,100%{transform:scaleY(1)}97%{transform:scaleY(.06)}}
.sleeping .robotEyes,#preview.TIRED .robotEyes{animation:none;transform:scaleY(.12)}
.heroText{width:52%}.hero h1{font-size:clamp(32px,4vw,46px);letter-spacing:-1.7px;margin:14px 0 6px}.hero p{margin:0 0 23px;font-size:15px}.kicker{color:var(--sky);font-size:11px;letter-spacing:2px;font-weight:700}
.sectionHead,.link,.shortcuts button,.tiles>div,.slab,.confirmation{display:flex;align-items:center;gap:10px}
.sectionHead{margin:21px 0 11px;justify-content:space-between}.link{flex:none;font-size:14px;color:var(--sky);background:transparent;border:0;padding:5px}
.tiles,.shortcuts,#emotions{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}.tiles{grid-template-columns:repeat(4,minmax(0,1fr))}
.tiles>div{padding:19px;align-items:flex-start;flex-direction:column;gap:7px}.tiles .glyph,.shortcuts .glyph{color:var(--sky)}.tiles span{font-size:13px;color:var(--light)}.tiles b{font-size:23px;font-weight:600}
.shortcuts button{padding:18px}.shortcuts .glyph:last-child{margin-left:auto;width:17px}#updated{margin-top:8px;font-size:12px}
#safety{display:flex;gap:10px;position:fixed;bottom:0;left:0;right:0;padding:12px max(16px,calc((100vw - 960px)/2)) calc(12px + env(safe-area-inset-bottom));background:#090f1df7;border-top:1px solid var(--line);z-index:5}
#safety button{flex:1;margin:0;position:static;min-height:48px;padding:11px;font-size:14px}
#emergency{background:#421d2e;color:#ffacb6;border-color:#7b3246;box-shadow:none}
#sleep-status{margin:10px 0}#message:empty,#notice:empty{display:none}#notice,#message{color:#ffd399;background:#34283a;padding:10px;border-radius:10px;position:sticky;top:5px;z-index:3}
#timer{color:var(--sky);margin:10px 0}#timer.inactive{display:none}
#connection{color:#bfd6f3}#dot.connected{background:#61e9c2}
#conversation-panel .status-grid>div{background:#0b1528;border:1px solid var(--line)}
#conversation-panel .status-grid b{color:white}
#notice:not(:empty),#message:not(:empty){position:fixed;top:6px;left:50%;transform:translateX(-50%);width:min(94%,600px);z-index:7;box-shadow:0 5px 20px #050813;cursor:pointer}#microphone{display:flex;align-items:center;gap:10px;margin:10px 0}#microphone.active .glyph{color:var(--sky);animation:pulse 1s infinite alternate}@keyframes pulse{to{opacity:.4;transform:scale(.9)}}
#preview .fox{width:245px;margin:auto}#preview{margin-bottom:14px;background:radial-gradient(ellipse,#123864,#0b1529)}
#preview.SURPRISED .robotEyes{transform:scaleY(1.3);animation:none}
#preview.CURIOUS .fox{transform:rotate(-10deg)}
button[aria-pressed=true]{color:var(--sky);border-color:var(--sky);background:#12325b}
.confirmation{margin:22px 0;font-size:14px}.confirmation input{width:21px;height:21px;min-height:0;accent-color:var(--sky)}
.sliderGroup{margin-top:17px;background:#0b1628}.slab{justify-content:space-between}output{color:var(--sky);font-variant-numeric:tabular-nums}
input[type=range]{padding:0;accent-color:#50c7ff;cursor:pointer;margin:0 0 12px}.sliderGroup button,#express,#reveal{width:100%}
textarea{width:100%;font:inherit;padding:12px;resize:vertical;margin-top:8px}.danger{color:#ffacb6}
#entries article{border-top:1px solid var(--line);padding:18px 0;margin-top:14px}#entries button{margin-right:8px}
#more{display:none}#menu{position:fixed;bottom:150px;right:12px;background:#101d33;border:1px solid #38547c;border-radius:18px;padding:8px;z-index:9;box-shadow:0 8px 40px #0009}#menu button{display:flex;width:100%;gap:10px;background:transparent;border:0}
@media(max-width:900px){
main{padding:0;max-width:720px}header{height:68px}body{padding:0 14px calc(165px + env(safe-area-inset-bottom))}
.tabs:not(.subnav){position:fixed;top:auto;bottom:0;right:0;width:100%;margin:0;padding:6px 4px calc(6px + env(safe-area-inset-bottom));background:#0b1425;flex-direction:row;z-index:6;gap:0}
.tabs:not(.subnav) button{flex:1;justify-content:center;font-size:11px;letter-spacing:-.25px;padding:7px 1px;gap:5px;flex-direction:column}
#tab-personality,#tab-faces,#tab-status{display:none}#more{display:flex}
#safety{bottom:calc(69px + env(safe-area-inset-bottom));padding:9px 14px}
.subnav{display:grid;grid-template-columns:1fr 1fr}.subnav button{justify-content:center}
.card,.component{overflow-wrap:anywhere}.component{padding:12px}.controls button{min-width:0}
}
@media(max-width:600px){
.logo small{display:none}.hero{flex-direction:column;padding:8px 16px 21px;text-align:center;background:radial-gradient(ellipse at 50% 30%,#153e73,transparent 70%),#101f3a}
.heroText{width:100%}.hero h1{font-size:31px;margin-top:10px}.hero p{margin-bottom:15px}.fox{width:235px;margin-bottom:-5px}
#talkLink{width:100%}.tiles{grid-template-columns:1fr 1fr;gap:9px}.tiles>div{display:grid;grid-template-columns:21px 1fr;padding:13px;gap:5px 9px;border-radius:16px}.tiles b{grid-column:2;font-size:19px}.tiles span{font-size:12px}
.shortcuts button{font-size:13px;padding:13px;gap:6px}.shortcuts .glyph:last-child{display:none}
.sectionHead{margin:12px 0 6px}.choice{flex-wrap:wrap;gap:8px}.choice select{margin:0;width:100%}
#safety button{font-size:13px}.status-head{flex-wrap:wrap}.status-head button{flex:auto}
}
@media(min-width:901px){.tabs:not(.subnav){position:sticky;float:left;margin-left:-235px;top:22px}}
@media(max-width:360px){.tabs:not(.subnav) button{font-size:10px}.tiles>div{padding:9px;gap:5px}.tiles span{font-size:11px}.logo{font-size:17px;gap:6px}.heroText .primary{font-size:13px;padding:13px 6px}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>"""
