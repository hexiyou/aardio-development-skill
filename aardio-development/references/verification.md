# 验证方法论

aardio 没有控制台、没有单测框架、IDE 里"没报错"也说明不了功能对。
下面三层验证是交付前的最低要求，全部是**机器可判断**的：脚本输出 `RESULT: OK` / 退出码。

---

## 第 1 层：无界面自检脚本

把「结构体尺寸、库能否 import、核心算法、抓 N 帧」写成独立脚本，结果**写文件**（IDE 运行没有 stdout）：

```aardio
//test/selftest_capture.aardio
var LOG = "C:/path/to/project/test/out/selftest.log";
var buf = {};
var log = function(s){
	..table.push(buf, tostring(s));
	..string.save(LOG, ..string.join(buf, '\n') ++ '\n');   //每行都落盘，崩溃也能看到进度
};

log("start");
try{
	import dxgi;
	log("[1] import ok, PROTO=" ++ dxgi.FS_PROTO_VERSION);

	var bad = dxgi.types.check();
	log("[2] 结构体不符项 = " ++ #bad);
	for(i=1;#bad;1) log("    " ++ bad[i]);

	var cap = dxgi.desktopDuplication(1, { jpegQuality = 75 });
	log("[3] 会话 OK  " ++ cap.width ++ "x" ++ cap.height);

	var frames = 0;
	for(i=1;30;1){
		var f = cap.grab(200);
		if(f){ frames = frames + 1; }
	}
	log("[4] 抓到帧数 = " ++ frames);
	cap.close();
	log("DONE");
}
catch(e){
	log("FAIL " ++ tostring(e));
}
```

要点：
- **边跑边写文件**，不要最后一次性写——崩溃时前面几行就是定位线索；
- 每步带 `[n]` 编号，shell 脚本可以 `grep "\[4\]"` 等它跑到位；
- 断言失败要**明确写出实际值与期望值**（`92 != 96`），不要只写 "check failed"。

## 第 2 层：接口级独立校验

不要用「自家网页能显示」证明协议对。用**另一种语言**重写一遍解析器：

```python
#test/probe_stream.py 要点
MAGIC_HELLO, MAGIC_FRAME = 0x31524844, 0x31525844

sock = socket.create_connection(("127.0.0.1", 8090), timeout=10)
sock.sendall(b"GET /stream HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")

#① 先剥 HTTP 响应头，直到 \r\n\r\n
#② 读 28 字节握手：magic、len、ver、w、h、rectHdr、frameHdr
#③ 循环读 40 字节帧头：magic、packetLen、seq、w、h、flags、cx、cy、cursorFlags、rectCount
#④ 再读 rectCount * 20 字节的矩形头（【集中在前】，不是与数据交错）
#⑤ 最后按顺序读各段 JPEG，逐段校验 FF D8 开头、FF D9 结尾
assert jpg[:2] == b"\xff\xd8" and jpg[-2:] == b"\xff\xd9"
```

这一步能抓出 90% 的线格式错误：字节序、头/体顺序、长度含不含头、对齐 padding。

## 第 3 层：真实渲染与真实点击

**网页渲染**：无头浏览器截图，人眼确认画出了东西（不是白屏、不是错位）：

```sh
"/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  --headless=new --disable-gpu --hide-scrollbars \
  --window-size=1440,900 --virtual-time-budget=9000 \
  --screenshot="C:/abs/path/out.png" \
  "http://127.0.0.1:8090/"
```

`--virtual-time-budget=9000` 给它 9 秒"虚拟时间"，足够建立 WebSocket/长连接并画几帧。
（如果页面依赖 WebGL/GPU，去掉 `--disable-gpu`，否则 canvas 可能全黑。）

**GUI 冒烟**：用 Win32 直接找窗口、`SendMessage(BM_CLICK)` 点按钮，再从外部验证效果：

```python
u32.FindWindowW(None, "窗口标题")          #按标题找主窗口
u32.EnumChildWindows(hwnd, cb, 0)          #枚举控件，按 text 找按钮
u32.SendMessageW(hwndBtn, 0x00F5, 0, 0)    #BM_CLICK 真实点击
#然后 urllib 请求 /api/stats 验证服务真的起来了，最后 SendMessage(WM_CLOSE) 收尾
```

比"人工点一下"可靠，也比模拟键盘鼠标简单（不依赖窗口是否在最前）。
**例外**：aardio 的 `plus` / `bkplus` 不是 native button，`BM_CLICK` 无效，要发
`PostMessage(WM_LBUTTONDOWN/UP)`（见下面陷阱 2）。

## GUI 点击/读字与自检脚本的十三个陷阱（BatchReplace / FileServer 实测）

**1）读别的进程的 Edit 只能用 `WM_GETTEXT`。** `GetWindowTextLengthW` / `GetWindowText` 对**跨进程的
Edit** 返回 0 / 空字符串（Static、Button 反而读得到，因为它们的文字就是窗口标题）。踩过一次：
表单明明填上了，测试却读到 `''`，白查一轮"为什么选中不填充"。

```python
n = u32.SendMessageW(h, 0x000E, 0, 0)          # WM_GETTEXTLENGTH
buf = ctypes.create_unicode_buffer(n + 1)
u32.SendMessageW(h, 0x000D, n + 1, buf)        # WM_GETTEXT
```

**2）点击方式要分控件类型：**

| 控件 | 有效做法 |
| --- | --- |
| aardio `plus` / `bkplus`（类名 `AAPicturePlus2`） | **`PostMessage(WM_LBUTTONDOWN 0x0201)` + `WM_LBUTTONUP 0x0202`**，lParam = `y*65536 + x`（相对该控件客户区，用 `GetWindowRect`+`ScreenToClient` 算中心）。鼠标可以停在别处。<br>**别用 `SendMessage`**：回调里打开模态对话框时实测两次都不触发；`BM_CLICK` 更是完全无效 |
| 原生 Button（含 MessageBox 的按钮） | `SendMessage(BM_CLICK 0x00F5)` |
| `#32770` 对话框（msgbox、文件对话框） | 改值用 `WM_SETTEXT` 写内部 Edit；关框用 `PostMessage(dlg, WM_COMMAND, 1, hBtn)`（IDOK）。**`BM_CLICK` 对 shell 文件对话框无效** |

`winform.msgbox` 就是标准 `#32770`，`EnumWindows` 按标题能找到，按钮文字是 `是(&Y)` / `否(&N)` / `取消`，
可以按前缀匹配后 `BM_CLICK`。

**3）shell 文件对话框会记住上次浏览的目录。** 你传 `initialDir` 只是"建议值"，用户/上次会话去过的
目录会覆盖它 —— 所以自动化测试里"文件应该出现在 CWD"的断言往往假失败。稳妥做法：不猜路径，
**从程序自己的日志/状态栏里把返回的路径读回来**（日志里让它打印 `已导出 …：<path>`）；
输入文件名用 `WM_SETTEXT` 写**绝对路径**，别只写 basename。

**4）listview 有两个真坑（会直接影响用户，不只是测试）：**

- `onSelChanged` 的类内条件是 `if( !!selected != !!(nm.uOldState & 3) )`，把 `LVIS_FOCUSED` 也算进去了。
  "点一行"是「先聚焦、后选中」两步，第二步 `new=SELECTED(2)` / `old=FOCUSED(1)` 两侧都为真 →
  **事件被吃掉，表单永远不填充**（键盘首次选中同样中招）。改用 `onItemChanged` 自己精确判断：

  ```aardio
  winform.lstRules.onItemChanged = function(item, subItem, nm){
      if(!nm || item === null || item < 1) return;
      if(!(nm.uChanged & 8/*_LVIF_STATE*/)) return;
      if(!(nm.uNewState & 2/*_LVIS_SELECTED*/)) return;
      if(nm.uOldState & 2/*_LVIS_SELECTED*/) return;
      loadFormFromRow(item);
  }
  ```
- `lv.items = rows` 里的 `rows.checked = {…}` **只是设状态图像**；没开样式时画不出勾选框，
  表现是"启用列一片空白"。必须显式 `lv.checkbox = true`（同时带上 `LVS_EX_FULLROWSELECT`，
  点行任意位置都能选中）。

**5）无边框窗口的最大化：** `PostMessage(WM_SYSCOMMAND, SC_MAXIMIZE)` 对 `border="none"` 的窗口
可能完全无效，测布局要**真点标题栏按钮**。按钮位置由 `simpleWindow` 的 `marginRight` 推出：
`close`（right=0）、`max`（right=width）、`min`（right=2×width），另一个 `titlebarTopmost` 默认
`visible=false` 但**仍会被 `EnumChildWindows` 枚举到**（容易误判成"多了一个空按钮"）。

**6）模态对话框必须由脚本自己收，不然两边一起卡死。** 点"导出日志"这类按钮会弹
`fsys.dlg.saveOp` 的另存为框，它是**模态**的：aardio 侧的回调一直不返回（界面停在那一步），
脚本侧如果只是"点完就等文件出现"，就会永远等下去 —— 现场表现就是"一弹窗，进度就卡住，必须人工点"。
固定套路（缺一步就会卡）：

```python
os.makedirs(SAVE_DIR, exist_ok=True)          # ① 目标目录必须先存在，否则系统弹"文件名无效"
# ② 按【我们传入的对话框标题】找 #32770 —— Win11 的 Common Item Dialog 宿主不一定是被测进程，
#    按 PID 找会找不到；标题就是 fsys.dlg.saveOp 的第 2 个参数
dlg = wait_window(cls="#32770", title="导出运行日志", timeout=5)
edit = first_child(dlg, "Edit")
set_text(edit, os.path.join(SAVE_DIR, "out.txt"))   # ③ 填【绝对路径】，回读校验
click_button(dlg, "保存")
# ④ 期间单独处理 owned 的子提示框：owner == 我们对话框 的才认，别误抓机器上别人的 Error 框
# ⑤ 超时无路可走时一定要 PostMessage(dlg, WM_CLOSE) 收尾，绝不留在模态循环里
```

**子提示框按 owner 认，不要按文本扫全屏**：`GetWindow(h, GW_OWNER) == 我们的对话框` 才算数。
踩过——按文本扫的时候把机器上另一个程序的 Python `SyntaxError` 窗口当成了"文件名无效"，
白查一轮。

**7）按窗口标题找主窗口，会随一次"文案微调"集体失效。** 本项目 commit `5f1fec1` 只是把标题从
`静态文件浏览器` 改成 `HTTP静态文件服务器`，所有 `find_window("静态文件浏览器")` 的回归脚本当场
找不到窗口（更糟的是：如果脚本写成"找不到就跳过"，会变成静默假通过）。改用
**PID + 窗口类名**定位，类名是稳定的：

```python
def main_hwnd(pid):
    # aardio 的窗口类形如 AARDIO_FORM[TID:107820]，用 startswith 匹配
    ...  # EnumWindows + GetClassNameW(h).startswith("AARDIO_FORM") and pid 匹配
```

**只按类名匹配会撞车**：本机同时跑着另一个 aardio 程序，`AARDIO_FORM` 类名同样命中——
实测 `find_window()` 一次返回了两个窗口（我们的 + 别人家的「命令执行服务端」）。
所以类名只能当"粗筛"，必须再叠一层 **PID** 或**进程映像名**收窄：

```python
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
def image_name(pid):
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    size = wintypes.DWORD(1024); buf = ctypes.create_unicode_buffer(1024)
    ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
    kernel32.CloseHandle(h)
    return os.path.basename(buf.value) if ok else ""
```

判据组合建议：`类名.startswith("AARDIO_FORM")` **且**（`pid == 被测 pid` 或
`image_name(pid) in {"FileServerGUI.exe", "aardio.exe"}`）。IDE 版与发布版的映像名可能
不同（IDE 打开工程后进程名会变成工程名），两个名字都放行。

顺带一条：**同一份脚本对 IDE 版和发布版都要跑**，两者的标题/图标/工作目录都可能不同。

**8）托盘菜单：`GetMenuItemRect` 拿不到，改读 `MN_GETHMENU` 并按项高算坐标。**
托盘程序（`win.util.tray`）的图标消息是固定的：`uCallbackMessage = 0xACCF`、`uID = 0`，
所以 `PostMessage(hwnd, 0xACCF, 0, 0x205)` 等价于右键托盘图标（`0x202` = 左键抬起），
比真点屏幕角落稳得多。菜单弹出后是 `#32768`，但：

- `GetMenuItemRect(menu, hmenu, idx, &rc)` 对托盘菜单返回 **FALSE**——别指望它给坐标；
- 用 `SendMessage(menu, 0x01E1/*MN_GETHMENU*/, 0, 0)` 取 `HMENU`，再 `GetMenuItemCount` +
  `GetMenuItemInfoW` 读每一项文本（含 `----` 分隔线）；
- 点击坐标：`x = 菜单 rect 水平中点`，`y = rect.bottom − SM_CYMENU*(n−idx−0.5)` 逐项上推；
- `Shell_NotifyIconGetRect` 对 Win11「隐藏的图标」区里的图标会失败，**不能**当"图标存在"的判据。

**9）无头探测脚本必须泵消息，`thread.delay` 不泵。**
`..thread.delay(ms)` 只是 `sleep`，界面线程的消息队列不动，RichEdit 的布局/滚动状态就是**陈旧的**
（实测：`appendText` 灌了 60 行，`EM_GETFIRSTVISIBLELINE` 恒 0、`GetScrollInfo` 的 `nPos` 恒 0、
`EM_LINESCROLL` 看着"没反应"）。用 `..win.delay(ms)`（内部 `peekMessage` + `dispatch`）：
换成它之后同一段代码立刻量到 `nMax=1525 nPage=287 nPos=1239`。**这类"功能没反应"先怀疑没泵消息。**

**10）IDE 里跑的脚本一旦有未捕获异常，弹的是模态框，整个流程就卡在那儿。**
现象很像"程序死了/命令超时"：结果文件只写了一半，后面的断言一条都没跑。
测试脚本必须自带兜底，并保证汇总行一定落盘：

```aardio
var runAll = function(){ ...所有断言... };
var fatal = null;
try{ runAll(); } catch(e){ fatal = tostring(e); }
if(fatal) note("[FAIL] 未捕获异常（已兜底，避免 IDE 弹模态框）：" ++ fatal);
note("==== 结果：PASS " ++ pass ++ " / FAIL " ++ fail ++ " ====");   //← 永远执行
```

**11）结果检查器必须校验"汇总行"，否则半截文件也是全绿。**
本项目真实事故：脚本在第 294 行抛异常（`inet.http` 的 `readHeader` 在 `get` 之后调用会抛
"无效调用"），结果文件停在 110 条 PASS，而检查器只统计 `[FAIL]` 行 → 报 "PASS 110 / FAIL 0"，
后面 40 多条断言几个月没执行过。检查器至少要：① 存在 `结果：PASS x / FAIL y` 行；
② x/y 与 `[PASS]/[FAIL]` 行数一致；③ 总数不低于下限。`inet.http` 的两个额外坑：
响应头必须在 `afterSend` 里用**无参** `readHeader()` 抓（请求结束就失效）；
`stop()` 之后**不能**用 `inet.http` 断言"请求失败"——WinHTTP 会复用连接/缓存响应继续返回 200，
要用外部裸 TCP 连接（ConnectionRefused）或"同端口重新 bind 成功"来证明监听已释放。

**12）Win11 的任务栏按钮没有窗口句柄，只能"像素法 + 前台上限"间接验。**
任务栏是 XAML，`EnumWindows` / `FindWindow("Shell_TrayWnd")` 的子窗口里都找不到按钮，
UIA 也要引 COM（`UIAutomationClient`），在纯 Python + ctypes 环境里不划算。可复现的做法：

1. 先 `taskkill` 掉所有目标进程、等 1 秒，抓一张任务栏基线（`ImageGrab` + 裁底部 80px）；
2. 启动被测 exe，等到窗口可见，再抓一张；
3. 只比"按钮区"（宽度取 0..72%，避开托盘/时钟——那里分钟数会变），
   逐列求 RGB 差，> 40 视为变化；**最宽连续变化段 ≥ 18px** 才判定"多了一个按钮"。

这条能真的变红：把 `win.setForeground` 那行注释掉重新发布，同一脚本报 `0 列有变化`，
即"任务栏里根本没有这个按钮"，与用户肉眼看到的一致。反过来，只看"前台是不是自己"
不够——有些窗口（有 caption 的）不激活也照样出现在任务栏，所以两组断言都要写。

**13）"启动后找不到窗口"先分清三种：没显示 / 显示了没激活 / 激活了没登记。**
按这个顺序各取一个可观测值：`IsWindowVisible(hwnd)`、`GetForegroundWindow()==hwnd`、
任务栏像素差（陷阱 12）。本项目就是第三种：窗口 visible=True、从未成为前台、任务栏 0 变化。
另外注意 `SW_SHOW` 不等于"激活"，`SW_SHOWNOACTIVATE` 更不等于"不登记"——
差异来自窗口有没有 `WS_CAPTION`，别拿有标题栏的窗口去套无边框窗体的结论。

**布局体检优于肉眼看图。** 逐控件 `GetWindowRect`（转成父客户区坐标）后：① 越界（`x+w > clientW`）；② 文字被裁 —— 用控件自己的字体 `DrawText(DT_CALCRECT|DT_WORDBREAK)`
量出所需高度，比控件高度大 3px 就报警；③ 交互控件两两重叠。这套检查在 BatchReplace 上抓到
"标签只差 2px 就断行"和"底部按钮只剩 6px 边距"，都是截图上看不出来的。

## 组合脚本：一次调用跑完

服务进程是脚本起的子进程，**shell 一结束就被回收**，所以「起服务」和「跑检查」
必须在同一次命令里完成：

```sh
#!/bin/sh
set -u
cd "$(dirname "$0")/.."
LOG=test/out/streamtest.log
rm -f "$LOG"

python tools/aardio_ide.py run default.aproj test/streamtest.aardio   #IDE 起服务
i=0; while [ $i -lt 15 ]; do
  [ -f "$LOG" ] && grep -q "\[2\]" "$LOG" && break      #等到服务就绪标记
  sleep 1; i=$((i+1))
done
cat "$LOG"

curl -s -m 5 -o /dev/null -w "首页 HTTP %{http_code} %{size_download}B\n" http://127.0.0.1:8090/
curl -s -m 5 http://127.0.0.1:8090/api/stats; echo
curl -s -m 10 -o test/out/shot.jpg -w "截图 HTTP %{http_code} %{size_download}B\n" http://127.0.0.1:8090/snapshot.jpg
python test/probe_stream.py
```

要点：
- 用 `curl -w` 打状态码/字节数，**别只看退出码**（404 也是 0）；
- 截图文件检查大小（>10KB 才可能是有内容的 JPEG）；
- 收尾靠窗口 `WM_CLOSE` 或 `curl` 一个 `/__quit` 路由，别用 `kill`（会留下占着端口的僵尸）。

## 发布后验证（要出 exe 的项目必做）

IDE 里跑通只证明源码对；**"本地能跑、exe 不行"几乎都出在资源路径上**（见 `gui-and-project.md` §5.1）。

步骤：

1. 发布：IDE 右键工程 → 发布，或 `python scripts/aardio_ide.py cmd <aproj> publish`；
2. 把 `dist/*.exe` **单独**复制到一个空目录（`cwd` 设成该目录，避免误用工程里的资源）；
3. 启动、点按钮、走一遍主功能；
4. 最硬的一条断言：把返回的网页与源码文件做**逐字节比较**。

```python
tmp = os.path.join(os.environ["TEMP"], "exe-probe")
shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
shutil.copy(exe, tmp); subprocess.Popen([dst], cwd=tmp)
...
body = urllib.request.urlopen("http://127.0.0.1:8090/").read()
print("与源码一致:", body == open("web/index.html", "rb").read())
```

比对通过 = 网页确实是编译期嵌进去的那一份，而不是"碰巧读到了旁边的文件"。

## 常见误判

| 你以为的"通过" | 实际可能 |
| --- | --- |
| IDE 里 F5 没报错 | 只说明语法对，功能可能立刻异常被 catch 吞掉 |
| 浏览器里能看到画面 | 可能是上一帧残留 / 静态图，没验证增量与重连 |
| `/api/stats` 返回 200 | 可能 `running:false`，字段要逐个断言 |
| 截图非空 | 可能是全黑 PNG，看文件大小 + 人眼看图 |
| 按钮点了没崩 | 没验证端口真的监听（`netstat -ano | findstr 8090`） |

### 一个会浪费半小时的假故障：Git Bash 改了你的参数

在 Git Bash 里执行下面这行，探针会稳定报 404，而服务端日志里的 `request.path` 会变成
`/C:/Programs/.../PortableGit/screen/stream` 这种鬼东西：

```sh
python test/probe_stream.py 8091 /screen/stream      # ← /screen/stream 被 MSYS 转成 Windows 路径
```

MSYS 会把**以 `/` 开头、看起来像路径**的命令行参数自动转换成 `C:/...`。这不是服务端的 bug，
但你很容易误判成"路由有问题"。三种解法任选：

```sh
MSYS_NO_PATHCONV=1 python test/probe_stream.py 8091 /screen/stream   # 最省事
python test/probe_stream.py 8091 screen/stream                        # 让脚本自己补前导斜杠
```

（同理会咬 `curl -w "$p"` 这类把 `/xxx` 拼进参数的写法。）

## 交付前的检查单

- [ ] `types.check()` 返回空表
- [ ] 无界面自检日志出现 `DONE`
- [ ] `/`、主功能路由、`/api/stats` 全部 200
- [ ] 与宿主既有业务路由**并存**（各打一次，别只看新路由）
- [ ] 换成前缀路径（如 `/screen/stream`）后仍然正常
- [ ] 独立探针输出 `RESULT: OK`
- [ ] 无头截图里能看到预期画面
- [ ] GUI 按钮真实点击后状态栏/统计有变化，再点一次能停
- [ ] 列表/表格类控件：点一行能选中，并把内容填进下面的表单（`onSelChanged` 不可靠，见陷阱 4）
- [ ] 勾选框列真的画得出来（`lv.checkbox = true`），勾选后设置真的落盘
- [ ] 最大化 / 还原各一次，无控件越界、无重影（`DT_CALCRECT` 体检 ALL OK）
- [ ] 关闭窗口后进程消失、端口释放
- [ ] 发布后的 exe 在**空目录**里功能正常（资源已内嵌）
