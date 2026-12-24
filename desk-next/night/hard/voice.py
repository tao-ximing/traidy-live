"""Speaks every hard task into runtime/hard_audio (Kokoro, on this computer)."""
import sys
from pathlib import Path
import numpy as np
H=Path(__file__).resolve().parent; N=H.parent.parent; sys.path[:0]=[str(N),str(N.parent/"desk-agent")]
import json,live_asr,live_mouth
OUT=N/"runtime"/"hard_audio"; OUT.mkdir(parents=True,exist_ok=True); tts=live_mouth.voice(); L=json.loads((OUT/"lines.json").read_text(encoding="utf-8"))
for k,(name,text) in enumerate(L.items()):
    f=OUT/f"{name}.wav"
    if f.exists(): continue
    a=tts.generate(text,sid=k%3,speed=1.0); x=np.asarray(a.samples,np.float32); n=int(len(x)*16000/a.sample_rate); x=np.interp(np.linspace(0,len(x),n,endpoint=False),np.arange(len(x)),x).astype(np.float32); l=np.flatnonzero(abs(x)>.01); live_asr.save(x[l[0]:l[-1]+1],f)
print(len(L),"clips")
