---
name: aardio-development
description: aardio 桌面程序开发与排错手册。当任务涉及编写、修改、调试 aardio 代码（.aardio / .aproj），或需要：调用 Win32 raw API / COM 接口 / 声明结构体与 vtable、用 win.form 做 Windows 图形界面、**给已有的命令行工具（CLI）套一个批量/带实时日志的 GUI 外壳**（32 位宿主驱动 64 位子进程、process.popen 管道读写、工作线程攒批回传、选项持久化、停止中断、绿色便携打包）、**美化窗口界面**（无边框自绘标题栏、窗口阴影、白色圆角卡片、plus 皮肤/hover/选中态、FontAwesome 字体图标、统一字体）、**只美化控件内部而不换窗口壳体**（保留系统标题栏与原生 `Button`/`Edit` 类，用 `BS_OWNERDRAW` 自绘按钮/复选框、圆角输入框、程序图标 `.ico`）、**排版与自适应布局**（文字发虚、控件重影/残影、最大化后控件散架、成组按钮被拉开、**缩放/最大化卡顿半秒到一秒**、**程序启动后系统里其他程序的窗口被挤回屏幕内**）、用 wsock.tcp.simpleHttpServer 起 HTTP 服务或流式推送、在 simpleHttpServer 上给某个子路由做反向代理（转发到另一个后端服务）、开线程与 thread.table 跨线程通信、把功能封装进 lib 用户库以便迁移、做 DXGI 屏幕采集与推流、设计与浏览器/其它语言逐字节对齐的二进制线格式（字节序、结构体对齐、kind/flags、自检断言）、通过 WM_COPYDATA 驱动 aardio IDE 运行调试打包、**改了代码一点效果都没有（F5 跑的是编辑器缓冲，不是磁盘）**、**一排按钮的悬浮提示不弹 / 想改提示框配色没反应**、**列表单元格原地编辑（单击进编辑、编辑框字体、列宽不跟窗口变）**、**多行多列列表当表格用（勾选列 `onCheckedChanged`、列宽自己算、稳定排序、多选与右键菜单、跨进程读列表把目标进程搞崩）**、**CSV 导入导出（RFC4180 引号/跨行字段、UTF-8 BOM 乱码、表头契约与错误分层、导出导入一圈虚报"将改时间"）**、**文件/文件夹对话框还是小方块、不能输入路径（要换 Vista+ 的 IFileDialog）**、**枚举目录时属性字段全 null（`fsys.enum` 里嵌了 `findData`）**、**文件时间差 8 小时（FILETIME 是 UTC）**、或排查 namespace not found!、Can't modify the constant、Attempt to call: table、Expected:pointer Got:number、tostring Bad argument、结构体尺寸错位、**窗口最大化/拖动缩放后控件错位散架（anchors 布局）**、未找到扩展库、工作线程读不到文件、工作线程跑完不回调导致按钮卡死、**停止后按钮仍灰/进度条不回零**、日志框越跑越卡、**日志框右键菜单不弹（onContextMenu 无效）**、**保存对话框报 perform arithmetic on 'flag'**、**第一次点报错再点就静默**、**点标题栏最小化毫无反应**、**日志不自动滚屏**、**启动后任务栏/Alt+Tab 找不到窗口**、**自检半截文件也报全绿**、**自绘复选框的 BM_GETCHECK / ctrl.checked 恒为 0**、**自绘按钮点一次执行两遍**、**脚本一行日志都没写、也不弹框（语法错误只在 IDE 状态栏）**、**任务栏/标题栏还是默认图标**、打包后嵌入资源失效、三元被 0 吃掉、string.byte 栈溢出、双引号里 \r\n 不生效、try 里的 return 不返回外层函数 等问题时，使用本技能。
agent_created: true
---

# aardio 开发手册

aardio 是一门「小语法 + 直连 Win32」的桌面脚本语言：语法接近 JS/Lua 混合体，
标准库用原生 Win32 实现，进程是 **32 位**，代码在 IDE 里按 F5 由宿主解释执行。
它的坑几乎全部集中在 **import/namespace 的登记时序**、**类成员与 ctor 的可见性**、
**同名成员的覆盖**、**raw 结构体的字节布局**、**线程函数的闭包隔离** 这几件事上。

## 何时使用

- 写新的 aardio 程序 / 给现有工程加功能；
- **给一个已有的命令行工具做图形界面**（批量跑、选项持久化、实时日志、打包成单个 exe）——
  这是 aardio 最高频的用法，见 `references/cli-wrapper-gui.md`；
- **把界面做好看 / 做整齐**（无边框标题栏、卡片、圆角按钮、字体图标；以及"文字发虚""控件重影"
  "最大化后散架"这类排版问题），见 `references/gui-styling.md`；
- **把 listview 当表格用**（多列多行、勾选列、点列头排序、Ctrl/Shift 多选、右键菜单、
  列宽跟随窗口），或**做 CSV 导入导出**（Excel 打开不乱码、引号与跨行字段、
  表头校验、单行错误跳过 vs 整包拒绝），见 `references/list-csv.md`；
- 调用 Win32 API、COM 接口、要自己声明 struct 或 vtable；
- 用 `wsock.tcp.simpleHttpServer` 做 HTTP 接口或推流；
- 多线程、跨线程共享数据、线程里读文件；
- 拆分 lib 用户库、要保证可迁移；
- 做屏幕采集（DXGI Desktop Duplication）与增量帧编码；
- 做**跨语言二进制协议**（字节流要喂给浏览器/别的语言写的接收端，或反过来）；
- IDE 无法从命令行启动脚本，需要自动化运行 / 编译；
- 出现本手册「错误速查」里的报错。

## 第 0 步：动手前先确认三件事

1. **安装目录**：本机为 `H:\Extra\aardio-202612`，IDE 是 `aardio.exe`，标准库在 `lib\`。
   凡是「aardio 到底怎么行为」的问题，**先 grep 官方库源码**，不要用 JS/Lua/Python 的经验推断：
   `grep -rn "关键字" H:/Extra/aardio-202612/lib/`。这是唯一可信的证据源。
2. **宿主是 32 位**：`ptr` / `pointer` / `ADDR` 全是 4 字节，所有 Windows 结构体按 x86 算尺寸。
3. **aardio 不能从命令行跑脚本**：`aardio.exe xxx.aardio` 只会打开 IDE。运行/调试/打包必须走
   WM_COPYDATA（见 `references/ide-automation.md`，脚本 `scripts/aardio_ide.py`）。

## 第 1 步：先定工程结构，再写代码

需求只要不是「一次性脚本」，就按下面的结构落盘——这是硬约束，不是风格建议：

```
main.aardio              只放：界面搭建 + 事件绑定 + 调用 lib（不写业务实现）
lib/<name>/_.aardio      库索引：import 各子模块 + namespace <name>;
lib/<name>/<module>.aardio   每个文件一个独立能力，含与文件名同名的 class
lib/<name>/web/          库自带的资源（页面等），用 $"~/lib/<name>/web/x.html" 内嵌
test/  tools/            无界面自检脚本 / 自动化脚本
default.aproj            工程文件（决定哪些目录嵌入 exe）
```

一条能力一个文件，**业务代码零界面依赖**，这样 `lib/<name>/` 整个目录能直接拷到别的工程。
`assets/project-skeleton/` 是可用的空骨架，复制后改名字即可。

**入库（git init 后第一件事）**：本机是 `core.autocrlf=true`，而 aardio 工程里通常同时存在
LF 的 `.aardio` 和 IDE 写成 CRLF 的 `.aproj` / 测试用 txt，硬转换会制造整文件 diff。固定三件套：

```sh
git config core.filemode false
printf '* -text\n' > .gitattributes      #存什么字节就是什么字节，谁也别替谁改行尾
# .gitignore：/dist/ /.build/ /test/_out/ *.ex~ *.exe /*.log /test/*.log
```

（`dist/` 是 IDE 发布产物、`test/_out/` 是截图与日志、`.build/` 是编译中间件，都不入库。
推送一律交给用户自己执行，AI 只做本地 commit。）

**边界比分层更重要**：库**不要**替宿主持有 HTTP 服务端/路由表/窗口。宿主（主程序）
本来就有 `simpleHttpServer` 和多条业务路由时，正确的形态是：

- 库只暴露「数据」和「写进一个 response 对象」的函数，**不 import 任何 HTTP 库**；
- 路由映射全部留在主程序，接入时只加一行 `if(path == "/xxx"){ ..lib.serveStream(response); return; }`；
- 实在想要「开箱即用」的封装，另写一个 `*Server.aardio` 当**可选范例**，
  且**不要**把它列进 `_.aardio` 的 import 链（否则 `import 库` 会连带拉进 HTTP 依赖）。

## 第 2 步：遵守 21 条硬规则

完整解释与反例见 `references/language-pitfalls.md`，这里只列会直接导致失败的：

| # | 规则 | 违反后的现象 |
| --- | --- | --- |
| 1 | `import a.b` 要求 `b.aardio` 里有 **`namespace` 声明**，且它的值 + class 名正好等于 `a.b`：平铺函数写 `namespace a.b;`，有 class 时写 `namespace a;` + `class b` | `namespace not found!` / `Attempt to call: table` |
| 2 | 库文件用平铺 `namespace dxgi;`，**不要** `namespace dxgi{ ... }` | 常量静默丢失 / namespace not found |
| 3 | `ctor` 必须是类里**第一个**成员，且**不能**调 `this.方法()` | ctor 里拿到 null，报调用失败 |
| 4 | ctor 要走的逻辑写成文件级 `var _fn = function(me,...)`，类方法只做一行转发 | 同 3 |
| 5 | 文件级 `var` 是**编译期**作用域，互相调用要先前置声明 | 前面写的函数看不到后面的 var |
| 6 | `_` 开头的实例字段在 ctor 外**只读**；内部可变状态用 `$` 前缀 | 赋值静默失败，状态不更新 |
| 7 | 类方法里访问全局/命名空间要加 `..`：`..raw.sizeof(...)`、`..dxgi.xxx` | 去 self 上找，得到 null |
| 8 | 传进 `thread(...)` 的函数按源码重编译，**不能引用外层局部变量** | 线程里全是 null 或直接报错 |
| 9 | 结构体字段用 `INT`（4 字节）表示 BOOL/BOOLEAN，嵌套结构体写内联匿名 `struct X = { ... }` | 结构体短一截，所有 API 读写错位 |
| 10 | 没有 `finally`；`continue`/`break` 不能出现在 `catch` 块里 | 语法错误 |
| 11 | 类必须先声明，再写 `类名.静态成员 = function`；且**实例方法不能与静态成员同名** | 报 `Attempt to _set table` / 静态版覆盖实例方法，方法自我递归 → 爆栈，**进程直接消失** |
| 12 | 界面线程里等待/轮询要用 `..thread.delay(ms)`（界面线程自动变 `win.delay`），**不要用 `sleep`** | `sleep` 不处理窗口消息，界面卡死；异步 HTTP 服务端下等于把整个服务循环停掉 |
| 13 | `a ? b : c` 的**真分支禁止放 `0` / `false`**；`x : 默认值` 会吃掉显式传入的 `0` / `false` | 值被静默换成假分支/默认值（`true ? 0 : 1` == `1`），日志全对但数据错 |
| 14 | 取单个字节必须 `string.byte(string.sub(s,i,i),1)`，不要 `string.byte(s,i)` | 大字符串 `stack overflow (string slice too long)`；放进别的函数参数里报 `base out of range` |
| 15 | `try{ … return x … }` 里的 `return` 只结束 try 块，**不返回外层函数** | 函数「什么都没返回」，回调被记成失败；无任何异常日志 |
| 16 | 双引号字符串**不解释** `\r\n`（`#"\r\n"==4`），要真 CRLF 必须用 `'\r\n'` | 断言恒假、HTTP 报文拼错；打印出来肉眼看是「一样的」 |
| 17 | 函数实参位置不能写孤立的 `:`（会被当成具名参数），三元要写全 `? :` | 编译期语法错，**脚本零输出、不弹框、日志文件都不建** |
| 18 | `string.replace(s,pat,rep)` 返回 **(新串, 替换次数)** 两个值；`table.push(t, replace(...))` 与 `return replace(...)` 都会把次数一起带出去 | 容器里莫名多出数字元素（典型：日志每行后面多一个 `0`），按行解析全错位 |
| 19 | `process.kill(pid)` 内部是 `TerminateProcess(handle, 0)`，**被杀进程的退出码正好是 0**；且 kill 后 `p.read()` 直接返回 null，读循环里的停止检查根本走不到 | 点了"停止"、进程也确实死了，上层却把这一站记成"成功"，状态栏报"成功 1 个"。循环退出后要再查一次停止标志，见 `cli-wrapper-gui.md` §9.1 |
| 20 | 控件挂 `wndproc` 表时：处理器是 **4 参**（`hwnd,message,wParam,lParam`）**没有 `this`**，表键必须 `tonumber(hwnd)` 归一化（`ctrl.hwnd` 是 `addr`，回调里是整数） | 三处任错一处都**无报错**，只表现为"钩子进去了但值全错"（典型 `BM_GETCHECK` 恒 0），见 `language-pitfalls.md` §38 |
| 21 | `fsys.enum` 的回调里**不能再调 `fsys.findData`**（它内部重开 `FindFirstFile`，把外层枚举顶掉）；回调第 4 参就是填好的 `findData`，直接取属性/时间/大小 | 回调里 `findData` 字段全 `null`，报 `{Name}:'dwFileAttributes' {Type}:null`，看着像结构体声明错，见 `language-pitfalls.md` §39 |

## 第 3 步：调用 Win32 / COM 的标准姿势

```aardio
var d3d11 = ..raw.loadDll("d3d11.dll");                       //模块加载时取一次，别在循环里取
var api = d3d11.api("D3D11CreateDevice","int(pointer,INT,pointer,INT,pointer,INT,INT,ptr &,INT &,ptr &)");
var hr, dev, level, ctx = api(...);                            //按声明顺序接所有出参，用 _ 占位
var obj = ..raw.interface(ptr, IDXGIDevice);                   //裸指针 -> 可点方法的对象
var desc = DXGI_OUTPUT_DESC();                                 //结构体先实例化再传
obj.GetDesc(desc);                                             //值传参
```

要点：返回值顺序严格对应签名（错位是最高频 bug，多一个 `_` 占位就能对齐）；
vtable 按**槽位下标**声明，用不到的槽位写 `ptr v14 = "int()";` 顶住位置；
结构体尺寸用自检表兜底（见 `references/win32-com.md` 的 `types.check()` 模式）。

## 第 4 步：验证，而不是「看起来对」

任何交付前至少跑通下面三层中的前两层：

0. **语法体检**（先做这一步，否则后面全是瞎猜）：`test/check_syntax.aardio` 用
   `loadcode(code,"="++path)` 逐文件编译（**只编译不执行**），把 `{Line}`/`{Error}`/`{Near}`
   写进日志。语法错**不弹框、不写日志、脚本一行都不跑**，光看"没反应"能查一小时。
1. **无界面自检**：`test/selftest_xxx.aardio` 里 `import` 目标库、断言、把结果写进日志文件；
   由 `aardio_ide.py run <aproj> test/selftest_xxx.aardio` 触发，读日志文件判断。
2. **接口级验证**：服务起来后用 curl / Python 独立校验协议字节，不依赖自家网页。
3. **端到端**：无头浏览器截图确认真的画出了东西；GUI 用真实点击——**原生按钮发 `BM_CLICK`，
   `plus`/`bkplus` 发 `PostMessage(WM_LBUTTONDOWN/UP)`**（`SendMessage` 不可靠，见 `gui-styling.md` §4.5）。
   定位主窗口用 **PID + 窗口类 `AARDIO_FORM`**，别用标题（文案一改就全失效）。
4. **发布验证**（要出 exe 的必做）：`aardio_ide.py cmd <aproj> publish` 生成 exe，
   把它**单独**复制到一个空目录运行——只有这时还正常，才说明资源真嵌进去了。

细节与脚本模板见 `references/verification.md`。**「IDE 里没报错」不等于功能正确。**

## 第 5 步：GUI 与 HTTP 的约定动作

- 界面用 IDE 设计器生成的 `/*DSG{{*/ ... /*}}*/` 块，手改后仍能被设计器识别；
- 日志控件用 `listbox` + `add()` + `ensureVisible()`，时间戳用 `..time().format("%H:%M:%S")`；
- **日志框想加右键菜单，必须挂 `wndproc[0x007B]`**：`edit`/`richedit` 不混入 tracker，
  `onContextMenu` 静默无效；RichEdit 也没有系统自带菜单，自己 `win.ui.popmenu`（原生外观）。
  选区读取、`getSel()` 的两种返回值、`EM_GETTEXTLENGTH` 的换行计数，见 `gui-and-project.md` §3.2；
- HTTP 用 `wsock.tcp.simpleHttpServer.mainThread(app)`：`start(ip,port)` / `stop()` 可反复调用，
  适合绑在按钮上；`run()` 会阻塞，只能放线程；
- 老工程若用 `wsock.tcp.asyncHttpServer`（单线程异步）：handler 跑在 **UI 线程的 fiber** 里，
  `mainThread(app)` 换成 `srv.httpHandle = app`，运行前必须有 `win.loopMessage()`；
  长连接推流只能单路（多路会因 fiber 嵌套互相饿死，实测 5 路里 4 路拿不到数据）；
- 传给服务端的 `app` 函数必须自包含（只 import，不引外层变量）；
- 网页等静态资源用 `$` **编译期内嵌**：发布后不依赖 EXE 旁的文件夹，
  也绕开工作线程基准目录被 `documentRoot` 改过的问题。
  路径两种写法别混：主程序自己的资源 `$"?/web/index.html"`（应用程序基准目录），
  库自带的资源 `$"?~/lib/<name>/web/x.html"`（库搜索根，库被拷到别的工程也有效）；
  开头的 `?` 表示文件缺失时返回 `null` 而不报编译错（详见 `references/gui-and-project.md` §5.1）。

详见 `references/http-threads.md` 与 `references/gui-and-project.md`。

## 第 6 步：给 CLI 工具套 GUI（最高频场景）

aardio 不能跨平台，所以它最高频的用法就是**当"壳"**：真正的活交给一个现成的命令行工具，
aardio 只负责界面、批量、选项、日志、打包。完整流程见 `references/cli-wrapper-gui.md`，
这里只列**不看会返工**的六条：

| # | 结论 | 依据 |
| --- | --- | --- |
| 1 | **32 位宿主可以 `CreateProcess` 64 位 CLI 并读它的管道**，不受位数影响；唯一不行的是 `LoadLibrary` 64 位 DLL | §2，附 PE 头断言代码 |
| 2 | 动手前先写**探针脚本**查编码 / 行尾 / 退出码 / 交互提示，别靠肉眼看终端 | §1，看不出 `\r` 和编码 |
| 3 | `p.codepage = 65001`（或 936）；`p.read()` 吃 `\n` **留 `\r`**，每行都要 `stripEol`；循环里要 `peekErr(0)` 否则 stderr 灌满会把子进程憋死 | §4 |
| 4 | 工作线程**不能引用任何外部变量**（含同文件的文件级 `var`），工具函数写在 `_worker` 体内；**收尾段必须独立 `try` 并且一定发出完成通知**，否则界面按钮永久卡死 | §6，配界面 1 秒兜底定时器 |
| 5 | 日志必须**攒批**再 `appendText`：逐行追加 2672ms，50 行攒一批 110ms（**快 21 倍**）；`limit` 管不住膨胀，**按行裁头是负优化（慢 1.5~2.2 倍）**，超限直接整体清空 | §8，`test/selftest_logbox.aardio` 实测 |
| 6 | 选项配置（JSON）和批量目标列表（TXT）**必须分开存**：前者只由程序读写，后者用户会用记事本改 | §3.1 |
| 7 | 每个控件都要显式写 `anchors`：**不写不是「位置固定」**，而是位置按比例放大、尺寸不变，窗口一拖大就四散错位。贴窗口边用 `right=1`/`bottom=1`，两列分栏用小数比例，再用 `winform.minmax()` 钉住最小尺寸（记得 `import win.ui.minmax`）。**但「一组按钮 / 卡片内布局」不要用小数比例**（会被均匀拉散），改用 `preadjust` 手工重排，见 `gui-styling.md` §7 | `gui-and-project.md` §1.1 |

工程固定拆成六件套，`assets/cli-gui-skeleton/` 是可直接复制的骨架：

```
main.aardio              只有界面 + 事件转发
lib/<cli>/_.aardio       索引：import 五个子模块 + namespace <cli>;
lib/<cli>/util.aardio    路径/文本/URL（不碰界面）
lib/<cli>/config.aardio  选项默认值/范围/JSON 读写
lib/<cli>/targets.aardio 批量目标 TXT 读写与逐行校验
lib/<cli>/cli.aardio     参数构造 + popen 运行 + 输出分级
lib/<cli>/runner.aardio  工作线程 + 跨线程攒批 + 批量调度
```

**开工顺序不能颠倒**：先把 CLI 摸透 → 写 `buildArgs` 并用自检断言精确参数 →
写 `run` 跑通真实目标 → 写线程 → **最后才画界面**。
先画界面的代价是：等发现 CLI 会卡在交互提示上，布局全白做。

## 第 7 步：窗口美化（标题栏 / 卡片 / 皮肤 / 字体 / 布局）

完整手册见 `references/gui-styling.md`，可直接复制的可运行样板是
`assets/styled-gui-skeleton/`（1000×760、50 个控件，已实测：字体 24/24 命中雅黑、
常态与最大化坐标符合设计基准、三轮最大化/还原无重影）。**不看会返工的十条**：

| # | 结论 | 依据 |
| --- | --- | --- |
| 1 | 无边框窗口只写 `border="none"` + `win.ui.simpleWindow(winform, 字号, 按钮宽, 按钮高, 标题栏高)`。它内部已调 `shadow`（阴影 + 拖边改大小）和 `minmax`，**不要再调一遍 shadow**；顶部 `top<48` 那块**不要放控件**（会盖住标题栏） | §1，源码 simpleWindow.aardio:14/152 |
| 2 | `shell.skin()` 之后**最后**设 `shell.titlebar.argbColor`：`simpleWindow.skin()` 会拿关闭按钮的颜色覆盖标题色（:210），顺序写反标题就看不见 | §1.3 |
| 3 | 卡片用 `bkplus`（无窗口，支持 `border={radius=10}`）；`button/checkbox/radiobutton` 全部换 `plus` + `notify=1`。复选框/单选的选中态靠 `checked={iconText='\uF046'}` 换字形，**点击与 radioGroup 互斥都是自动的**，不用写逻辑 | §3、§4 |
| 4 | **`win.form` 的 `font` 不继承给子控件**。漏写 `font=` 的控件用系统默认 Segoe UI，中文走字体回退 → 看起来"发虚"且只有那一块发虚。每个控件都要写 `font=LOGFONT(h=-13;name='Microsoft YaHei UI')` | §6，实测 18 个控件漏写 |
| 5 | 布局挂 **`winform.preadjust`**，不要挂 `onSize`/`adjust`：`onSize` 是 `adjust` 的别名，触发点在 `_.aardio:713`，**晚于** `redraw()`(:704)，移完控件没人擦旧位置 → 最大化/还原后重影 | §7.2、§7.5 |
| 6 | 小数 `anchors` 是"父尺寸百分比"：设计 32px 的边距在 1920 宽下变 61px，一组本该 8px 间距的按钮被拉到 246px。**成组控件一律手工重排**（贴左/贴右/吃中间/均匀铺开四个算子），小数只用来表达"一条分界线" | §7.3 |
| 7 | **`win.form` 的 `bgcolor` 是 COLORREF（BGR）**，写 `0x1E2A38` 画出来是 RGB(56,42,30)；`bkplus.bgcolor` 反而智能识别 6 位/8 位。改完用 `PIL.getpixel` 采一次标题栏像素 | §2.1，bkplus.aardio:31-36 |
| 8 | 美化后若出现「缩放/最大化卡住半秒到一秒」：把直绘（`bkplus`）控件的 `setPos` 整体换成只改 `$rect` + `saveScale()` 的闭包，布局末尾补一次 `redrawBackground()`。**只优化自己的布局循环无效** —— 内置 `WM_SIZE` 在 `preadjust` 之前就先把它们逐个调了一遍（`_.aardio:650`）。实测 726→103ms、最大化 995→129ms | §7.7 |
| 9 | 判性能**只能用外部墙钟**（跨线程 `SetWindowPos` / `SendMessage(SC_MAX)` 是同步的）。内部 `time.performance` 埋点量不到内置 `WM_SIZE` 那段，会得出"已优化到 88ms"的假结论。顺带：`redraw()`/`UpdateWindow()` 不受 `WM_SETREDRAW` 约束 | §7.7 |
| 10 | **不要 `import fonts.fontAwesome`**：它注册字体后会 `PostMessage(HWND_BROADCAST, WM_FONTCHANGE)`，把用户拖到屏幕外的 mintty 等终端窗口挤回屏幕内（尺寸还会变 1~3px）。改为自己 `AddFontResourceEx(FR_PRIVATE)` + `gdip.privateFontCollection.createFamily` + 塞进 `fonts._privateGdipFamilies` 三件套 | §5.4 |

验证必须走四条（美化的问题肉眼基本发现不了）：`PrintWindow` 截图看形状、**枚举子窗口
`WM_GETFONT` 看字体名**、`EnumChildWindows` 抓坐标比设计基准、连续 3 轮最大化/还原后逐像素比对。
现成脚本：`assets/styled-gui-skeleton/tools/verify_layout.py`（`fonts` / `rects` / `shot` / `rounds`）。

### 补：如果窗口壳体不能动（要系统标题栏 / 已有 `BM_CLICK` 自动化）

那就**一个控件类都别换**，只给原生控件加 `BS_OWNERDRAW` 自绘 —— 见 `gui-styling.md` **§11**。
不看会返工的五条：

| # | 结论 | 依据 |
| --- | --- | --- |
| 1 | 按钮保持 `cls="button"` + **创建时** `ownerDraw=true`，挂 `onDrawItem(item,sx,sy)` 自己画。换 `plus` 会丢掉 `BM_CLICK`/Tab/IME，已有验收脚本全废 | §11.1 |
| 2 | **`BS_OWNERDRAW` 之后 `BM_GETCHECK`/`BM_SETCHECK` 系统不再维护**（不再是 `BS_AUTOCHECKBOX`）：`ctrl.checked` 恒 false、外部脚本读勾选态恒 0 → 必须用控件 `wndproc` 表把这两条消息接回来 | §11.3 |
| 3 | 自绘按钮**绝不能套 `win.ui.tracker`**：它的 `LBUTTONUP` 自己调一次 `oncommand` 又 `return null`，系统再发一次 `BN_CLICKED` → **点一次执行两遍**（后退退两页）。自己 `TrackMouseEvent` + `WM_MOUSELEAVE`，按下态用 `WM_DRAWITEM` 的 `ODS_SELECTED` | §11.2，附实测计数表 |
| 4 | 圆角输入框 = `bkplus` 圆角框画在**窗体背景**上 + 内缩 3px 的原生 `EDIT`。画在 EDIT 自己身上会被矩形窗口切成方角 | §11.4 |
| 5 | 自绘控件里的文字用 **GDI `DrawText`**，不要 GDI+ `drawString`（中文出重影）；顺序：GDI+ 画完先 `g.delete()` 再画字 | §11.5 |

图标另有三条：`default.aproj` 写 `icon="\app.ico"` + `winform.setIcon()`；**`WM_GETICON` 返回
NULL 是正常的**（图标注册在窗口类上）；验发布版只能 `shell32.ExtractIconExW` + `DrawIconEx`
逐像素比（见 §11.8）。

## 错误速查

| 报错 / 现象 | 根因 | 修法 |
| --- | --- | --- |
| `namespace not found!` | import 的文件没有同名 class；或用了 `namespace x{}` 块 | 加 `class <文件名>{ ctor(){} }`；常量顶格写 |
| `Can't modify the constant : 'POINT'` | 用了与内置常量/类型同名的标识符 | 加前缀，如 `dxPoint` / `dxRect` |
| ctor 里调用方法失败 / 值为 null | ctor 执行时实例未挂原型 | 逻辑移到文件级 `_fn(me,...)` |
| 赋值不生效 | 字段以 `_` 开头（ctor 外只读） | 改 `$` 前缀 |
| API 调用返回怪值或崩溃 | 结构体尺寸错 / 出参错位 | 加 `raw.sizeof` 期望值自检表；逐个对齐签名 |
| 工作线程里 `io.exists` 为 false | 线程基准目录不同 | 界面线程读好内容，经总线/参数传入 |
| 首页 404，或日志里出现 `/main.aardio`、`/screen/main.aardio` | 服务端会给**任何以 `/` 结尾**的路径补默认文档（默认 `main.aardio`，设 `defaultDocument = null` 也照补，因为 `x : "main.aardio"` 把 null 当缺省） | 在路由函数开头归一化：`/main.aardio`→`/`，`*/main.aardio`→`*/`；别在每条路由里写变体 |
| 打包后读不到 `web/`、首页白屏 | 运行时用 `/web/...` 读文件，但发布后"应用程序基准目录"变成 EXE 目录 | 改用 `$` 编译期内嵌；库内资源用 `$"?~/lib/<name>/web/..."`；该目录设 `embed="false"` 避免重复嵌入 |
| 容器/日志里每行后面多一个 `0`，或有数字元素混进字符串列表 | `string.replace` 返回 `(新串, 次数)` 两个值，被 `table.push` / `return` 一起带出去了 | 先赋值给局部变量，只把新串 return；见 `language-pitfalls.md` 陷阱四 |
| 脚本一行日志都没写，IDE 进程直接消失 | 很可能是无限递归（典型：实例方法与静态成员同名，静态版覆盖后方法又调"自己"） | 实例方法换名（如 `getStats`）；本地复现时先怀疑爆栈，别怀疑环境 |
| 传给 python/curl 的 `/xxx` 参数变成了 `C:/...` | Git Bash（MSYS）把以 `/` 开头的参数当本地路径转换，不是程序的问题 | `MSYS_NO_PATHCONV=1 cmd ...`，或在程序里补前导斜杠 |
| `string.match` 匹配不到含 `:` `.` 的字符串 | 模式串里 `.` 是任意字符、**`:` 是多字节字符（中文）**，不是冒号/点 | 纯文本查找改用 `string.indexOf` + `left/right` |
| 窗口最大化/拖大后控件四散错位、互相压住 | **不写 `anchors` 不是「位置固定」**，而是位置按 `scaleX/scaleY` 等比放大、尺寸不变 | 简单界面：每个控件都给 `anchors`，贴边用 `right=1`/`bottom=1`；卡片/成组控件：改用 `preadjust` 手工重排，见 `gui-styling.md` §7 |
| **只有某一块**文字发虚、模糊，旁边同类文字正常 | 那块控件漏写 `font=`，拿到系统默认 Segoe UI；它不含中文，走字体回退 | 逐控件补 `font=LOGFONT(h=-13;name='Microsoft YaHei UI')`；用 `WM_GETFONT` 枚举验证，见 `gui-styling.md` §6 |
| 最大化→还原后文字/控件出现**重影**（同一行两份、错开几像素） | 布局挂在 `onSize`/`adjust`，触发点 `_.aardio:713` **晚于** `redraw()`(:704)，控件移走后旧位置没人重画 | 改挂 `winform.preadjust`（:697，redraw 之前），见 `gui-styling.md` §7.5 |
| 最大化后**一组按钮被均匀拉开**、边距变宽（间距 8px 变 246px） | 小数 `anchors` 是"父尺寸百分比"，位置按比例放大而宽度不变 | 成组控件不要用小数，改 `preadjust` 手工重排（贴左/贴右/吃中间/均匀铺开），见 §7.4 |
| 拖边框改尺寸/点最大化时窗口**卡住半秒到一秒**才动 | `bkplus`（无句柄直绘）的原生 `setPos` = `show(false)`→改矩形→`show(true)`，每步一次整窗同步重绘；且内置 `WM_SIZE` 在 `preadjust` 之前就先把它们逐个调了一遍（`_.aardio:650`） | 用闭包把这 8 个控件的 `setPos` 换成只改 `$rect`+`saveScale()`，末尾统一 `redrawBackground()`；实测 726→103ms，见 §7.7 |
| 内部埋点显示"已优化到 88ms"，但手拖窗口还是很卡 | 内部计时只量到 `preadjust` 自己，量不到内置 `WM_SIZE` 里那段遍历 | 判据改用外部墙钟（跨线程 `SetWindowPos`/`SendMessage(SC_MAX)` 同步）；并多跑 12 轮看是否逐次恶化，见 §7.7 |
| 优化后逐像素比对发现"还原后多了 2% 差异"，疑似重影 | 可能是 ClearType 亚像素渲染开关状态变化导致的字体平滑差异 | 先做控制实验（静止窗口连拍两张必须 0 差异），再拿**未优化的基线版本**跑同一脚本比对差异像素数是否相同 |
| 自绘标题栏的标题看不见 / 和按钮同色 | `titlebar.argbColor` 写在 `shell.skin()` 之前，被 skin 用关闭按钮的颜色覆盖 | 把 `argbColor` 挪到所有 `skin()` 之后 |
| 窗口底色和设计稿不一致（深蓝写成深棕） | `win.form(bgcolor=)` 是 **COLORREF（BGR）**，`0x1E2A38` 实际是 RGB(56,42,30) | R/B 互换（`0x382A1E`）；改完用 `getpixel` 采点，见 `gui-styling.md` §2.1 |
| 标题栏被自己的控件盖住 / 顶部一截画不出来 | 有句柄的控件放进了顶部 48px，或控件 `top<48` | 业务控件 `top>=48`；实在要压住标题栏用 `win.ui.simpleWindow3`（orphanWindow） |
| 自动化点击 plus 按钮/复选框"没反应" | plus 不是 native button，**不响应 `BM_CLICK`**；**`SendMessage` 也不可靠**（回调里打开模态对话框时实测两次都不触发） | 用 `PostMessage(WM_LBUTTONDOWN/UP)`，lParam = 控件客户区坐标（鼠标可停别处）；要验真实操作路径才用 `SetCursorPos`+`mouse_event`，见 `gui-styling.md` §4.5 |
| 右键日志框毫无反应，`onContextMenu` 写了也不调用 | `edit` / `richedit` 不混入 `win.ui.tracker`，`onContextMenu` 是静默无效的 | 挂 `logBox.wndproc = { [0x007B/*_WM_CONTEXTMENU*/] = fn }` + `win.ui.popmenu`（底层 TrackPopupMenu，外观即原生）；RichEdit 本身没有系统菜单，见 `gui-and-project.md` §3.2 |
| `perform arithmetic on local 'flag' (string)`，保存对话框弹不出来 | `fsys.dlg.save(filter,title,dir,owner,flag,defFile)` 第 **5** 位是 flag（数字），文件名是第 6 位 | 改用 `fsys.dlg.saveOp(filter,title,dir,owner,defFile)`；弹框前先建好 `initialDir`，否则弹"文件名无效"，见 `language-pitfalls.md` §33 |
| `call 'SetFocus' (type: null)` | `::` 是内核/全局命名空间，`SetFocus` 没在那层声明 | 用 `win.setFocus(hwnd)`；`::` 只覆盖被显式声明的那批 API，见 `language-pitfalls.md` §36 |
| 第一次点按钮弹 `RAW CALLBACK ERROR`，之后再点就"没反应" | aardio 对**同一位置的窗口过程异常只弹一次**框，之后静默；报错语句之前的副作用已生效，所以看着"时好时坏" | 回调一律 `try/catch` + 写自家日志；不要用"再点一次试试"判定修好，见 §34 |
| `Attempt to call: null`（在定时器/事件回调里表现为"整段功能没反应"） | 调了不存在的函数，典型是 `string.rep`（aardio 是 `string.repeat(次数, 串)`，参数顺序反的） | 改 `string.repeat(n,s)`；回调开头落心跳文件定位，见 `language-pitfalls.md` §35 |
| 回归脚本突然报"没有主窗口"（昨天还是好的） | 主窗口标题被文案微调改掉，`find_window("旧标题")` 全部失效 | 改用 **PID + 窗口类 `AARDIO_FORM`** 定位；但类名会撞上机器上**别的 aardio 程序**，必须再叠 PID 或进程映像名，见 `verification.md` 陷阱 7 |
| 启动后任务栏、Alt+Tab 都找不到窗口；切到别的程序就**彻底隐身**（只能任务管理器杀） | `winform.show()` = `ShowWindow(SW_SHOW)`，**只显示不激活**；`border="none"` 的 `WS_POPUP`（无 `WS_CAPTION`）窗口要靠"被激活过一次"才被 shell 登记 | `show()` 后补 `..win.setForeground(hwnd,true)`；托盘启动路径不要加，见 `gui-and-project.md` §10 |
| 点标题栏最小化按钮**毫无反应**（既不最小化也不隐藏） | `onMinimize` 里写了 `return false`；wndproc 只把 `null` 当"未处理"，`false` 算"已处理" | 不勾托盘时**什么都不返回**，见 `gui-and-project.md` 第 9 节 / `language-pitfalls.md` 第 37 节 |
| 日志框不自动滚到底 / 用户翻历史时被拽回底部 | `appendText` 只移插入点不滚视图；`setSel(-1)+EM_SCROLLCARET` 只滚到光标，离底部还差十几行 | 追加**前**用 `GetScrollInfo` 判底部，`EM_LINESCROLL(0,0x7FFF)` 滚到底，见 `gui-and-project.md` 第 3.3 节 |
| 目录列表/文件时间比本机时间早 8 小时 | `fsys.fromFileTime` 与 `fsys.file.lastModified()` 返回的都是 **UTC 时间对象**（format 首字符 `!`），直接 `format` 出来的就是 UTC 墙钟 | 显示用 `t.local().format(...)`；写 HTTP 头用 `tostring(t)`（已是 RFC1123 GMT）；见 `language-pitfalls.md` §41 |
| 设了 `response.headers["Last-Modified"]`，响应里却没有这一行（也不报错） | time 对象是 `table`、`#` 为 0，写头循环把它当「多值头」遍历 → 零次 | 时间值必须 `tostring()` 再塞 headers；见 §42 |
| `for v in ..string.split(s, ",")` 一跑就 500（或值全不对） | aardio 的 `for v in 表` 迭代的是**下标** 1,2,3，不是元素值；拿下标去 `string.trim` 直接抛错 | 用 `for(i=1;#list;1)` 或 `for k,v in table.each(list)`；见 `language-pitfalls.md` §43 |
| 缓存/条件请求：只有 ETag 生效，带 `If-Modified-Since` 也总返回 200 | 漏实现 IMS；或 INM 不匹配时又回头用时间判（RFC 7232 §3.3 只认 INM 优先）；或 mtime 带亚秒没向下取整 | 见 `http-threads.md` §16 的四条要点 |
| 300 MB 的 POST 让 32 位进程内存冲到 640 MB（而 GET 下载大文件只有几十 MB） | 官方 `simpleHttpServer` 在进业务回调**之前**就 `postData()` 按 Content-Length 整读 form body（缓冲 + `raw.tostring` 复制 ≈ 2×），405 是读完才写的 | 用改名副本把自动读取限到 1 MB，大 body 交业务按需读；见 `http-threads.md` §15.1 |
| 自己改了 `lib/wsock/tcp/simpleHttpServer.aardio`，超时/补丁完全没生效 | import 顺序是 **内置库 > 公共库（标准库）> 用户库**，同名的用户库副本永远被遮住 | 换名字（如 `fileserver.httpsrv`）再显式 import；见 §15.2 |
| 给连接加了发送超时后，大文件下载反而把整个文件吃进内存 | `writeBuffer` 超时返回 `true,10035`，数据被复制进 `sendbuffer10035` 队列，而同步服务端没人消费它 | 必须检查第二个返回值，`==10035` 立刻 break；见 §15.3 |
| 几万条目的目录页要十几秒才开（内存也随条目涨） | 每个文件 `sizeOf`+`mtimeOf` 各一次 CreateFile；整页 `join` 再复制一份 | `findData` 取尺寸/时间 + 流式输出 + `fsys.enum` 收满就停；见 §15.5 |
| 自检报"全绿"但后面几十条其实没跑 | 脚本中途抛异常，结果文件只有半截、没有汇总行；检查器只数 FAIL 行 | 检查器必须校验汇总行 + 明细行数 + 总数下限，见 `verification.md` 陷阱 10/11 |
| IDE 跑脚本弹出「运行时错误」模态框卡住 | 未捕获异常；`thread.delay` 也不泵消息 | 测试脚本顶层 try/catch 兜底；等待用 `win.delay`，见 `verification.md` 陷阱 9/10 |
| 复选框/单选显示成实心方块或实心圆，像占位符 | 用了 `\uF0C8`(fa-square) / `\uF111`(fa-circle) 当未选中态 | 换空心字形 `\uF096` / `\uF10C`，选中态 `\uF046` / `\uF192`，见 §5.2 |
| plus 悬停时圆角突然变方 | `border.hover` 只写了 `color`，漏了 `radius` | 每个状态的 `border` 都把 `radius` 写全 |
| 字体图标的图标位置是空白/方框，但不报错 | 漏了字体注册（`name='FontAwesome'` 回退成系统字体）；或该码位不在字体里；**或自己注册时漏了塞 `fonts._privateGdipFamilies`（plus 走 GDI+，查不到就画空白）** | 用 §5.4 的三件套注册；用 fontTools 读 TTF cmap 确认码位存在，见 §5.3 |
| **程序一启动，别人家的窗口被挪了位置**（mintty 等终端从屏幕外被挤回屏幕内，尺寸还变 1~3px） | `import fonts.fontAwesome` 在注册字体后 `PostMessage(HWND_BROADCAST, WM_FONTCHANGE)`，向全系统广播"字体列表变了"，终端会重排版并贴回工作区 | 去掉该 import，用 §5.4 的写法自己注册（只加载、不广播）；日记本类不看字体度量的程序不受影响，别因此误判无关 |
| 状态栏文字变了、颜色不跟着变（一直是上一次的颜色） | `static` 改 `color` 不触发重绘，`text` 的重绘用了旧颜色 | setter 里补 `winform.lblStatus.redraw();`，见 `gui-styling.md` §8 |
| `winform.minmax` 报 `Attempt to call: null` | `minmax` 是 `win.ui.minmax` 混入到控件属性表的方法，没 import 就没有 | `import win.ui.minmax;` 后再 `winform.minmax(最小宽, 最小高)` |
| 向右贴边的控件随窗口变大而「往内缩」 | 把 `right=0.016` 当成「右边距 16px」，实际是「父宽度的 1.6%」 | 固定像素边距只能写 `right=1`；小数是比例 |
| `导入库失败,未找到扩展库: xxx` | ① 工程 `lib/` 下确实没有该目录；② 从 IDE 刚打开就抢跑运行，库索引还没建立 | 先确认 `lib/<name>/_.aardio` 存在；再延迟 1~2 秒重跑 |
| `catch` 里 continue 报语法错 | 语言限制 | 用 if 反向判断跳过 |
| 换成 `asyncHttpServer` 后界面卡死、其它路由全超时 | handler 跑在 **UI 线程的 fiber** 里，循环里 `sleep` 把消息循环停掉了（`sleep` 不处理消息） | 等待改 `..thread.delay(ms)`（界面线程自动走 `win.delay`） |
| 异步服务端多路推流只有一路有数据，其它 0 字节 | 泵消息导致后到请求在当前 fiber 内**嵌套**执行，只有最内层能推进 | 单路预览用异步；多路并发换 `simpleHttpServer` |
| `serveStream` 的 handler 里 `catch` 捕到的错误是 `null` | 框架的 `response.close()` 会抛 `error(null)` 解栈 | 正常现象；先判 `response._headersWritten` 再决定能否补错误页 |
| 某个字段的值恰好等于默认值，日志却全对 | `x : 默认值` 按真值取默认，显式传入的 `0` / `false` 被换成默认值 | 改成显式判 `null`；见 `references/language-pitfalls.md` §18 |
| `true ? 0 : 1` 得到 `1`；关键帧被当成补丁发出去，画面拼不起来 | 三元真分支为 `0` 会退化到假分支 | 真分支一律用 `if/else` 赋值；线格式常量 `0` 尤其危险 |
| `stack overflow (string slice too long)` / `base out of range` | `string.byte(s,i)` 返回的是「从 i 开始的全部字节」多返回值，不是单个字节 | 先 `string.sub(s,i,i)` 再取，见 `references/language-pitfalls.md` §19 |
| 结构体明明按文档写的，`raw.sizeof` 却大了 8 字节 | aardio 结构体按 4 字节对齐，`INT` 宽字段会把紧凑头撑开（12 字节变 20） | 用来做线格式时改成 `WORD×4 + INT` 摆成 12，并写字节级断言（见 `references/binary-protocol.md`） |
| 常量在文件级函数里能用，在**类方法体**里是 `null` | 类方法体的裸名走动态查找，`namespace` 块内落到 `self(namespace)` 上 | 类方法里写 `..<ns>.CONST`；见 `references/language-pitfalls.md` §20 |
| `不支持此操作:_set table` | `raw.loadDll()` 返回 cdata，不能往上挂字段 | 函数指针另存一个 `var`；见 §21 |
| 编译期 `预期:'<name>' 靠近:'_PKEY_NAME<constant>'` | `_` + 全大写会被词法层当成常量语法 | 换成 `WA_PKEY_*` 这类业务前缀；见 §22 |
| COM 调用不报错也不返回，日志停在上一行 | 出参用了 `ptr &x` 自动出参，在「只有出参」的形状上会无声卡死 | 声明成 `ptr`，调用方自己 `raw.buffer(4)` 接结果；见 `references/win32-com.md` |
| 音频流每隔一会儿丢包（约 10%） | `thread.delay(4)` 实际睡 15.6ms，跨过了 20ms 一换的音频包 | 启动时 `winmm.timeBeginPeriod(1)`；见 `references/wasapi-audio.md` §7 |
| 收到的 HTTP 502，服务端日志却什么都没有 | 参数被 shell 改写（`/audio/stream` → `C:/…`），请求打到了系统代理 | 传整条 URL 或 `MSYS_NO_PATHCONV=1` |
| 断言/比较「明明一样」却恒为假，解析结果全是垃圾 | 双引号写了 `"\r\n"`（4 字符），数据里是真 CRLF（2 字节） | 比长度 `#s` 而不是看内容；改用 `'\r\n'`；见 `language-pitfalls.md` §9 |
| 回调返回 `null`、所有 `break` 都不生效，但没有任何异常 | `try{...return...}` 的 return 不返回外层函数 | 用标志位收尾，`return` 写到 try 外面；见 §7 |
| 日志文件根本没被创建，IDE 也不停在出错行 | 实参位置有孤立 `:`（`f(a, b : c)`）导致编译失败 | 改 `f(a, b, c ? x : y)`；见 §18 末尾 |
| 脚本跑起来了但窗口不显示、日志停在某一行 | `winform.show()` 之前抛异常，IDE 弹了 `#32770` 模态框把线程卡死 | 逐段打日志定位，用窗口枚举找到并关掉弹框；或用 `call(main,null)` 兜住 |
| 多行文本塞进编辑框后挤成一行 | `edit` 控件只认 CRLF，源文本是 LF | 先 `toCrlf()` 归一化；见 `gui-and-project.md` §2 |
| `winform.edtXxx` 是 null，后面一用就崩 | `add()` 传了匿名表而不是 `名字={cls=...}` | 改成具名形式；见 `gui-and-project.md` §1 |
| 在 simpleHttpServer 上做子路由反代，chunked 上传的接口收不到 body | 框架只按 `Content-Length` 读请求体，chunked 直接丢且不报错 | 检测 `Transfer-Encoding` 回 411，或改用前置真代理；见 `http-threads.md` §13 |
| 反代一接就整站卡死（连静态页都打不开） | worker 池默认只有 2 个线程，同步转发被慢后端占满 | 用 `connectTimeout` 给上游设超时；并发场景换 nginx / `httpproxy`；见 §13 |
| `Attempt to call: table`（报在 `xxx = 库.类()` 这行） | 库文件里写了 `namespace a.b;` + `class b`，类名变成 `a.b.b` | `namespace` 只写父命名空间，见 `language-pitfalls.md` §26 |
| 工作线程跑完，日志停在半截，按钮永久卡死 | 线程里调了文件级 `var`（null），偏偏报在收尾段 → `wcDone` 永远发不出 | 工具函数写进 `_worker` 体内；收尾独立 `try` 且 `wcDone` 也 `try`；界面加 1 秒兜底定时器；见 §27 |
| `'SendMessage' Bad argument @3 {Expected}:pointer {Got}:number` | `::SendMessage` 的形参按 pointer 声明 | 传数值改用 `::SendMessageInt`；见 §29 |
| `'tostring' Bad argument @2 {Expected}:number {Got}:table` | 包了 raw API 的库函数多返回一个结构体（如 `richedit.getLength()`） | 先赋值再使用，别嵌套；见 §30 |
| `for(k,v in string.split(s,"\n"))` 报 `Attempt to call: table` | `string.split` 返回表，for-in 会把它当迭代器调用 | 先赋局部变量，再用 `for(i=1;#t;1)`；见 §28 |
| 日志框只显示一部分内容 / 越跑越卡 | `appendText` 次数太多（逐行追加比攒批慢 20 倍）；或文本无限膨胀 | 同色行合并成一次 `appendText`；超限整体清空；见 `cli-wrapper-gui.md` §8 |
| 界面日志只有开场白、进度不动，但**日志文件内容是完整的** | 工作线程 `post` 了消息但界面没订阅：漏了 `cmd.wcLog = wcLog` 那几行 | 补 `thread.command(winform)` + 三个赋值，且要在起线程之前；见 `cli-wrapper-gui.md` §7.1.1 |
| 子进程输出中文变 `��ʼ����` | `p.codepage` 和 CLI 实际输出编码不匹配（语义是"子进程输出是什么编码"） | UTF-8 用 65001、GBK 用 936、跟随系统用 0；实测对照见 §4.0 |
| exe 旁边凭空多出一整棵 `Users\Administrator\...` 目录树；`io.exist("\...")` 直接抛 `预期:value` | **`io.splitpath()` 的 `path` 不含盘符**：`"C:\a\b\x.log"` → `drive="C:"` + `path="\a\b\"`；开头那个 `\` 被当成「相对当前目录」，cwd 在 `dist` 时就建到 `dist\Users\...` 去了 | 拼回盘符：`if(#sp.drive && string.left(dir,1)==string.char(92)) dir = sp.drive ++ dir;`；顺带记住 splitpath **没有 `file` 键**，程序名要用 `name ++ ext` |
| 编译报 `预期:')'`、`靠近:'\'`，行号指向**毫不相干**的后面某行 | 引号串里写了 `'\'`：反斜杠把后面的引号转义掉，字符串一路吃到下一行才闭合，报错行只是"崩在这里" | 反斜杠一律 `string.char(92)`；双/单引号串都不处理反斜杠转义（`"\r\n"` 是 4 字符） |
| 数组字面量报 `预期:'}'` | 相邻字符串之间漏了分号：`{ "a" "b" }` | 写 `{ "a"; "b" }` |
| 解析命令行参数时"未知项"数量对不上、`argv[0]` 取到 null | **手写表字面量是 1 基，`string.cmdline` 的结果是 0 基**，同一个数组两种基址 | 先判基址：`var base = 1; if(type(argv[0])=="string") base = 0;` |
| 点了关闭按钮程序直接退出 / 最小化没进托盘 | `onClose` 与 `onMinimize` 的返回值语义**相反**：`onClose` 返回 `false` 才取消关闭，`onMinimize` 返回 `true` 才取消默认最小化 | 托盘常驻要两个都写，且**两个开关各自独立判定**（别写成"勾了最小化才允许关闭隐藏"，见 `gui-and-project.md` §9）；托盘回调消息固定 `0xACCF`（按 lParam 分发 `0x202`/`0x205`），弹菜单前必须 `win.setForeground(hwnd,true)` |
| 自绘复选框（`BS_OWNERDRAW`）勾选态读不到：`ctrl.checked` 恒 `false`、`BM_GETCHECK` 恒 0、验收脚本一直 FAIL | 加了样式位 `0xB` 之后就**不再是 `BS_AUTOCHECKBOX`**，系统不再维护勾选态（`BM_SETCHECK` 也失效） | 用控件 `wndproc` 表接管 `0x00F0` / `0x00F1` 两个消息；表键要 `tonumber(hwnd)` 归一化，处理器**4 参**，见 `gui-styling.md` §11.3 + `language-pitfalls.md` §38 |
| 自绘按钮**点一次执行两遍**（后退退两页、刷新刷两次） | 套了 `win.ui.tracker`：它 `LBUTTONUP` 里自己调 `oncommand` 再 `return null`，系统随后又发一次 `BN_CLICKED` | 去掉 tracker，自己 `TrackMouseEvent` + `WM_MOUSELEAVE`，按下态用 `ODS_SELECTED`；实测计数表见 `gui-styling.md` §11.2 |
| 挂了 `wndproc` 但"钩子明明进去了、值全错"（`BM_GETCHECK` 仍恒 0） | 处理器写成 5 个参数（实参整体右移一位），或表键用了 `ctrl.hwnd`（`addr`）而回调里是整数 | 4 参；键统一 `tonumber()` 归一化，见 `language-pitfalls.md` §38 |
| 自绘复选框"怎么点都勾着"（永远翻不回去） | `st.checked = st.checked ? false : true` —— 三元真分支落假值会退化，恒为 `true` | 改 if/else（同 §18 的 `0`/`false` 退化） |
| 脚本**一行日志都没写、也不弹框**，IDE 也没停在某行 | **编译期语法错**：不执行任何代码、不写日志、不弹 `#32770`，只在 IDE 状态栏闪一下「脚本错误 行号」 | 用 `loadcode(code,"="++path)` 自己做语法体检（只编译不执行），脚本 `assets/project-skeleton/test/check_syntax.aardio`；见 `verification.md` 陷阱 14 |
| `{Expected}:'<name>'  {Near}:'self'` | `self` 是**保留字**，不能当变量名（报错完全不提"保留字"） | 换 `selfPath` / `me`；见 `language-pitfalls.md` §14 |
| 写日志那段报 `Attempt to call: null`，日志停在半截 | 用了 `string.append`（**不存在**）；追加写是 `string.save(path, text, true)` | 换 `string.save(p, s, true)`；见 `verification.md` 陷阱 14 |
| 像素断言全红，采到的颜色像"泛黄的壁纸色" `(191,153,112)` | 屏幕护眼/蓝光滤镜把纯白压掉了 + 窗口没真在前台（`SetForegroundWindow` 被静默忽略） | 用已知纯白反推三通道增益，采样后换算回真实色；前置后用 `WindowFromPoint`+`GetAncestor(GA_ROOT)` 复核；见 `verification.md`「像素断言的三个前提」 |
| 任务栏/标题栏还是默认图标；`WM_GETICON` 拿不到图标 | `win.form` 把图标注册在**窗口类**上（`hIcon=_HAPPICON`），窗口实例本身没有；且只设了 aproj 或只设了 `setIcon` | 三处都设（aproj `icon=` / `setIcon()` / 多尺寸 ico）；验类图标用 `GetClassLongPtr(GCLP_HICON)`，验发布版用 `shell32.ExtractIconExW` + `DrawIconEx` 逐像素比；见 `gui-styling.md` §11.8 |
| 编译报 `The first letter of the reserved constant name must be capitalized!` | `::` 后面写了小写开头的标识符（`::win.getStyle`）—— `::` 只认大写开头的保留常量名 | 命名空间成员用 `..win.getStyle` / `win.getStyle`；顺带记牢是 `win.getClass`（没有 `getClassName`）、`win.getStyleEx`（没有 `getExStyle`），见 `language-pitfalls.md` §36 |
| 改了代码**一点效果都没有**（新加的日志一行不出现），也没报错 | F5 编译的是 IDE **编辑器缓冲**：文件在 IDE 打开状态下被外部工具改过，IDE 不知道磁盘变了 | `taskkill //F //IM aardio.exe` 后重开再 run；判据是"新加的启动日志完全缺失"，见 `ide-automation.md` §4.0 |
| 上一条命令里好好的窗口，下一条命令里找不到了 | 从 Bash 起的 IDE/程序是这条命令的子进程，命令结束就被回收 | 启动 + 鼠标操作 + 截图写进**同一条** bash 命令，见 `ide-automation.md` §4.0.1 |
| `lib/a/b.aardio` 报 `namespace not found!`，可语法体检全绿 | 文件里写的是父命名空间 `namespace a;`，应为 `namespace a.b;`；`loadcode` 只编译不执行，查不出模块注册错 | 平铺函数写 `namespace a.b;`（有 class 才写 `namespace a;` + `class b`），见 `language-pitfalls.md` §40 |
| 枚举目录时 `findData.dwFileAttributes` 为 null / 报 `{Type}:null` | 在 `fsys.enum` 回调里又调了 `fsys.findData(fullpath)`，把外层枚举状态顶掉 | 直接用回调第 4 个参数；要"收满就停"就 `return false`，见 `language-pitfalls.md` §39 |
| 文件名里的修改时间**差 8 小时**（或差一个时区） | `findData.ftLastWriteTime` 是 **UTC** 的 FILETIME；`fsys.fromFileTime` 只做 `FileTimeToSystemTime`，没转本地时间 | 先 `Kernel32.FileTimeToLocalFileTime` 再 `FileTimeToSystemTime`，见 `language-pitfalls.md` §39 |
| 一排按钮加了 `win.ui.tooltip` 却**不弹** | ① 提示控件没建起来（`tip` 为 null）；② 按钮 `disabled`；③ **在跑旧代码**（§4.0） | 自检里数一遍 `for(k,v in tip.tooltips)` 并把句柄落盘；16 个按钮应有 16 条，见 `gui-and-project.md` §13 |
| 想给提示框换背景色/文字色，改了没反应 | 启用视觉样式时 `TTM_SETTIPBKCOLOR`/`TTM_SETTIPTEXTCOLOR` 被系统忽略（实测截图**二进制相同**） | 别改，用系统默认米黄框；多行提示自己写 `'\r\n'`，见 `gui-and-project.md` §13 |
| 列表列宽不跟窗口变 / `setColumns` 传的宽度"没生效" | 只传标题时列宽是按标题长度比例算的近似值；第二参 `widths` 只有传**数字数组**才生效 | 列宽一律 `lv.setColumnWidth(w,列序号)`，并在 `syncList` 末尾重算，见 `gui-and-project.md` §11 |
| `win.ui.grid` 的单元格编辑框**字号/字体和列表不一致**（中文发虚） | 浮层 `edit` 是单独创建的（`LOGFONT(h=12)`），不继承 listview 字体 | `grid.editBox.font = fontSmall`，见 `gui-and-project.md` §11 |
| 单击某列进不了编辑 / 点复选框也弹编辑框 | 没挂 `NM_CLICK`，或 `hitTest` 的 `flag & 0x8`（`LVHT_ONITEMSTATEICON`）没让位 | `lv.hitTest()` → 判 `row` / `flag` → `grid.beginEdit(row,col)`，见 `gui-and-project.md` §11 |
| 担心"后挂的 `prenotify` 会把 grid 的双击/空格编辑冲掉" | **`prenotify` 是合并式赋值**（metaProperty `_set` 走 `table.assign`），加键不会替换整表；只有**同一个消息键**才会互相覆盖 | 不用抢顺序；用 `for(k,v in lv.prenotify)` 打印实际键集合核对，见 `gui-and-project.md` §11 |
| 文件/文件夹对话框还是**小方块、不能输入路径** | 用了 `fsys.dlg.open/saveOp/openDir`（`OPENFILENAME` / `SHBrowseForFolder`，XP 时代控件） | 文件夹用 `fsys.dlg.dir/dirs`（第 5 参传固定 `clientGuid`）；打开/保存自己封 `IFileOpenDialog/IFileSaveDialog`，见 `gui-and-project.md` §12 |
| `dlg.$SetFileTypes(...)` 弹 `RAW CALLBACK ERROR` | 结构体数组写成了 `{struct arr = specs}` | 必须 `{struct array[] = specs}`，元素 `{ustring name; ustring spec}`，见 `gui-and-project.md` §12 |
| 新版文件对话框每次都是默认小尺寸，记不住上次大小 | 没传 `clientGuid`；`IFileDialog` 按 GUID 记忆窗口位置尺寸 | 每个用途一个固定 GUID 并 `dlg.setClientGuid(...)`，见 `gui-and-project.md` §12 |
| `Attempt to call: {Name}:'time' {Type}:null`（`fsys.time` / `fsys.file` 也是 null） | `import fsys` **不包含**子库；`fsys.time`、`fsys.file` 各自是独立库 | 分别 `import fsys.time;` / `import fsys.file;`，缺一个就整块功能 null |
| 设修改时间后回显差 8 小时 | `fsys.time().fromSystemTime(t)` 得到的 FILETIME 是 UTC，`toSystemTime()` 拿出来还是 UTC 墙钟 | 回显本地时间必须 `FileTimeToLocalFileTime` → `FileTimeToSystemTime`；写回用 `fsys.file(p,0x100).setFileTime({creation=cur.creation;access=cur.access;write=ft})`（目录会自动补 `FILE_FLAG_BACKUP_SEMANTICS`） |
| `time("abc")` 不报错给了 `2026-01-01`；`time("2020-02-30")` 悄悄变成 `2020-03-01` | `time()` 只做数字提取，**不做校验**，多余日顺延 | 自己拆字段做范围校验；构造后用 `format("%Y-%m-%d %H:%M:%S")` **回读比对**，不一致就判「日期不存在」。另：`time(y,m,d,h,mi,s)` 数字构造会报 `Invalid locale!`，要用 `time({year=..;month=..})` |
| `table.sort(t, function(a,b){…})` 报 `_get table 'b': null` / `compare number with null` | aardio 的比较函数**只有一个参数**：`lambda(next) owner.k < next.k`（`owner` 是当前元素，返回「当前是否排在 next 前面」） | 写成 `..table.sort(t, lambda(next) owner.k < next.k)`；要稳定排序就自己写插入排序（`table.sort` 不保证稳定） |
| 同一批里「父文件夹 + 它内部的文件」改名，文件报 `0x3 系统找不到指定的路径`，回滚也失败 | 只按深度排序不够：整批「先全改临时名、再全改最终名」时，父目录在阶段一就被改成临时名，子项临时路径立刻失效 | 先按深度**分组**，每组内部完整走完两阶段再处理上一层；见 `references/language-pitfalls.md` §44 |
| 撤销/后续步骤对着一个已不存在的目录操作（`0x3`、`0x2`） | 记录里存的是**改名当刻**的绝对路径，父目录后再改名，子项记录全过期 | ①记录里落「改完后磁盘上的真实路径」；②需要翻译时用「旧目录→新目录」映射做**最长前缀替换**（替换结果还要再翻一次，支持嵌套）；判目录用「该路径是否出现在别人的父目录链上」（`dirKeySet`），别用文件系统试探 |
| **目标程序崩在 `COMCTL32.dll`（`0xc0000005` / `0xc000041d`，listview 同一偏移），自己写的自动化脚本发完 `LVM_*` 就崩** | `LVM_GETITEMPOSITION` / `LVM_GETSUBITEMRECT` / `LVM_SETITEMSTATE` 这些**带指针**的消息，Windows **不会**把缓冲区编到目标进程；listview 直接往调用进程的地址写 → 目标进程 AV | ①优先不用：坐标靠「表头子窗口 `SysHeader32` 的高度 + 行高」算出来，再真实点击；②确需发这类消息，用 `VirtualAllocEx` 在**目标进程**分配、`WriteProcessMemory` 放结构体、再把那个地址当 lParam；③崩溃后先查 `Get-WinEvent Application` 的 `Application Error`（模块名+偏移最能定性），别先怀疑业务代码 |
| 跨进程点「新文件名」单元格后，下一次点击**没反应**，右键还弹出「撤销/剪切/粘贴」菜单 | aardio `win.ui.grid` 的原地编辑框提交后**仍握着鼠标捕获**（`edit.capture=true`）；下一次 mousedown 被它吃掉，右键则弹 EDIT 自己的菜单 | 提交（`WM_KEYUP VK_RETURN`）后先往列表**空白处**左击一下放掉捕获，再继续操作；判「编辑框还在」不能只看 `IsWindowVisible`（隐藏了仍握着捕获） |
| 消息框/日志里出现字面量 `\r\n` | aardio **双引号串不做转义**：`"a\r\n"` 是 6 个字符，`'a\r\n'` 才是 4 个 | 要换行/制表就写单引号串 `'\r\n'` / `'\t'`；这条同样会坑到 `string.format` 的格式串和 `msgbox` 文案 |
| 跨进程 `SetWindowTextW` 给 aardio 的 `edit` 灌了文字，`GetWindowTextW` 读得到，但程序里 `edit.text` 仍是空 | `edit.text` 走的是控件的缓存，只有真正产生 `EN_CHANGE` 的输入才更新 | 自动化改成逐字符 `PostMessage(WM_CHAR, ord(ch), 1)`（等价用户键入）；别用 SetWindowText 造输入 |
| IDE 驱动返回“已发送 run”，但脚本一行都没跑，结果文件还是上一次的 | IDE 还没加载完 / 状态不一致，指令丢了；**日志文件时间戳没变** | 先 `taskkill /F /IM aardio.exe` 再驱动；每次都核 `log` 的 mtime，别只看内容（内容一样最容易骗过自己） |
| 模块里 `var _fn = function...`，同模块另一个成员函数裸名调 `_fn(...)` 报 `{Kind}:self(namespace) {Type}:null` | 函数体里的裸名走 `self`（命名空间）查找，`var` 声明的是**文件局部**，不是成员 | 想被同模块其他成员调用，就声明成成员：`_fn = function(...)`，调用写 `..<ns>._fn(...)`（同文件其它 `_sub/_intOf` 都是这个写法） |
| `Attempt to call: {Kind}:method(table) {Name}:'csv' {Type}:null` | `string.csv` 是标准库的**独立子库**，`import string` 不带它 | `import string.csv;`（同为独立库的还有 `fsys.time` / `fsys.file`） |
| 用 `string.csv().each(path)` 读带「字段内换行」的 CSV，记录条数变多、字段被拆到两行 | `each` 内部是 `io.lines` **逐行**迭代，跨行字段天然被拆断（实测同一文件 `parse` 得 2 条、`each` 得 **3** 条） | 整读 + `parse(text)`；只有"确定没有跨行字段"的大文件才用 `each`，见 `list-csv.md` §7 |
| 导出的 CSV 用 Excel/WPS 打开中文全是乱码 | 没写 UTF-8 BOM（Excel 对无 BOM 的 UTF-8 按本地 ANSI 猜） | `string.save(file, string.char(0xEF,0xBB,0xBF) ++ text)`，见 `list-csv.md` §10 |
| 用 Excel「另存为 CSV」给的文件，导入后中文全是乱码（不报错，数据里烂掉） | 用 `string.isUtf8` 的三态判编码，把 `null` 当成"纯 ASCII 直接返回"。**`isUtf8` 的 null 只是"不是 UTF-8"**，里面混着 ANSI(GBK) 与 UTF-16 | 改用 `string.getUtf(s)` 的位标志：`&8`=UTF-8（纯 ASCII 也是 8）、`&16`=UTF-16、`&1`=本机 ANSI，见 `list-csv.md` §10 的实测表 |
| 全选/反选/导入后，勾选态和模型对不上（有的行自己翻了回去） | `lv.setChecked` 会发 `LVN_ITEMCHANGED` → `onCheckedChanged` 回调再回写模型，等于"边批量改边被单条覆盖" | 批量设置期间用一个 `syncing` 标志，回调首行 `if(syncing) return;`，见 `list-csv.md` §3 |
| 点列头排序后顺序乱、相同值的行来回跳、按大小排变成按字符串排 | ① `table.sort` **不稳定**；② 排序键直接用了数字/大小写混合字符串 | 自己写稳定归并排序（`aardio-MultiRename/lib/renamer/model.aardio` 的 `_mergeSort`）；数值键零填充 `%012d`、文本键 `string.lower`、类型列用 `"1文件"/"2文件夹"` 前缀，见 `list-csv.md` §4 |
| 导出的 CSV 原样导回来，统计显示「将改时间 N 项」，实际执行一项都没动 | 导出时「修改日期」列写的是**现值**，导入侧把它当成"目标值" | 导入侧对"和现值差 < 2 秒"的时间按"不改"处理（与执行侧同一容差）；凡是导出带"当前值"列的，都要定义这个容差，见 `list-csv.md` §12 |

## 资源索引

| 文件 | 内容 |
| --- | --- |
| `references/language-pitfalls.md` | 语言/运行时硬规则逐条详解，附错误现象与正确写法（§33 `fsys.dlg.save` 参数位、§34 窗口过程异常只弹一次、§35 `string.repeat`、§36 `::` 命名空间与 `win.getClass/getStyleEx`、**§38 控件 `wndproc` 表：4 参 / `this` 未绑定 / 表键 `tonumber` 归一化 / `BS_OWNERDRAW` 弄丢 `BM_GETCHECK`**、**§39 `fsys.enum` 回调不许嵌 `findData` + FILETIME 要转本地时区**、**§40 子命名空间写错只在运行期报错**） |
| `references/win32-com.md` | raw API、结构体、COM vtable、GDI+、字节缓冲区、结构体尺寸自检 |
| `references/http-threads.md` | simpleHttpServer 全用法、**asyncHttpServer 对比与选型**（§12）、**给子路由挂反代的边界**（§13）、**服务端渲染页面的前端过滤**（§14）、**内存/阻塞四陷阱：POST 回调前整读 body、同名用户库被标准库遮住、`writeBuffer` 的 10035 队列、目录页整页拼串**（§15，含实测数字）、**条件请求 INM/IMS 的正确口径**（§16）、流式推流、线程模型、thread.table 总线；时间口径（UTC/本地、Last-Modified 写法）见 `language-pitfalls.md` §41/§42 |
| `references/gui-and-project.md` | win.form / DSG 设计器块、**窗口缩放与控件自适应 `anchors`（§1.1，含默认行为陷阱、四字段语义表、分栏换算、minmax）**、控件与事件（含 edit 只认 CRLF、add 必须具名）、**richedit 日志面板的容量与性能实测**（§3.1）、**日志框右键菜单与选区 API**（§3.2，wndproc[0x007B] + popmenu）、**日志自动滚屏与「是否在底部」判定**（§3.3，GetScrollInfo 像素单位 + EM_LINESCROLL）、**托盘常驻时 onClose/onMinimize 的返回值差异**（§9）、**show() 不激活导致无边框窗口不进任务栏/Alt+Tab**（§10）、**列表 `win.ui.grid` 单元格原地编辑**（§11：`setColumns` 不设列宽、浮层 `editBox` 字体独立、单击进编辑要挂 `NM_CLICK`、`prenotify` 是合并式赋值）、**Vista+ 系统文件对话框自己封 `IFileDialog`**（§12：`FOS_*` 选项、`clientGuid` 记忆尺寸、`{struct array[]}`、DirectUI 不可 PrintWindow）、**悬浮提示 `win.ui.tooltip`**（§13：`addTool`、`'\r\n'` 换行、视觉样式下配色无效）、.aproj 与嵌入资源、库索引与 intellisense |
| `references/list-csv.md` | **listview 当表格用 + CSV 导入导出**：`checkbox/fullRow/gridLines` 三件套、**数据源与视图分离**（`syncList` 重建 + `syncing` 挡事件 + `setRedraw` 包裹 + 勾选态逐行恢复）、列宽手算（`getClientRect` 而非 `winform.width`、最后一列留下限）、**勾选列用 `onCheckedChanged`**（别自己解析 `LVN_ITEMCHANGED`）、勾选 vs 选中两套状态、**稳定归并排序**与排序键归一化（`%012d` / lower / 类型前缀）、多选与 `onRightClick` 右键菜单、**跨进程读列表的崩溃边界**（带指针 `LVM_*` 必崩 + `dumpState` 状态导出通道）、**`string.csv` 能力实测对照**（支持跨行字段/空字段/`""`，但 `each` 逐行会拆断、`hasHeader=true` 会启用 Markdown 智能处理）、RFC4180 编码器、**按行切 + 引号奇偶**的解析性能技巧、BOM 与三态 `isUtf8`、表头契约与文件级/记录级错误分层、导入唯一键合并与**现值容差**、导出默认名与失败上报 |
| `references/cli-wrapper-gui.md` | **给 CLI 工具套 GUI 的完整手册**：值不值得套、CLI 摸底清单与探针脚本、32 位宿主驱动 64 位子进程（附 PE 头断言）、六件套库结构、`process.popen` 六个坑、参数构造与命令行预览、线程三条铁律与骨架、跨线程攒批、日志双写与实测性能、停止中断（kill 退出码是 0、收尾要把进度条与计数一起复位，§9.1/§9.2）、配置/列表分离持久化、打包发布、七层验证清单、常见 CLI 怪癖表 |
| `references/gui-styling.md` | **窗口美化手册**：`simpleWindow` 无边框标题栏（时序、skin、关闭红底、argbColor 顺序）、两套颜色写法（COLORREF/ARGB 与 `bkplus` 的智能识别）、`bkplus` 卡片、`plus` 全套 skin 状态与复选框/单选选中态、FontAwesome 字形表与验证、**`fonts.fontAwesome` 的 `WM_FONTCHANGE` 全局广播会把别人窗口挤回屏幕内（§5.4）**、**字体不继承导致的中文发虚**、**`preadjust` 手工重排与重影/散架的根因**、**缩放卡顿的根因与 `setPos` 替换法（§7.7，含 A/B 数据与外部计时脚本）**、**§11 保留原生壳体只美化控件（`BS_OWNERDRAW` 按钮/复选框、圆角输入框、GDI 画字、程序图标、最小骨架）**、验证五件套 |
| `references/verification.md` | 三层验证法、无界面自检、协议探针、无头截图、GUI 真实点击（plus 用 PostMessage 的实测对照）、**模态对话框必须脚本自己收（填名/点保存/超时 WM_CLOSE）**、**按 PID+`AARDIO_FORM` 类名定位而不是标题**、布局体检、**陷阱 14：编译错误不弹框不写日志 → 用 `loadcode` 做语法体检**、**像素断言的三个前提（色偏标定 / 前台复核 / 采样避开文字）**、**浮层文案批量核对（提示/气泡：存在性 + 位置 + 拼图，别跨架构读 32 位 TOOLINFO）** |
| `references/ide-automation.md` | WM_COPYDATA 驱动 IDE：原理、窗口定位、指令格式、坑、**§4.0 F5 编译的是编辑器缓冲（改完代码没反应的头号原因）**、**§4.0.1 从 Bash 起的 IDE 随命令结束被回收 → 启动+操作+截图写进同一条命令** |
| `references/dxgi-capture.md` | DXGI 桌面抓屏实战拆解：脏矩形、指针通道、会话重建、线格式 |
| `references/binary-protocol.md` | 跨语言线格式：抄现成格式、12 字节紧凑头对齐写法、字节级自检、reserved 复用、四层验证（含第三方页面 CDP 验证法） |
| `references/wasapi-audio.md` | **WASAPI 音频采集实战**：COM 声明约束、回环链路、设备名读注册表、24 字节音频包头、静音/心跳、定时器精度、Web Audio 抖动缓冲、音画同步与验证顺序 |
| `scripts/aardio_ide.py` | 命令行驱动 IDE：`find` / `open` / `run` / `cmd`，路径自动探测 |
| `scripts/ide_out.py` | 读 IDE 的**输出面板**文字（跨进程 `WM_GETTEXT`，编译错误显示在那里）+ `--dialogs` 枚举全部 `#32770` 对话框文字（运行时错误框） |
| `assets/project-skeleton/` | 可直接复制的最小工程骨架（main 仅 GUI + lib 用户库）；附 `test/check_syntax.aardio`：**全工程语法体检**（`loadcode` 只编译不执行，逐文件报 `{Line}`/`{Error}`/`{Near}`） |
| `assets/cli-gui-skeleton/` | **可直接复制的「CLI 套壳 GUI」骨架**，已实测跑通：批量列表 + 选项持久化 + 彩色日志 + 进度 + 停止 + 工作线程攒批 + 41 条自检。改 4 处即可接自己的 CLI |
| `assets/styled-gui-skeleton/` | **可直接复制的「美化界面」骨架**，已实测跑通：无边框标题栏 + 三张圆角卡片 + 三套 plus 皮肤 + 复选/单选 + 进度 + 彩色日志 + `preadjust` 手工重排（50 个控件）。附 `tools/verify_layout.py`：截图 / 字体枚举 / 坐标打印 / 多轮最大化比对。改 DSG 与 preadjust 坐标即可 |
| `assets/native-theme-skin/` | **「不换壳体、只美化原生控件」的参考实现**（`theme.aardio`，600 行）：三套按钮皮肤 + GDI+ 折线勾的复选框 + `bkplus` 圆角输入框 + 状态栏条；来自实测项目（40 条像素断言 + 298 条自检通过），收进技能包只改了 namespace 并重新编译校验 |
| `assets/sysdlg/` | **Vista+ 新版系统文件对话框**（`dlg.aardio`，100 行）：补齐标准库缺的「打开/保存」（`fsys.dlg` 那两个还是 XP 的 `OPENFILENAME`）；含 `clientGuid` 记住尺寸、`FOS_*` 选项、`{struct array[]}` 过滤器写法；文件夹走 `fsys.dlg.dir/dirs` 多选。已实测 960×540 带地址栏 |
| `assets/csv-kit/` | **可直接拷进工程的 CSV 小库**（`lib/csvkit/`，4 文件 ≈ 300 行）：RFC4180 编解码、BOM 与 UTF-8/UTF-16/GBK 归一（`getUtf` 位标志，不踩 `isUtf8` 的 null 陷阱）、表头契约校验、文件级/记录级错误分层。附 29 条无界面自检 + README 用法 |
