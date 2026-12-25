"""Tiny PWA assets, generated without graphics dependencies or remote resources."""
import json
import struct
import zlib
from functools import lru_cache

MANIFEST = json.dumps({'id': '/', 'name': 'Volp-E Companion', 'short_name': 'Volp-E',
    'lang': 'fr', 'start_url': '/', 'scope': '/', 'display': 'standalone',
    'background_color': '#080f13', 'theme_color': '#080f13',
    'icons': [{'src': '/icon%d.png' % size, 'sizes': '%dx%d' % (size, size), 'type': 'image/png'} for size in (192,512)]}).encode()

WORKER = b'''const CACHE='volpe-companion-v140-diagnostics-1';
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(['/','/manifest.webmanifest','/icon192.png','/icon512.png'])).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('volpe-companion-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(e.request.method!=='GET'||u.origin!==self.location.origin)return;
if(!['/','/conversation','/manifest.webmanifest','/icon192.png','/icon512.png'].includes(u.pathname))return;
const key=u.pathname==='/conversation'?'/':u.pathname;
e.respondWith(fetch(e.request).then(r=>{if(r.ok){const copy=r.clone();e.waitUntil(caches.open(CACHE).then(c=>c.put(key,copy)))}return r}).catch(()=>caches.match(key)));});'''


@lru_cache(maxsize=2)
def icon(size):
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            cx, cy = int(x*12/size), int(y*12/size)
            led = 2 <= cx <= 9 and cy == (7 if cx in (2,9) else 8 if cx in (3,8) else 9)
            dot = ((x*12/size-cx-.5)**2+(y*12/size-cy-.5)**2 < .13)
            rows.extend((84,227,210) if led and dot else (8,15,19))
    def chunk(kind, data):
        return struct.pack('!I',len(data))+kind+data+struct.pack('!I',zlib.crc32(kind+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',size,size,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(bytes(rows)))+chunk(b'IEND',b'')
