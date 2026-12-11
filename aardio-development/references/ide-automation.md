# 用 WM_COPYDATA 驱动 aardio IDE

aardio **不能**用命令行运行或编译脚本：`aardio.exe xxx.aardio` 只是让 IDE 打开文件，
没有任何 `/run` `/build` 参数。官方提供的通道是 **IDE 内置的进程命令**
（`H:\Extra\aardio-202612\lib\ide\command.aardio`）——底层就是往 IDE 的一个
message-only 窗口发 `WM_COPYDATA`。

自动化脚本：`scripts/aardio_ide.py`（Python，零依赖）。

---

## 1. 机制

- IDE 启动时创建一个 **message-only 窗口**（`HWND_MESSAGE = -3` 的子窗口），类名以 `AARDIO_FORM` 开头；
- 发给它的 `WM_COPYDATA`（`0x4A`）里，`dwData = 0xFFFFFFFF`，`lpData` 是一段 **aardio 表字面量**：

```aardio
{"dispatchIdeCommand";"run"}
{"dispatchIdeCommand";"openDocument";"C:/proj/main.aardio"}
```

即「命令名 + 参数」的表，`args[1]` 是命令函数名（`dispatchIdeCommand`），其后是参数。
IDE 解析后等价于执行 `dispatchIdeCommand("run")`。

## 2. 定位窗口（三步）

```python
#① 主框架：类名以 "Afx:" 开头，且带 MDIClient 子窗口
for h in EnumWindows():
    if GetClassName(h).startswith("Afx:") and FindWindowEx(h, 0, "MDIClient", None):
        frame = h

#② 进程 ID
pid = GetWindowThreadProcessId(frame)

#③ message-only 子窗口：从 HWND_MESSAGE 起枚举 FindWindowEx 链
child = 0
while True:
    child = FindWindowExW(HWND_MESSAGE, child, None, None)
    if not child: break
    if GetWindowThreadProcessId(child) == pid and GetClassName(child).startswith("AARDIO_FORM"):
        targets.append(child)
```

`AARDIO_FORM` 窗口可能有多个（IDE 每个文档/面板一个），**全部发一遍**最省事。

## 3. 发送

```python
class COPYDATASTRUCT(ctypes.Structure):
    _fields_ = [("dwData", ctypes.c_size_t), ("cbData", wintypes.DWORD), ("lpData", ctypes.c_void_p)]

payload = '{"dispatchIdeCommand";"run"}'.encode()
buf = ctypes.create_string_buffer(payload, len(payload))
cds = COPYDATASTRUCT(0xFFFFFFFF, len(payload), ctypes.cast(buf, ctypes.c_void_p))
SendMessageTimeoutW(hwnd, 0x4A, 0, ctypes.byref(cds), 0x0002 /*SMTO_ABORTIFHUNG*/, 15000, byref(result))
```

- 用 `SendMessageTimeoutW` 而不是 `SendMessageW`：IDE 忙时不会把脚本一起挂死；
- 路径统一用**正斜杠**，中文路径直接传（aardio 侧按 UTF-8 解析表字面量）；
- 字符串里不要手动转义反斜杠——直接 `path.replace("\\", "/")`。

## 4. 运行一个脚本的完整流程

```python
frame = find_frame() or launch_ide(aproj)        #没开就 Popen 起来
wait_title_loaded(frame)                          #标题里出现工程名、不含"加载"
send_all(pid, "dispatchIdeCommand", "openDocument", script_abs)
wait_title_contains(frame, basename(script))      #等文档切换过去
send_all(pid, "dispatchIdeCommand", "run")        #F5
```

三条必须等待的时机，**少一个就会偶发失败**：

1. IDE 启动到窗口出现（~10s）；
2. 工程加载完成（标题从"加载中…"变成工程名，~5s，大工程更久）；
3. `openDocument` 后标题变成目标文件名——否则 `run` 跑的还是上一次的脚本。

**额外要等的一小会儿（最容易忽略）**：标题变成工程名 ≠ 工程可用。
IDE 还要再花约 1 秒把工程 `lib/` 登记进库索引，抢跑会得到

```
导入库失败,未找到扩展库: demo！
```

即使 `lib/demo/_.aardio` 明明存在。这个报错极具误导性，会让人以为是库写法错了。
对策：`ensure_project()` 返回前 `sleep(1.2)`，并且 `openDocument` 成功后再 `run`。

## 4.0 头号坑：F5 编译的是**编辑器缓冲**，不是磁盘

`run` 等价于按 F5，而 F5 编译的是 IDE 编辑器里**当前显示的那份文本**。
如果文件是在 IDE 打开状态下被外部工具（脚本、别的编辑器、AI）改的，
**IDE 不知道磁盘变了**，`run` 跑的还是旧内容。

症状极像"代码没生效"：新加的一行日志**一个字都不出现**、新功能毫无反应、
也没有任何报错。典型误判是去查"功能逻辑为什么不生效"，其实跑的是上一版。

判据（按可信度排序）：

1. 新加的**启动日志/自检输出**完全缺失 → 十有八九是旧缓冲，不是逻辑问题；
2. 对比磁盘 mtime 与 IDE 里看到的内容（`git diff` 是最快的：磁盘上是新代码，运行行为是旧的）；
3. 在脚本里往固定文件写一行 `#build=<某个只在新代码里存在的标记>`，跑完看文件。

解法：**把 IDE 进程杀掉重开**，让它从磁盘重新加载：

```sh
taskkill //F //IM aardio.exe        #Git Bash 里双斜杠
python scripts/aardio_ide.py run default.aproj main.aardio
```

（`openDocument` 只是切文档，不会重新读盘；没有"reload from disk"的命令。）

## 4.0.1 从 Bash 起的 IDE 会在**命令结束时被回收**

自动化命令里 `python aardio_ide.py run ...` 起的 IDE 是这条命令的子进程，
命令一结束整个进程树就没了 —— 表现是"上一条命令里跑得好好的窗口，下一条命令里消失了"。
所以「启动程序 → 鼠标操作 → 截图/读日志」**必须写在同一条 bash 命令里**：

```sh
python scripts/aardio_ide.py run default.aproj main.aardio && sleep 8 \
  && python test/probe.py && sleep 1
```

同一条命令里也要注意顺序：等窗口真的出现再操作（`sleep` 或轮询窗口），
别用固定 2 秒去赌。

## 4.1 偶发问题与对策

| 现象 | 原因 | 对策 |
| --- | --- | --- |
| `run` 之后**新加的日志一行都不出现**，功能像没生效，也没报错 | F5 编译的是编辑器缓冲，外部改的磁盘文件 IDE 不知道 | `taskkill //F //IM aardio.exe` 后重开，见 §4.0 |
| 上一条命令里正常运行的窗口，下一条命令里消失 | 从 Bash 起的 IDE 随命令结束被回收 | 启动+操作+截图写进同一条命令，见 §4.0.1 |
| 标题停在"开始页...." | 新实例的 openDocument 被忽略 | 重发 2~3 次，每次等 15s |
| `run` 之后什么都没发生 | 文档没切换成功，跑的是旧文档 | `run` 前断言标题含目标文件名，否则不发送 |
| 上次能跑、这次报"未找到扩展库" | 抢在库索引建立前运行 | 见上，`sleep(1.2)` |
| 多次调用后 IDE 实例越来越多 | 目标工程与已开工程不同，走了"新开实例"分支 | 每次都用同一个工程路径；或先关掉旧窗口 |

## 5. 可用的指令名

| 指令 | 实测 | 说明 |
| --- | --- | --- |
| `openDocument` | ✅ | 参数：脚本绝对路径（正斜杠），会切换编辑器和标题 |
| `run` | ✅ | 等价 F5，运行**当前活动文档** |
| `publish` | ✅ | 等价「发布」，重新生成 exe 到 `.aproj` 的 `publishDir`（默认 `/dist/`），**不弹对话框** |
| `importFile` | 官方库在用 | 参数：库名、URL，用于装库 |
| `compile` | 未验证 | 用 `publish` 即可，不必试 |

`publish` 是"改完代码 → 出 exe"的自动化通道，实测在 IDE 已打开工程时直接生效：
发送后约 10 秒，`dist/*.exe` 的修改时间与体积都会更新（内嵌资源变多时体积随之变大）。

验证发布结果**看文件，不要看有没有弹窗**：

```sh
ls -la --time-style=+%H:%M:%S dist/*.exe     #对比发送指令前后的 mtime
```

发布完成后建议再做一次「脱离源目录」验证：把 exe 单独复制到空目录运行，
功能正常才说明资源真的嵌进去了（见 `gui-and-project.md` §5.1）。

## 6. 从 aardio 程序内部驱动 IDE

如果驱动方本身也是 aardio 程序，用官方库，比手写 COPYDATA 稳：

```aardio
import ide.command;
ide.command.join();                                     //加入 IDE 的命令群组
ide.command.invoke("dispatchIdeCommand", "run");         //同步，等 IDE 处理完
```

（`lib/ide/command.aardio` 里 `send / post / invoke` 的区别：`send` 需要窗口句柄，
`post` 异步无线程返回，`invoke` 异步但有返回值。）

## 7. 常见失败

| 现象 | 原因 |
| --- | --- |
| 发了没反应 | 发给了普通窗口而不是 `AARDIO_FORM` message-only 窗口；或 IDE 版本不匹配类名前缀 |
| 第一次成功、第二次跑的是旧脚本 | 没等标题切换就 `run` |
| 中文路径乱码 | payload 没用 UTF-8 编码，或路径里混了反斜杠 |
| 脚本一跑就退出 | 脚本末尾没有 `win.loopMessage()`（GUI）或本身就是一次性脚本——这不算失败 |
| 拿不到运行结果 | IDE 运行没有 stdout，结果必须由脚本自己写日志文件，外部再读 |

## 8. 脚本用法

```sh
python scripts/aardio_ide.py find
python scripts/aardio_ide.py open default.aproj test/selftest.aardio
python scripts/aardio_ide.py run  default.aproj test/selftest.aardio   #open + run
python scripts/aardio_ide.py cmd  default.aproj publish
```

IDE 路径优先取环境变量 `AARDIO_HOME`，否则自动探测
`H:/Extra/aardio-*/aardio.exe`、`C:/Program Files/aardio/aardio.exe` 等常见位置。
