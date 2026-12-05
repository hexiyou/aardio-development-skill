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

## GUI 点击/读字的五个陷阱（aardio-BatchReplace 实测）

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
| aardio `plus` / `bkplus`（类名 `AAPicturePlus2`） | `PostMessage(WM_LBUTTONDOWN 0x0201)` + `WM_LBUTTONUP 0x0202`，lParam = `(y<<16)|x`（相对该控件客户区） |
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

**布局体检优于肉眼看图。** 逐控件 `GetWindowRect`（转成父客户区坐标）后：
① 越界（`x+w > clientW`）；② 文字被裁 —— 用控件自己的字体 `DrawText(DT_CALCRECT|DT_WORDBREAK)`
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
