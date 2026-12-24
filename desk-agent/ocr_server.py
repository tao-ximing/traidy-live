"""Loopback-only OCR service: POST PNG bytes to /ocr, get [{text, box:[x0,y0,x1,y1], score}] in image pixels."""
import os, io, json, time
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", os.path.join(os.environ.get("MODEL_CACHE", os.path.expanduser(r"~\work\model-cache")), "paddlex"))
from http.server import BaseHTTPRequestHandler, HTTPServer
import numpy as np
from PIL import Image
from paddleocr import PaddleOCR
eng = PaddleOCR(text_detection_model_name="PP-OCRv6_small_det", text_recognition_model_name="PP-OCRv6_small_rec",
                use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False)
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        im = Image.open(io.BytesIO(self.rfile.read(n))).convert("RGB")
        t = time.perf_counter()
        r = eng.predict(np.array(im)[:, :, ::-1].copy(), text_det_limit_type="max", text_det_limit_side_len=1920)[0]
        out = [{"text": tx, "box": [int(v) for v in b], "score": round(float(s), 3)}
               for tx, b, s in zip(r["rec_texts"], r["rec_boxes"], r["rec_scores"]) if tx.strip()]
        body = json.dumps({"lines": out, "sec": round(time.perf_counter() - t, 3)}, ensure_ascii=False).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
print("ocr ready", flush=True)
HTTPServer(("127.0.0.1", 18093), H).serve_forever()
