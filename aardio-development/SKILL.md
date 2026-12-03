---
name: aardio-development
description: aardio 桌面程序开发与排错手册。当任务涉及编写、修改、调试 aardio 代码（.aardio / .aproj），或需要：调用 Win32 raw API / COM 接口 / 声明结构体与 vtable、用 win.form 做 Windows 图形界面、用 wsock.tcp.simpleHttpServer 起 HTTP 服务或流式推送、在 simpleHttpServer 上给某个子路由做反向代理（转发到另一个后端服务）、开线程与 thread.table 跨线程通信、把功能封装进 lib 用户库以便迁移、做 DXGI 屏幕采集与推流、设计与浏览器/其它语言逐字节对齐的二进制线格式（字节序、结构体对齐、kind/flags、自检断言）、通过 WM_COPYDATA 驱动 aardio IDE 运行调试打包、或排查 namespace not found!、Can't modify the constant、结构体尺寸错位、未找到扩展库、工作线程读不到文件、打包后嵌入资源失效、三元被 0 吃掉、string.byte 栈溢出、双引号里 \r\n 不生效、try 里的 return 不返回外层函数 等问题时，使用本技能。
agent_created: true
---

# aardio 开发手册

aardio 是一门「小语法 + 直连 Win32」的桌面脚本语言：语法接近 JS/Lua 混合体，
标准库用原生 Win32 实现，进程是 **32 位**，代码在 IDE 里按 F5 由宿主解释执行。
它的坑几乎全部集中在 **import/namespace 的登记时序**、**类成员与 ctor 的可见性**、
**同名成员的覆盖**、**raw 结构体的字节布局**、**线程函数的闭包隔离** 这几件事上。

## 何时使用

- 写新的 aardio 程序 / 给现有工程加功能；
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

**边界比分层更重要**：库**不要**替宿主持有 HTTP 服务端/路由表/窗口。宿主（主程序）
本来就有 `simpleHttpServer` 和多条业务路由时，正确的形态是：

- 库只暴露「数据」和「写进一个 response 对象」的函数，**不 import 任何 HTTP 库**；
- 路由映射全部留在主程序，接入时只加一行 `if(path == "/xxx"){ ..lib.serveStream(response); return; }`；
- 实在想要「开箱即用」的封装，另写一个 `*Server.aardio` 当**可选范例**，
  且**不要**把它列进 `_.aardio` 的 import 链（否则 `import 库` 会连带拉进 HTTP 依赖）。

## 第 2 步：遵守 10 条硬规则

完整解释与反例见 `references/language-pitfalls.md`，这里只列会直接导致失败的：

| # | 规则 | 违反后的现象 |
| --- | --- | --- |
| 1 | `import a.b` 要求 `b.aardio` 里存在 **class b** | `namespace not found!` |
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

1. **无界面自检**：`test/selftest_xxx.aardio` 里 `import` 目标库、断言、把结果写进日志文件；
   由 `aardio_ide.py run <aproj> test/selftest_xxx.aardio` 触发，读日志文件判断。
2. **接口级验证**：服务起来后用 curl / Python 独立校验协议字节，不依赖自家网页。
3. **端到端**：无头浏览器截图确认真的画出了东西；GUI 用真实点击（找到按钮 hwnd 发 BM_CLICK）。
4. **发布验证**（要出 exe 的必做）：`aardio_ide.py cmd <aproj> publish` 生成 exe，
   把它**单独**复制到一个空目录运行——只有这时还正常，才说明资源真嵌进去了。

细节与脚本模板见 `references/verification.md`。**「IDE 里没报错」不等于功能正确。**

## 第 5 步：GUI 与 HTTP 的约定动作

- 界面用 IDE 设计器生成的 `/*DSG{{*/ ... /*}}*/` 块，手改后仍能被设计器识别；
- 日志控件用 `listbox` + `add()` + `ensureVisible()`，时间戳用 `..time().format("%H:%M:%S")`；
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
| 脚本一行日志都没写，IDE 进程直接消失 | 很可能是无限递归（典型：实例方法与静态成员同名，静态版覆盖后方法又调"自己"） | 实例方法换名（如 `getStats`）；本地复现时先怀疑爆栈，别怀疑环境 |
| 传给 python/curl 的 `/xxx` 参数变成了 `C:/...` | Git Bash（MSYS）把以 `/` 开头的参数当本地路径转换，不是程序的问题 | `MSYS_NO_PATHCONV=1 cmd ...`，或在程序里补前导斜杠 |
| `string.match` 匹配不到含 `:` `.` 的字符串 | 模式串里 `.` 是任意字符、**`:` 是多字节字符（中文）**，不是冒号/点 | 纯文本查找改用 `string.indexOf` + `left/right` |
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

## 资源索引

| 文件 | 内容 |
| --- | --- |
| `references/language-pitfalls.md` | 语言/运行时硬规则逐条详解，附错误现象与正确写法 |
| `references/win32-com.md` | raw API、结构体、COM vtable、GDI+、字节缓冲区、结构体尺寸自检 |
| `references/http-threads.md` | simpleHttpServer 全用法、**asyncHttpServer 对比与选型**（§12）、**在 simpleHttpServer 上给子路由挂反代的可行边界与写法**（§13）、流式推流、线程模型、thread.table 总线 |
| `references/gui-and-project.md` | win.form / DSG 设计器块、控件与事件（含 edit 只认 CRLF、add 必须具名）、.aproj 与嵌入资源、库索引与 intellisense |
| `references/verification.md` | 三层验证法、无界面自检、协议探针、无头截图、GUI 真实点击 |
| `references/ide-automation.md` | WM_COPYDATA 驱动 IDE：原理、窗口定位、指令格式、坑 |
| `references/dxgi-capture.md` | DXGI 桌面抓屏实战拆解：脏矩形、指针通道、会话重建、线格式 |
| `references/binary-protocol.md` | 跨语言线格式：抄现成格式、12 字节紧凑头对齐写法、字节级自检、reserved 复用、四层验证（含第三方页面 CDP 验证法） |
| `references/wasapi-audio.md` | **WASAPI 音频采集实战**：COM 声明约束、回环链路、设备名读注册表、24 字节音频包头、静音/心跳、定时器精度、Web Audio 抖动缓冲、音画同步与验证顺序 |
| `scripts/aardio_ide.py` | 命令行驱动 IDE：`find` / `open` / `run` / `cmd`，路径自动探测 |
| `assets/project-skeleton/` | 可直接复制的最小工程骨架（main 仅 GUI + lib 用户库） |
