#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 WM_COPYDATA 驱动 aardio IDE：打开工程 / 运行脚本 / 发送 IDE 指令。

aardio 无法从命令行运行脚本，唯一通道是给 IDE 的 message-only 窗口
(AARDIO_FORM) 发 WM_COPYDATA，载荷是一段 aardio 表字面量：
    {"dispatchIdeCommand";"run"}
    {"dispatchIdeCommand";"openDocument";"C:/proj/test/selftest.aardio"}

子命令：
    find                              列出正在运行的 IDE 窗口
    open  <aproj> [script]            打开工程（可选再打开某脚本），不运行
    run   <aproj> [script]            打开并 F5 运行（最常用）
    cmd   <aproj> <command> [args...] 发送任意 IDE 指令，如 publish / importFile

示例：
    python aardio_ide.py run default.aproj test/selftest.aardio

IDE 路径优先级：环境变量 AARDIO_HOME（目录或 exe 全路径）> 自动探测常见安装位置。
"""
import argparse
import ctypes
import glob
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes

USER32 = ctypes.WinDLL("user32", use_last_error=True)

HWND_MESSAGE = wintypes.HWND(-3)
WM_COPYDATA = 0x4A
SMTO_ABORTIFHUNG = 0x0002
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

DETECT_PATTERNS = [
    r"H:/Extra/aardio-*/aardio.exe",
    r"D:/Extra/aardio-*/aardio.exe",
    r"C:/aardio/aardio.exe",
    r"C:/Program Files/aardio/aardio.exe",
    r"C:/Program Files (x86)/aardio/aardio.exe",
]


class COPYDATASTRUCT(ctypes.Structure):
    _fields_ = [
        ("dwData", ctypes.c_size_t),
        ("cbData", wintypes.DWORD),
        ("lpData", ctypes.c_void_p),
    ]


def cls_of(hwnd):
    buf = ctypes.create_unicode_buffer(300)
    USER32.GetClassNameW(hwnd, buf, 300)
    return buf.value


def title_of(hwnd):
    buf = ctypes.create_unicode_buffer(400)
    USER32.GetWindowTextW(hwnd, buf, 400)
    return buf.value


def pid_of(hwnd):
    pid = wintypes.DWORD()
    USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def frames():
    """所有 aardio IDE 主框架（Afx: 且带 MDIClient 子窗口）。"""
    out = []

    def cb(hwnd, _):
        if cls_of(hwnd).startswith("Afx:") and USER32.FindWindowExW(hwnd, 0, "MDIClient", None):
            out.append(hwnd)
        return True

    USER32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def command_windows(pid):
    """同进程的 message-only AARDIO_FORM 窗口，指令必须发给它们。"""
    out = []
    child = 0
    while True:
        child = USER32.FindWindowExW(HWND_MESSAGE, child, None, None)
        if not child:
            break
        if pid_of(child) == pid and cls_of(child).startswith("AARDIO_FORM"):
            out.append(child)
    return out


def _lit(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return '"' + str(value).replace("\\", "/").replace('"', '\\"') + '"'


def send(hwnd, *args):
    """发一条 IDE 指令：send(hwnd, "dispatchIdeCommand", "run")。"""
    payload = ("{" + ";".join(_lit(a) for a in args) + "}").encode("utf-8")
    buf = ctypes.create_string_buffer(payload, len(payload))
    cds = COPYDATASTRUCT(0xFFFFFFFF, len(payload), ctypes.cast(buf, ctypes.c_void_p))
    result = ctypes.c_size_t()
    return USER32.SendMessageTimeoutW(
        hwnd, WM_COPYDATA, 0, ctypes.byref(cds), SMTO_ABORTIFHUNG, 15000, ctypes.byref(result)
    )


def send_to_ide(pid, *args):
    targets = command_windows(pid)
    for hwnd in targets:
        send(hwnd, *args)
    return len(targets)


def wait_until(cond, timeout, label, quiet=False):
    start = time.time()
    while time.time() - start < timeout:
        try:
            if cond():
                return True
        except Exception:
            pass
        time.sleep(0.3)
    if not quiet:
        print("!! 超时等待:", label)
    return False


def wait_value(fn, timeout, label="", quiet=False):
    """轮询直到 fn() 返回真值，返回该值；超时返回 None。"""
    start = time.time()
    while time.time() - start < timeout:
        try:
            value = fn()
        except Exception:
            value = None
        if value:
            return value
        time.sleep(0.3)
    if not quiet and label:
        print("!! 超时等待:", label)
    return None


def find_ide():
    for frame in frames():
        text = title_of(frame).lower()
        if "aardio" in text or " - " in text:
            return frame
    return None


def ide_exe():
    home = os.environ.get("AARDIO_HOME")
    if home:
        path = home if home.lower().endswith(".exe") else os.path.join(home, "aardio.exe")
        if os.path.isfile(path):
            return path
        print("!! AARDIO_HOME 指向的位置没有 aardio.exe:", path)
    for pattern in DETECT_PATTERNS:
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[-1]
    return None


def project_names(aproj):
    """IDE 标题里可能出现的工程标识：.aproj 的 name 属性、文件名、所在目录名。

    实测标题形如 "main.aardio - DXGIScreenStream" —— 用的是 .aproj 里的 name，
    不是目录名，所以三个候选都要认，否则会一直等不到。
    """
    names = []
    try:
        with open(aproj, "rb") as fp:
            head = fp.read(4096).decode("utf-8", "ignore")
        m = re.search(r'<project[^>]*\bname="([^"]+)"', head)
        if m:
            names.append(m.group(1))
    except OSError:
        pass
    names.append(os.path.splitext(os.path.basename(aproj))[0])
    names.append(os.path.basename(os.path.dirname(aproj)))
    return [n for n in names if n]


def ensure_project(aproj, timeout=40):
    """确保有一个 IDE 窗口正在显示指定工程，返回 (frame, pid)。

    关键点：如果 IDE 已经开着**别的**工程，不能直接发 run —— 那会跑错工程。
    必须让 IDE 打开目标工程（新实例或原窗口切换），并等标题匹配上。
    """
    aproj = os.path.abspath(aproj).replace("\\", "/")
    wanted = project_names(aproj)

    def matches(hwnd):
        text = title_of(hwnd)
        if not text or "加载" in text:
            return False
        return any(n.lower() in text.lower() for n in wanted)

    frame = next((f for f in frames() if matches(f)), None)

    if frame is None:
        exe = ide_exe()
        if not exe:
            print("!! 找不到 aardio.exe，请设置环境变量 AARDIO_HOME")
            return None, None
        before = set(frames())
        print("打开工程:", aproj)
        subprocess.Popen(
            [exe, aproj],
            close_fds=True,
            creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        )
        # ① 期望出现一个新 IDE 窗口；② 单实例 IDE 会复用原窗口切换工程
        frame = wait_value(lambda: next((f for f in frames() if f not in before), None), 30, "工程窗口出现")
        if frame is None:
            frame = wait_value(lambda: next((f for f in frames() if matches(f)), None), timeout, "工程加载完成")
        if frame is None:
            return None, None

    wait_until(lambda: matches(frame), timeout, "工程加载完成")
    # 标题变成工程名 ≠ 工程就绪：IDE 还要一小会儿才把工程 lib/ 登记进库索引。
    # 抢在这之前运行脚本，会报 "未找到扩展库: xxx"（即使 lib/ 目录确实存在）。
    time.sleep(1.2)
    print("IDE:", hex(frame), "pid:", pid_of(frame), "title:", title_of(frame))
    return frame, pid_of(frame)


def open_document(frame, pid, script, timeout=15, retries=3):
    """切换 IDE 到指定脚本。新开的 IDE 有时停在"开始页"，需要重发一次。"""
    script = os.path.abspath(script).replace("\\", "/")
    if not os.path.isfile(script):
        print("!! 脚本不存在:", script)
        return False
    name = os.path.basename(script)
    for _ in range(retries):
        send_to_ide(pid, "dispatchIdeCommand", "openDocument", script)
        if wait_value(lambda: name in title_of(frame), timeout, quiet=True):
            print("打开:", name, "->", title_of(frame))
            return True
        time.sleep(1)
    print("!! 打开失败:", name, "当前标题:", title_of(frame))
    return False


def do_find(_args):
    found = frames()
    if not found:
        print("没有正在运行的 aardio IDE")
        return 1
    for frame in found:
        pid = pid_of(frame)
        print(hex(frame), "pid", pid, "title", repr(title_of(frame)),
              "cmdWindows", len(command_windows(pid)))
    return 0


def do_open(args):
    frame, pid = ensure_project(args.aproj)
    if not frame:
        return 1
    if args.script and not open_document(frame, pid, args.script):
        return 1
    return 0


def do_run(args):
    frame, pid = ensure_project(args.aproj)
    if not frame:
        return 1
    if args.script and not open_document(frame, pid, args.script):
        return 1
    time.sleep(0.4)
    n = send_to_ide(pid, "dispatchIdeCommand", "run")
    print("已发送 run ->", n, "个指令窗口")
    return 0 if n else 1


def do_cmd(args):
    frame, pid = ensure_project(args.aproj)
    if not frame:
        return 1
    n = send_to_ide(pid, "dispatchIdeCommand", args.command, *args.extra)
    print("已发送", args.command, "->", n, "个指令窗口")
    return 0 if n else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="驱动 aardio IDE（WM_COPYDATA）")
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("find", help="列出正在运行的 IDE")

    p_open = sub.add_parser("open", help="打开工程/脚本，不运行")
    p_open.add_argument("aproj")
    p_open.add_argument("script", nargs="?")

    p_run = sub.add_parser("run", help="打开并运行（等价 F5）")
    p_run.add_argument("aproj")
    p_run.add_argument("script", nargs="?")

    p_cmd = sub.add_parser("cmd", help="发送任意 IDE 指令")
    p_cmd.add_argument("aproj")
    p_cmd.add_argument("command")
    p_cmd.add_argument("extra", nargs="*")

    args = parser.parse_args(argv)
    handlers = {"find": do_find, "open": do_open, "run": do_run, "cmd": do_cmd}
    return handlers[args.action](args)


if __name__ == "__main__":
    sys.exit(main())
