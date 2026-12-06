#!/usr/bin/env python3
"""HakiOS v122g (own): the render server's texture log (only while /private/var/ngpu/debug/texture-log exists when it
starts) always logs a refused texture, a surface that is not BGRA, and the first texture of each new shape (sizes and formats), so the
app snapshot surfaces made late in a run are not lost to the every-100th sampling after the first 2000 lines.
usage: v122g-texlog.py <metal-plugin dir>"""
import sys
from pathlib import Path

p = Path(sys.argv[1]) / 'frontend' / 'NativeBridgeMetalFrontend.mm'
s = p.read_text()
if 'v122g: always' not in s:
    a = ''' if(!textureLogTurn())return;
 const uint64_t n=gTexturesLogged.load();'''
    assert s.count(a) == 1
    s = s.replace(a, ''' {   // v122g: always a refusal, a surface that is not BGRA, and the first of each shape; the rest sampled as before
  bool always=!made || (surface && IOSurfaceGetPixelFormat(surface)!=0x42475241);
  const uint64_t shape=((uint64_t)d.width<<40)^((uint64_t)d.height<<20)^((uint64_t)d.pixelFormat<<8)^(surface?(uint64_t)IOSurfaceGetPixelFormat(surface)*2654435761u:1)
                       ^(surface?((uint64_t)IOSurfaceGetWidth(surface)<<28)^((uint64_t)IOSurfaceGetHeight(surface)<<4):0);
  static std::mutex shapeLock;static std::unordered_set<uint64_t> shapes;
  {std::lock_guard<std::mutex> lock(shapeLock);if(shapes.size()<4096 && shapes.insert(shape).second)always=true;}
  if(!textureLogTurn() && !always)return;
 }
 const uint64_t n=gTexturesLogged.load();''')
    p.write_text(s)
print('v122g texture log applied')
