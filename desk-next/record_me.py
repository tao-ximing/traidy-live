"""Reads out nothing, records you: 20 sentences, one wav and one txt each, to compare recognizers on your own voice.

  python record_me.py        Enter starts and ends a sentence, r + Enter repeats the last one, q + Enter stops

They stay in runtime/my_voice; delete the folder when they are no longer needed. "…" means: pause there as if thinking."""

import sys
import threading
from pathlib import Path

import numpy as np

import live_asr

TO = Path(__file__).resolve().parent / "runtime" / "my_voice"
TEXTS = """打开计算器，算一下一百二十八乘以五百。
用计算器算六万四千减去一千…零五十八。
打开 Steam，进到 library 里面。
打开雀魂麻将，然后点段位场。
然后去…Chrome 里面搜一下雀魂怎么玩。
不是关掉，是打开 Steam。
把这个窗口关掉，再把 calculator 也关了。
视频就别看了，搜那种文字的教程就好。
这一把我应该打哪一张牌？
为什么要把北打出去呢？
你先等一下，下一张牌进来之后看一眼再出。
把这个标题放到页面的正中间。
Open the calculator and work out 128 times 500.
Okay, then minus one thousand … and fifty-eight.
Open a blank page in Word and type the result into it.
I need a title on this page. The title is … calculator result.
The title needs to be in the center of the page.
Search for the weather in Melbourne tomorrow.
No, I mean the other window, the one on the left.
Go to the Steam library and open the last game I played.""".splitlines()


def record():
    import sounddevice as sd
    parts, over = [], threading.Event()
    with sd.InputStream(samplerate=live_asr.RATE, channels=1, dtype="float32", callback=lambda data, *_: over.is_set() or parts.append(data[:, 0].copy())):
        input("   录音中……说完按回车 ")
        over.set()
    return np.concatenate(parts) if parts else np.zeros(0, np.float32)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    TO.mkdir(parents=True, exist_ok=True)
    n = 0
    while n < len(TEXTS):
        print(f"\n[{n + 1}/{len(TEXTS)}]  {TEXTS[n]}")
        key = input("   回车开始，r 重录上一句，q 结束 ").strip().lower()
        if key == "q":
            break
        if key == "r":
            n = max(0, n - 1)
            continue
        sound = record()
        if len(sound) < live_asr.RATE or np.abs(sound).max() < 0.01:
            print("   几乎没有声音，再来一次")
            continue
        live_asr.save(sound, TO / f"{n:02}.wav")
        (TO / f"{n:02}.txt").write_text(TEXTS[n], encoding="utf-8")
        n += 1
    print(f"\n录好 {n} 句，在 {TO}")


if __name__ == "__main__":
    main()
