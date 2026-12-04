# -*- coding: utf-8 -*-
"""aardio 美化界面的验收工具（Windows / Python 3 + Pillow）。

美化的问题几乎都无法靠眼睛发现：文字发虚、1px 残影、贴边差 2px。
这个脚本把五件事做完：

    python verify_layout.py shot  out.png [--max|--restore]   截图（PrintWindow，不怕被遮挡）
    python verify_layout.py fonts                            枚举所有子窗口字体，非雅黑的列出来
    python verify_layout.py rects                            打印每个控件在客户区里的坐标
    python verify_layout.py rounds 3 out_prefix              连续 3 轮最大化/还原 + 逐像素比对
    python verify_layout.py perf 12                          外部墙钟量缩放/最大化耗时

配套说明见 references/gui-styling.md §6、§9。

前提：程序已经运行（IDE 里 F5，或直接跑 dist 下的 exe）。
窗口按「类名以 AARDIO_FORM 开头 + 面积够大」识别，不按标题 —— 因为 IDE 的窗口标题
里也含工程名，按标题匹配会抓到 IDE。
"""
import ctypes
import sys
import time
from ctypes import wintypes

from PIL import Image

u = ctypes.WinDLL("user32", use_last_error=True)
g = ctypes.WinDLL("gdi32", use_last_error=True)
CB = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

SW_MINIMIZE, SW_MAXIMIZE, SW_RESTORE = 6, 3, 9


# --------------------------------------------------------------------------
# 基础
# --------------------------------------------------------------------------
def cls_of(h):
    b = ctypes.create_unicode_buffer(128)
    u.GetClassNameW(h, b, 128)
    return b.value


def text_of(h):
    n = u.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, b, n + 1)
    return b.value


def find_app(timeout=25, min_w=800, min_h=600):
    """按类名找 aardio 窗体（AARDIO_FORM / AARDIO_FORM1 ...），取面积最大的那个。"""
    end = time.time() + timeout
    while time.time() < end:
        hits = []

        def cb(h, l):
            if not u.IsWindowVisible(h):
                return True
            if not cls_of(h).startswith("AARDIO_FORM"):
                return True
            r = wintypes.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            w, hh = r.right - r.left, r.bottom - r.top
            if w < min_w or hh < min_h:
                return True
            hits.append((h, w * hh))
            return True

        u.EnumWindows(CB(cb), 0)
        if hits:
            return max(hits, key=lambda x: x[1])[0]
        time.sleep(0.4)
    return None


def hide_ide(win):
    """IDE 主窗口常压在上面，且 SetForegroundWindow 会被前台锁拒绝 —— 直接最小化它。"""

    def cb(h, l):
        if h != win and u.IsWindowVisible(h) and cls_of(h).startswith("Afx:"):
            u.ShowWindow(h, SW_MINIMIZE)
        return True

    u.EnumWindows(CB(cb), 0)
    time.sleep(0.3)


def children(win):
    out = []

    def cb(h, l):
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        p = wintypes.POINT(0, 0)
        u.ClientToScreen(win, ctypes.byref(p))
        out.append((cls_of(h), text_of(h).replace("\r\n", " / ")[:26],
                    r.left - p.x, r.top - p.y, r.right - r.left, r.bottom - r.top))
        return True

    u.EnumChildWindows(win, CB(cb), 0)
    return out


# --------------------------------------------------------------------------
# 截图：PrintWindow(PW_RENDERFULLCONTENT) —— 不依赖窗口是否在最前
# --------------------------------------------------------------------------
class BIH(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


def grab(win):
    r = wintypes.RECT()
    u.GetWindowRect(win, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = u.GetWindowDC(win)
    mdc = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, w, h)
    g.SelectObject(mdc, bmp)
    ok = u.PrintWindow(win, mdc, 2)          # 2 = PW_RENDERFULLCONTENT
    bi = BIH()
    bi.biSize = ctypes.sizeof(BIH)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(win, hdc)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1)
    return img.convert("RGB"), ok, (w, h)


# --------------------------------------------------------------------------
# 字体：所有子窗口的 WM_GETFONT 必须是 Microsoft YaHei UI
# --------------------------------------------------------------------------
class LOGFONT(ctypes.Structure):
    _fields_ = [("lfHeight", ctypes.c_long), ("lfWidth", ctypes.c_long),
                ("lfEscapement", ctypes.c_long), ("lfOrientation", ctypes.c_long),
                ("lfWeight", ctypes.c_long), ("lfItalic", ctypes.c_byte),
                ("lfUnderline", ctypes.c_byte), ("lfStrikeOut", ctypes.c_byte),
                ("lfCharSet", ctypes.c_byte), ("lfOutPrecision", ctypes.c_byte),
                ("lfClipPrecision", ctypes.c_byte), ("lfQuality", ctypes.c_byte),
                ("lfPitchAndFamily", ctypes.c_byte), ("lfFaceName", ctypes.c_wchar * 32)]


def cmd_fonts(win, want="Microsoft YaHei UI"):
    rows = []

    def cb(h, l):
        hf = u.SendMessageW(h, 0x0031, 0, 0)          # WM_GETFONT
        lf = LOGFONT()
        if hf and g.GetObjectW(hf, ctypes.sizeof(lf), ctypes.byref(lf)):
            rows.append((lf.lfFaceName, lf.lfHeight, lf.lfWeight,
                         cls_of(h), text_of(h).replace("\r\n", " / ")[:24]))
        return True

    u.EnumChildWindows(win, CB(cb), 0)
    bad = [r for r in rows if r[0] != want]
    for face, h, weight, cls, txt in rows:
        flag = "" if face == want else "   <<< 不是雅黑"
        print(f"{face:22} h={h:4} w={weight:3}  [{cls:9}] {txt}{flag}")
    print(f"\n共 {len(rows)} 个有字体的控件，其中 {len(bad)} 个不是 {want}")
    if bad:
        print("→ 这些控件漏了 font=LOGFONT(...)，中文会走字体回退，看起来发虚。")
        print("  见 references/gui-styling.md §6")
    return 0 if not bad else 1


def cmd_rects(win):
    r = wintypes.RECT()
    u.GetClientRect(win, ctypes.byref(r))
    print(f"客户区 {r.right}x{r.bottom}")
    for cls, txt, x, y, w, h in children(win):
        print(f"  {cls:9} ({x:4},{y:4}) {w:4}x{h:<4} {txt}")
    return 0


def cmd_shot(win, out, mode=""):
    hide_ide(win)
    if mode == "max":
        u.ShowWindow(win, SW_MAXIMIZE)
        time.sleep(1.6)
    elif mode == "restore":
        u.ShowWindow(win, SW_RESTORE)
        time.sleep(1.0)
    img, ok, size = grab(win)
    img.save(out)
    print(f"PrintWindow ok={ok} size={size} -> {out}")
    return 0


def diff_count(a, b):
    pa, pb = a.load(), b.load()
    n = 0
    for y in range(min(a.size[1], b.size[1])):
        for x in range(min(a.size[0], b.size[0])):
            if pa[x, y] != pb[x, y]:
                n += 1
    return n


def cmd_rounds(win, n, prefix):
    """连续 n 轮 最大化→还原，每轮截一张，最后与首帧逐像素比对。
    判据：残影会表现为「某块区域整片差异」，而不是边缘 1px 的抗锯齿差异。"""
    hide_ide(win)
    u.ShowWindow(win, SW_RESTORE)
    time.sleep(1.0)
    base, _, _ = grab(win)
    base.save(f"{prefix}_base.png")
    print(f"首帧 {base.size} -> {prefix}_base.png")

    for i in range(1, n + 1):
        u.ShowWindow(win, SW_MAXIMIZE)
        time.sleep(1.2)
        u.ShowWindow(win, SW_RESTORE)
        time.sleep(1.0)
        img, _, _ = grab(win)
        img.save(f"{prefix}_r{i}.png")
        d = diff_count(base, img)
        total = img.size[0] * img.size[1]
        print(f"第 {i} 轮：差异像素 {d} / {total} ({d * 100.0 / total:.3f}%) -> {prefix}_r{i}.png")
    print("\n差异为 0 或只有窗口边缘几十个像素 = 正常；某个矩形区域几千像素 = 残影。")
    return 0


def cmd_perf(win, n=12):
    """外部墙钟量缩放/最大化耗时 —— 唯一可信的口径。
    内部 time.performance 埋点量不到内置 WM_SIZE 那段遍历，会给出假结论。
    跨线程 SetWindowPos / SendMessage(SC_MAX) 都是同步的，可以量到真实处理耗时。
    判据：改尺寸稳定在 100ms 上下为正常；逐次恶化（400→900）说明直绘控件没走快速路径。"""
    hide_ide(win)
    u.ShowWindow(win, SW_RESTORE)
    time.sleep(1.0)
    SWP = 0x0002 | 0x0004 | 0x0010      # NOMOVE | NOZORDER | NOACTIVATE
    SC_MAX, SC_REST = 0xF030, 0xF120

    def stat(ts, label):
        s = sorted(ts)
        print(f"{label} 平均 {sum(ts)/len(ts):.0f}ms  中位 {s[len(s)//2]:.0f}ms  最大 {max(ts):.0f}ms")
        print("    逐次: " + " ".join(f"{x:.0f}" for x in ts))

    # 预热一次，不计入
    u.SetWindowPos(win, 0, 0, 0, 1000, 760, SWP)
    time.sleep(0.6)

    ts = []
    for i in range(n):
        t = time.perf_counter()
        u.SetWindowPos(win, 0, 0, 0, 1000 + (i + 1) * 60, 760 + (i + 1) * 20, SWP)
        ts.append((time.perf_counter() - t) * 1000.0)
        time.sleep(0.35)
    stat(ts, "[改尺寸]")

    u.PostMessageW(win, 0x0112, SC_REST, 0)
    time.sleep(1.0)
    tmx, trs = [], []
    for _ in range(4):
        t = time.perf_counter(); u.SendMessageW(win, 0x0112, SC_MAX, 0)
        tmx.append((time.perf_counter() - t) * 1000.0); time.sleep(1.2)
        t = time.perf_counter(); u.SendMessageW(win, 0x0112, SC_REST, 0)
        trs.append((time.perf_counter() - t) * 1000.0); time.sleep(1.2)
    stat(tmx, "[最大化]")
    stat(trs, "[还原]")
    print("\n参考（1000×760 / 8 片 bkplus 卡片 / 40+ 控件）：")
    print("  未优化   改尺寸 726ms  最大化 995ms  还原 958ms")
    print("  已优化   改尺寸 103ms  最大化 129ms  还原 124ms")
    return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    args = sys.argv[2:]

    win = find_app()
    if not win:
        print("没找到 aardio 窗体：先让程序运行起来（或在 IDE 里 F5）")
        return 1
    print(f"窗口 {win} | {cls_of(win)} | {text_of(win)}")

    if cmd == "fonts":
        return cmd_fonts(win)
    if cmd == "rects":
        return cmd_rects(win)
    if cmd == "shot":
        out = args[0] if args else "shot.png"
        mode = ""
        if "--max" in args:
            mode = "max"
        elif "--restore" in args:
            mode = "restore"
        return cmd_shot(win, out, mode)
    if cmd == "rounds":
        n = int(args[0]) if args else 3
        prefix = args[1] if len(args) > 1 else "round"
        return cmd_rounds(win, n, prefix)
    if cmd == "perf":
        n = int(args[0]) if args else 12
        return cmd_perf(win, n)

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
