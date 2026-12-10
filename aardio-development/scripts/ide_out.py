#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读 aardio IDE 的「输出面板」文字，以及机器上所有的 #32770 对话框文字。

为什么需要它
------------
aardio 有两类错误，出没的地方完全不同，而且**都不会**出现在你的日志文件里：

    编译期错误（语法错）  -> 只写进 IDE 底部的输出面板，不弹框、脚本一行都不跑
    运行时异常           -> 弹 #32770 模态框（同一条语句只弹一次，之后静默）

于是"脚本没反应"最常见的两种死法都不给任何线索：
    · 日志文件根本不存在        -> 语法错，去读 IDE 面板
    · 脚本跑起来了但窗口不出现  -> 运行时错误框把线程卡在模态循环里

两个都只能靠本脚本读窗口文字，不要靠截屏猜（IDE 常被别的窗口挡住）。

用法
----
    python scripts/ide_out.py                 # 自动找 IDE 窗口（标题含 .aardio），打印输出面板
    python scripts/ide_out.py 关键字           # 只找标题含该关键字的 IDE 窗口
    python scripts/ide_out.py --dialogs       # 顺带枚举全部 #32770 对话框的文字
    python scripts/ide_out.py --dialogs 关键字

⚠ 必须在**同一条 shell 命令**里「起 IDE + 运行脚本 + 调用本脚本」：
  shell 一结束，后台起的 aardio.exe 就被回收了（见 references/ide-automation.md）。
"""
import ctypes
import ctypes.wintypes as wt
import sys

u = ctypes.WinDLL("user32", use_last_error=True)
u.SendMessageW.restype = ctypes.c_ssize_t
u.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u.GetWindowTextLengthW.argtypes = [wt.HWND]
u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_GETWINDOWTEXT = 0x000D


def _cls(h):
    b = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(h, b, 256)
    return b.value


def _title(h):
    n = u.GetWindowTextLengthW(h)
    if not n:
        return ""
    b = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, b, n + 1)
    return b.value


def _text(h):
    """跨进程读控件文字：只能 WM_GETTEXTLENGTH + WM_GETTEXT。

    GetWindowTextW 对别的进程的 Edit/RichEdit 返回空（它只对本进程的窗口发消息），
    但 Static/Button 的文字就是窗口标题，所以两种都试。
    注意 lParam 要传 ctypes 转出来的指针整数，直接传 buffer 会 ArgumentError。
    """
    n = u.SendMessageW(h, WM_GETTEXTLENGTH, 0, 0)
    if n > 0:
        b = ctypes.create_unicode_buffer(n + 2)
        u.SendMessageW(h, WM_GETTEXT, n + 2, ctypes.cast(b, ctypes.c_void_p).value)
        if b.value.strip():
            return b.value
    return _title(h)


def _children(h):
    out = []
    u.EnumChildWindows(h, _WNDENUMPROC(lambda w, l: (out.append(w), True)[1]), 0)
    return out


def _toplevels():
    out = []
    u.EnumWindows(_WNDENUMPROC(lambda w, l: (out.append(w), True)[1]), 0)
    return out


def dump_ide(key):
    ides = [h for h in _toplevels() if key in _title(h)]
    if not ides:
        print(f"[ide_out] 没找到标题含 {key!r} 的 IDE 窗口（IDE 没起来？或被回收了？）")
        return False
    for ide in ides:
        print(f"=== IDE {hex(ide)}  {_title(ide)}")
        for h in _children(ide):
            c = _cls(h)
            t = _text(h)
            if not t.strip():
                continue
            # 编辑器和输出面板都是 RichEdit；工具条/状态栏文字量很小，按长度过滤掉
            if c.lower().startswith("richedit") or len(t) > 40:
                print(f"--- [{c}] {hex(h)}")
                print(t[-3000:])
    return True


def dump_dialogs():
    found = 0
    for h in _toplevels():
        if _cls(h) != "#32770":
            continue
        found += 1
        print(f"=== 对话框 {hex(h)}  {_title(h)}")
        for k in _children(h):
            t = _text(k)
            if t.strip():
                print(f"    [{_cls(k)}] {t}")
    if not found:
        print("[ide_out] 当前没有 #32770 对话框（运行时错误框可能已经被关掉/还没弹）")
    return found > 0


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    want_dialogs = "--dialogs" in argv
    key = args[0] if args else ".aardio"

    ok_ide = dump_ide(key)
    if want_dialogs:
        print()
        dump_dialogs()
    return 0 if ok_ide or want_dialogs else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
