import re, time, traceback, sys
from app.core import voices
def main():
    e = voices.make_engine()
    v = e.voices()
    print(len(v), "voices")
    for x in [x for x in v if x.base in ('es','en','ca')]: print("  ", x)
    text = "Hola, esto es una prueba de lectura en voz alta. Son bastantes palabras para medir la velocidad."
    for language in ("es", "en"):
        voice = voices.choose(v, language, locale="")
        print("chosen", language, voice)
        for speed in (0.5, 1, 1.5, 2, 3):
            try:
                a = time.time(); e.speak(text, voice, speed); seen = []; b = time.time() - a
                while time.time() - a < 25:
                    p = e.poll()
                    if p.state == voices.DONE: break
                    if p.place is not None and (not seen or seen[-1] != (p.place, p.length)): seen.append((p.place, p.length))
                    time.sleep(0.01)
                print(speed, "speak", round(b, 2), "total", round(time.time() - a, 2), seen)
            except Exception: traceback.print_exc()
            sys.stdout.flush()
        if voice is None: break
    try:
        e.speak(text, voice, 1); time.sleep(1); e.pause(); print(e.poll()); time.sleep(1); print(e.poll()); e.resume(); time.sleep(.7); print(e.poll()); e.stop(); print("stopped", e.poll())
    except Exception: traceback.print_exc()
    e.close(); print("closed")


if sys.platform!="darwin": main()
else:
    import ctypes, threading
    cf=ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    cf.CFRunLoopRunInMode.argtypes=[ctypes.c_void_p,ctypes.c_double,ctypes.c_bool]
    mode=ctypes.c_void_p.in_dll(cf,"kCFRunLoopDefaultMode")
    t=threading.Thread(target=main); t.start()
    while t.is_alive(): cf.CFRunLoopRunInMode(mode,0.05,False); time.sleep(0.005)
