# -*- coding: utf-8 -*-
"""环境自检：Python/edge-tts/ffmpeg/无头浏览器/中文字体。

用法: python check_env.py
输出每项 OK / MISSING，全部必需项通过时退出码 0。
"""
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import setup_console  # noqa: E402

BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
FONTS = ["msyh.ttc", "simsun.ttc", "STSONG.TTF", "simhei.ttf"]


def main():
    setup_console()
    ok = True

    print(f"python: {sys.version.split()[0]}  ({sys.executable})")
    if sys.version_info < (3, 8):
        ok = False
        print("  [FAIL] 需要 Python 3.8+")

    try:
        import edge_tts  # noqa: F401
        print(f"edge-tts: OK ({getattr(edge_tts, '__version__', '?')})")
    except Exception as e:
        ok = False
        print(f"edge-tts: MISSING ({e}) -> 需用 WorkBuddy 自带 Python 解释器运行")

    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    if ff and fp:
        v = subprocess.run([ff, "-version"], capture_output=True, text=True).stdout.splitlines()[0]
        print(f"ffmpeg: OK ({v.split(' Copyright')[0]})")
    else:
        ok = False
        print("ffmpeg: MISSING（需要 ffmpeg 与 ffprobe 在 PATH 中）")

    hit = next((b for b in BROWSERS if Path(b).exists()), None)
    print(f"browser: {'OK (' + hit + ')' if hit else 'MISSING（Chrome/Edge 均未找到，无法渲染画面）'}")
    if not hit:
        ok = False

    fdir = Path(r"C:\Windows\Fonts")
    missing = [f for f in FONTS if not (fdir / f).exists()]
    print(f"fonts: {'OK（微软雅黑/宋体在位）' if len(missing) < len(FONTS) else 'MISSING（中文字体缺失）'}")

    print("ENV_READY" if ok else "ENV_NOT_READY")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
