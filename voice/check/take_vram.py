"""Another program on the graphics card, to see how the engine fares beside it: one that holds memory, one that keeps the card busy, or both.

  python check/take_vram.py MIB [ROUNDS] [WRITES]      ends when its standard input closes

ROUNDS a second (10) it writes WRITES times (once for every 128 MiB it holds) 128 MiB. Memory it does not touch Windows may put aside."""
from __future__ import annotations

import ctypes
import sys
import threading

CHUNK = 128  # MiB


def main() -> int:
    size = int(sys.argv[1])
    rounds = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
    writes = int(sys.argv[3]) if len(sys.argv) > 3 else size // CHUNK
    cuda = ctypes.WinDLL("nvcuda.dll")

    def call(name: str, *args: object) -> None:
        code = getattr(cuda, name)(*args)
        if code:
            raise RuntimeError(f"{name}: CUDA error {code}")

    context, device = ctypes.c_void_p(), ctypes.c_int()
    call("cuInit", 0)
    call("cuDeviceGet", ctypes.byref(device), 0)
    call("cuCtxCreate_v2", ctypes.byref(context), 0, device)
    held = []
    for _ in range(size // CHUNK):
        at = ctypes.c_uint64()
        call("cuMemAlloc_v2", ctypes.byref(at), ctypes.c_size_t(CHUNK << 20))
        held.append(at)
    over = threading.Event()
    threading.Thread(target=lambda: (sys.stdin.read(), over.set()), daemon=True).start()
    print(f"holding {len(held) * CHUNK} MiB", flush=True)
    while not over.is_set():
        for i in range(writes):
            call("cuMemsetD8_v2", held[i % len(held)], ctypes.c_ubyte(1), ctypes.c_size_t(CHUNK << 20))
        call("cuCtxSynchronize")
        over.wait(1 / rounds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
