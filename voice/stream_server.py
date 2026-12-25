"""Local process adapter to the installed Basalt 0.7.3 Python service."""
from pathlib import Path
import sys,time,uuid
def main():
    sys.path.insert(0,str(Path.cwd()))
    from serve import server,handler
    from serve.engine.process import ProcessEngine
    import continuation,live_session,steady
    one_opening="--one-opening" in sys.argv
    if one_opening:
        sys.argv.remove("--one-opening")
        from serve.models.qwen4 import Qwen4Template
        steady.install(Qwen4Template)
    from serve.api.grammar import GPROMPT_KEY
    if GPROMPT_KEY!=continuation.GPROMPT_KEY:raise SystemExit(f"Basalt grammar offset key changed: {GPROMPT_KEY}")
    continuation.install(ProcessEngine)
    factory=handler.make_handler
    def build(router):
        base=factory(router)
        class Stream(base):
            def _openai(self,req):
                if "live_session" in req:
                    if self.client_address[0]!="127.0.0.1":raise ValueError("loopback only")
                    def turn():
                        self._open_live("session-"+uuid.uuid4().hex,req)
                        self._take_turn(False,messages=[])
                    return live_session.serve(self,req,turn)
                if "live_update" in req or "live_id" in req:
                    if self.client_address[0]!="127.0.0.1":raise ValueError("loopback only")
                    if "live_update" in req:return continuation.observe(self,handler,req)
                    with continuation.session(req.pop("live_id"),req,self):
                        return super()._openai(req)
                if not req.pop("encode_only",False):
                    return super()._openai(req)
                if self.client_address[0]!="127.0.0.1":raise ValueError("loopback only")
                start=time.perf_counter()
                messages,tools,kw=handler.openai_to_messages(req)
                self._open_live("vision-"+uuid.uuid4().hex,req)
                self._take_turn(False,messages=messages)
                self.svc.load()
                begin=time.perf_counter()
                ids,_,_=self.svc.prepare(messages,tools,kw,1,image_access=self._image_access())
                # Discard only this request's combined file. The encoder owns cached features.
                tmp=self.svc.embeddings.path
                if tmp:
                    Path(tmp).unlink(missing_ok=True)
                    self.svc.embeddings.path=None
                self._json(200,dict(tokens=len(ids),queue_ms=(begin-start)*1000,prepare_ms=(time.perf_counter()-begin)*1000))
        return Stream
    handler.make_handler=build
    return server.main()
if __name__=='__main__':raise SystemExit(main())

