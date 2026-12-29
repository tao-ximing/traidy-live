"""Starts one local model on loopback and stops it again: with service("q4", folder) as (url, alias)."""
import json,os,subprocess,time,requests,yaml,socket
from pathlib import Path
from contextlib import contextmanager
from models import resolve
ROOT=Path(__file__).resolve().parent
WORK=ROOT.parents[1]
USES=yaml.safe_load((ROOT/"config/models.yaml").read_text())["uses"]
HTTP=requests.Session()
HTTP.trust_env=False

@contextmanager
def service(name,folder,*,realtime=False,steady=False,slots=1):
    """steady: one request at a time, seen images kept, one prompt opening for actions and checks (steady.py).
    slots: how many prompts a llama.cpp server keeps, so that one does not push out another."""
    key=USES[name]
    weight=Path(resolve(key))
    if not weight.is_file(): raise FileNotFoundError(weight)
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=s.getsockname()[1]
    url=f"http://127.0.0.1:{port}"
    env=os.environ.copy()
    cwd=ROOT
    alias=name
    if name!="q4":
        binary=os.environ.get("LLAMA_SERVER",str(WORK/"shared/llama.cpp-b11193/llama-server.exe"))
        cmd=[binary,"-m",str(weight),"--mmproj",resolve(key,"mmproj"),"--alias",name,
             "-ngl","999","-c","8192","-np",str(slots),"-fa","on","--jinja","--host","127.0.0.1",
             "--port",str(port),"--no-webui"]
        if name=="h35":cmd+=["--n-cpu-moe","24"]
    else:
        cwd=Path(os.environ.get("BASALT_DIR",WORK/"tools/basalt/v0.7.3/basalt-v0.7.3-windows-x64"))
        alias="qwen4-basalt"
        config=folder/"basalt.json"
        # The engine locks about 12 GB of this 31 GB machine. Below its reserve (2 GB by default) requests wait up to
        # 30 s or are stopped, which an ordinary desktop reaches: keep 1 GB and a smaller checkpoint pool.
        room={"ram-reserve-mib":1024,"checkpoint-pool-mib":1536} if realtime or steady else {}
        # Left alone it fills free memory (16 GB) and starves whatever is opened next. The experts need 7.4 GB; at 8 the
        # answers were as fast (22 screens each: median 693 ms against 680) and 4 GB more stayed free.
        if room: room["resident-budget-gib"]=float(os.environ.get("BASALT_RAM_GIB","8"))
        if os.environ.get("BASALT_VRAM_RESERVE_MIB"): room["vram-reserve-mib"]=int(os.environ["BASALT_VRAM_RESERVE_MIB"])
        config.write_text(json.dumps(dict(version=2,models=[{**room,"model":str(weight),"alias":alias,"gpu":0,"kv":"int8","max-context":int(os.environ.get("BASALT_MAX_CONTEXT","16384")),"vision":"dynamic","reasoning-effort":"low"}],server={"port":port})))
        bins=[cwd/".venv/Lib/site-packages/nvidia/cu13/bin/x86_64",Path(os.environ["LOCALAPPDATA"])/"Strata/components/engine/0.1.73-windows-x86_64-cuda-cuda13",cwd/".venv/Scripts"]
        env["PATH"]=os.pathsep.join(map(str,bins))+os.pathsep+env["PATH"]
        cmd=[str(cwd/"bin/basalt.exe"),"serve","--config",str(config)]
        if realtime or steady:
            cmd=[str(cwd/".venv/Scripts/python.exe"),str(ROOT/"stream_server.py"),"--engine-bin",str(cwd/"bin/basalt.exe"),"--config",str(config),*(["--one-opening"] if steady else ["--max-running","2"]),"--media-cache"]
    with (folder/"engine.log").open("wb") as f:
        p=subprocess.Popen(cmd,cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                if p.poll() is not None: raise RuntimeError("engine exited, inspect engine.log")
                try:
                    if HTTP.get(url+"/health",timeout=2).ok:break
                except requests.RequestException:pass
                time.sleep(.4)
            else:raise TimeoutError("startup")
            yield url,alias
        finally:
            if p.poll() is None:
                subprocess.run(["taskkill","/PID",str(p.pid),"/T","/F"],capture_output=True)
                p.wait(timeout=20)
