# HTTP 服务与多线程

aardio 官方 `wsock.tcp.simpleHttpServer`（源码 `lib/wsock/tcp/simpleHttpServer.aardio`）是
一个够用的单文件 HTTP 服务端：路由自己分发、响应自己写、可以当流式接口用。

---

## 1. 两种启动方式，选错就卡死界面

```aardio
import wsock.tcp.simpleHttpServer;

//① 阻塞式：一直跑在 accept 循环里 —— 只能放线程，或做一次性脚本
wsock.tcp.simpleHttpServer(8080).run(app);

//② 可控式：起工作线程、等端口绑定成功、可反复 start/stop —— GUI 按钮用这个
var srv = wsock.tcp.simpleHttpServer.mainThread(app);
srv.threadNum = 8;
srv.start("127.0.0.1", 8090);
...
srv.stop();          //之后还能再 start()
```

`mainThread(app)` 返回的对象里：

| 成员 | 说明 |
| --- | --- |
| `start(ip, port)` | 起线程并**等到绑定成功**，返回 `true` 或 `false, err` |
| `stop()` | 关闭监听，所有在跑的请求线程会被中断 |
| `getUrl()` | 形如 `http://127.0.0.1:8090/` |
| `threadNum` | 并发请求线程数（默认 8），每个长连接占一个 |
| `defaultDocument` | 默认文档名，决定 `"/"` 被重写成什么（默认 `main.aardio`） |
| `codeFileMode` | 设为 `"deny"` 可禁止把目录当 CGI 执行 |

启动失败的常见原因：端口被占用（`stop()` 后立刻重启也可能占着，等 200ms 或换端口）、
IP 不是本机地址、Windows 防火墙弹窗被拒。

## 2. 请求回调的签名与分发

```aardio
var app = function(response, request, session){
	var path = request.path;
	if(path == "/api/stats"){ ... }
	else{ response.status = "404 Not Found"; response.write("404"); }
}
```

**`app` 会被序列化到服务端工作线程重新编译**，所以它必须自包含：
不能引用外层局部变量、不能引用外层 import 的结果。标准写法是两段式：

```aardio
//① 入口只做 import + 转发（这个函数里绝对不能有外部变量）
streamServer.httpApp = function(response, request, session){
	import dxgi.streamServer;
	..dxgi.streamServer.handle(response, request, session);
}

//② 真正的逻辑：跑在工作线程自己的命名空间里
streamServer.handle = function(response, request, session){
	var path = request.path;
	if(path == "/stream"){ _routeStream(response, request); }
	...
}
```

## 3. 「以 `/` 结尾」的路径会被补上默认文档

服务端在处理请求前会给**任何以 `/` 结尾**的路径拼上 `defaultDocument`（默认 `main.aardio`）：

| 浏览器请求 | `request.path` 实际值 |
| --- | --- |
| `/` | `/main.aardio` |
| `/screen/` | `/screen/main.aardio` |
| `/screen` | `/screen`（没有结尾斜杠，不动） |
| `/screen/stream` | `/screen/stream`（不动） |

**别指望 `srv.defaultDocument = null` 能关掉它**：引擎里的写法是 `,this.defaultDocument : "main.aardio"`，
给字段赋 `null` 等于删键，`: ` 运算符又把它补回默认值，所以照样会拼。（官方注释说 null 可禁用，实测不成立。）

正确做法是在路由函数开头**归一化一次**，后面所有路由都不用管这层差异：

```aardio
var path = request.path;
if(path == "/main.aardio"){
	path = "/";
}
elseif(#path > 11 and ..string.right(path, 11) == "main.aardio"){
	path = ..string.left(path, #path - 11);     // "/screen/main.aardio" -> "/screen/"
}
```

症状对照：浏览器打开首页 404、但直接访问 `/stream` 正常；日志里能看到 `/main.aardio` 这种路径。

## 4. 响应对象

```aardio
response.contentType = "application/octet-stream";
response.headers["Cache-Control"] = "no-store";
response.status = "404 Not Found";
response.write(bytes);                 //第一次 write 时自动刷出状态行与响应头
response.errorStatus(500, "出错了");
response.close();
response._headersWritten               //头是否已发出（只读）
```

流式接口的三条经验：

1. **先设头、先写第一段**，让浏览器立刻进入"正在接收"状态，否则用户会看到长时间空白；
2. `write()` 返回 false 表示**客户端已断开**，立即 `break` 退出循环，回收线程；
3. `catch` 里如果头已经发出去了，**不要再写错误文本**（会混进二进制流），直接 `close()`：

```aardio
catch(e){
	if(!response._headersWritten) response.errorStatus(500, tostring(e));
	else response.close();
}
```

**`contentType` 里不要手写 charset**：框架写响应头时会自动追加 `"; charset=UTF-8"`，
自己再加一遍会变成 `text/html; charset=utf-8; charset=UTF-8`。只写 `"text/html"` 即可。

**二进制响应要主动关掉 charset**，否则 `image/jpeg; charset=UTF-8`、`application/octet-stream; charset=UTF-8`
这种头也会出现（多数客户端能容忍，但不规范）：

```aardio
response.contentType = "application/octet-stream";
response.charset = "";     //关掉自动追加的 charset
```

长连接推送用 `Connection: close` + 无限写，比 chunked 简单可靠：

```aardio
response.contentType = "application/octet-stream";
response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate";
response.headers["X-Content-Type-Options"] = "nosniff";

if(!response.write(helloPacket)) return;    //握手
while(!bus.get("closed")){
	var packet = bus.get("packet");
	if(packet and !response.write(packet)) break;
	..sleep(8);
}
```

## 5. 工作线程的基准目录不是工程目录

服务端线程会按 `documentRoot` 重设"应用程序基准目录"。在工作线程里写
`io.exists("/web/index.html")` 会落到别的盘符根目录上，读不到文件。

**首选做法：静态页面根本别在运行时读 —— 用 `$` 在编译期嵌进 EXE。**

```aardio
var _embeddedPage = $"?/web/index.html";   //编译期常量，任何线程都能直接用
```

这样发布后不依赖 EXE 目录旁的 `web/`，也绕开了基准目录问题。
细节见 `gui-and-project.md` 的 §5.1。

**次选做法：在界面线程（`start()` 里）把资源读成字符串，放进总线传给工作线程。**

```aardio
//界面线程
var html = ..string.load(..io.fullpath("/web/index.html"));
bus.set("page", html : "");

//工作线程
var page = bus.get("page");
```

静态资源要兼顾「IDE 里跑（硬盘文件）」和「编译成 exe（嵌入资源）」两种情况：

```aardio
var candidates = { me.pagePath };                 //嵌入资源路径 "/web/index.html"
var abs = ..io.fullpath(me.pagePath);
if(abs) ..table.push(candidates, abs);            //硬盘绝对路径兜底
```

## 6. 线程模型：生产者不等消费者

```aardio
界面线程   ── 启停 / 读统计 ──────────────┐
捕获线程   ── 产出最新帧 ──► 总线(thread.table) ──► HTTP 工作线程 ──► 客户端
```

关键设计：**总线只存"最新一帧"，不是队列**。捕获线程永远不等待客户端；
慢客户端自然读到更新的帧，等于丢帧，但采集帧率不受影响。这正是不卡顿的推流语义。

```aardio
import thread.table;

//任何线程调用，拿到的都是同一张共享表
var bus = ..thread.table("myapp.bus");
bus.set("packet", packet);
var p = bus.get("packet");
```

要点：

- `thread.table` 是跨线程共享表，**只放字符串/数字/小表**，不要放大对象或 GUI 句柄；
- 用 `seq` 自增做"有没有新数据"的判断，避免每轮都拷贝几百 KB：

```aardio
var seq = bus.get("seq") : 0;
if(seq != lastSeq){ lastSeq = seq; packet = bus.get("packet"); }
else ..sleep(8);
```

- 消费者要能**优雅退出**：总线上放一个 `closed` 标志，`stop()` 时先置 true，
  让所有推送循环退出，再真正关服务。

## 7. 线程函数写法

```aardio
import thread;

var _worker = function(stopFlag, arg1, arg2){
	import thread;
	import thread.table;      //线程里要重新 import
	var bus = ..thread.table("myapp.bus");
	while(!stopFlag.get()){   //用可共享的标志对象，不要用外层局部变量
		...
	}
}

var th = thread(_worker, stopFlag, 1, 2);
th.wait();      //或 th.free()
```

- 线程函数**不能有闭包**（见 `language-pitfalls.md` 第 11 条）；
- 停止标志用 `thread.table` 或专门的标志对象，不要用普通布尔局部变量；
- 线程里出错不会冒泡到界面线程，**必须自己 try/catch 并把错误写进总线**，界面定时读出来显示。

## 8. 服务生命周期：先关入口，再关数据源

```aardio
stop = function(){
	bus.set("closed", true);     //① 让所有 /stream 循环退出
	if(this.$srv){ this.$srv.stop(); this.$srv = null; }   //② 关监听
	if(this.$loop){ this.$loop.stop(); this.$loop = null; } //③ 停采集
	bus.set("closed", false);    //④ 复位，允许再次 start
}
```

顺序反了会出现「采集已停但客户端仍在收到旧包」或「端口没释放导致第二次启动失败」。

## 9. 让客户端"立刻有画面"

增量协议的新客户端如果只收变化区域，画布会大面积空白。两个必备动作：

1. 连接时先发**握手包**（尺寸、协议版本）；
2. 连接时向采集线程**请求一张整屏关键帧**（`kfWant` 自增 → 采集线程看到就出图写 `kfPacket`），
   等到之后再进入增量循环。

```aardio
var want = bus.get("kfWant") + 1;
bus.set("kfWant", want);
for(i=1;60;1){
	if(bus.get("kfSeq") >= want){ kfPacket = bus.get("kfPacket"); break; }
	..sleep(50);
}
```

## 10. 用 curl 就能验的路由设计

调试期至少提供三类路由，别只有流：

| 路由 | 用途 |
| --- | --- |
| `GET /` | 观看页 |
| `GET /snapshot.jpg` | 单帧图，`curl -o shot.jpg` 立刻能看 |
| `GET /api/stats` | JSON 运行状态，脚本断言用 |

`/api/stats` 至少回：`{ok, running, width, height, seq, frames, fps, clients, reopens, uptimeMs, lastPacketBytes, error, protoVersion}`。
排查时先看它，能立刻区分「没采集」「没客户端」「报错了」三种情况。

## 11. 库与 HTTP 的边界：别让库抢宿主的路由表

给「已经有 simpleHttpServer + 多条业务路由」的老项目加功能时，最容易犯的错是把整个
HTTP 服务端也封装进库里。结果是：宿主想加一条路由，得先研究库的路由分发；库换到别的
工程又要改端口、改 documentRoot、改静态资源根。

正确的切法是**库只产出数据，宿主拥有路由**：

```aardio
// ---- 库：不 import 任何 HTTP 库 ----
// 只用到 response 的这几个成员（鸭子类型，谁的响应对象都能用）：
//   contentType / charset / headers / write() / errorStatus() / close() / _headersWritten
lib.liveStream.serveStream = function(response, options){
	response.contentType = "application/octet-stream";
	response.charset = "";                       //二进制不要 charset
	if(!response.write(lib.hello())) return;      //返回 false = 客户端已断开
	while(还在跑){ if(!response.write(packet)) break; }
}

// ---- 主程序：路由表全在这里 ----
var app = function(response, request){
	import lib.liveStream;                        //函数会被复制到工作线程，只能 import
	if(path == "/screen/stream"){ ..lib.liveStream.serveStream(response); return; }
	//……宿主原有的路由……
};
```

三条经验：

1. **阻塞式推送占满一个工作线程**。`threadNum` 要按并发客户端数留够（8 个客户端就要 ≥8），
   否则第 9 个连接会排队到超时。要几百路并发得换 WebSocket/异步方案。
2. **宿主先关 HTTP，再关数据源**。HTTP 一关，阻塞中的 `write()` 返回 false，推流循环自然退出；
   反过来先停采集，服务端线程还在等 `seq` 变化，要等超时才退。
3. **握手/关键帧这类「连接期状态」要放库内**，别让宿主自己拼：宿主只调一个 `serveStream`，
   库内部依次做 握手 → 请求关键帧 → 补最新帧 → 增量循环。宿主想自定义传输层时，
   把 `requestKeyframe / waitKeyframe / latest / waitSeq` 这几个原语暴露出来就够了。

「开箱即用」的诱惑用一个**可选范例文件**满足（例如 `lib/x/streamServer.aardio`），
但**不要**把它写进 `_.aardio` 的 import 链——`import x` 时不应该连带拉进 HTTP 依赖。

## 12. asyncHttpServer 与 simpleHttpServer：能不能换、换了差在哪

两个服务端是**完全不同的执行模型**，同一个 handler 写法的适配成本不一样。
判断标准不是"接口像不像"，而是"handler 跑在哪个线程、能不能阻塞"。

| | `simpleHttpServer` | `asyncHttpServer` |
| --- | --- | --- |
| handler 运行位置 | 独立工作线程池（`threadNum`，默认 8） | **UI 线程**里的 `fiber` |
| handler 能否阻塞 | 可以，睡多久都行 | **不能**，睡住就是整个界面停摆 |
| 唤醒方式 | 线程自然推进 | `fiber.resume` 只调**一次**；handler 里 `yield` 出去**没人再唤醒** |
| 长连接推流 | 占一个线程，天然支持多路 | 只能"在 handler 里跑到结束 + 自己泵消息" |
| 并发推流 | 每路一个线程，互不影响 | 会嵌套，只有最内层能推进 |
| 挂 handler | `mainThread(app)` / `new(app)` | `srv.httpHandle = app`（构造函数不收 app） |
| 额外要求 | 无 | 必须有 `win.loopMessage()`，服务端跑在界面线程 |

### 12.1 关键事实：`sleep` 不泵消息，`win.delay` / `thread.delay` 泵

这是整件事的根因，可以 5 行代码测出来：界面线程里放 50ms 定时器，
然后分别 `sleep(1000)`、`win.delay(1000)`，看定时器走了几次。

实测结果：`sleep(1000)` 期间 **0 次**；`win.delay(1000)` **17 次**；`thread.delay(1000)` **16 次**。

所以在异步服务端里，按下面这样写推流循环：

```aardio
// ❌ 异步服务端下：整个界面线程连同 GUI 一起冻住
while(还活着){ if(有新帧) response.write(pkt); else ..sleep(8); }

// ✅ 用 thread.delay：界面线程里自动变成 win.delay（边等边处理消息），
//    普通工作线程里自动退化成 sleep —— 一份代码两种服务端都能用
while(还活着){ if(有新帧) response.write(pkt); else ..thread.delay(8); }
```

实测对比（同一份代码，只改等待函数，端口 8092，推流同时每 0.4s 打一次业务路由）：

| 等待方式 | 业务路由 | 推流 |
| --- | --- | --- |
| `sleep` | 28 秒采样内 **0 次成功**（全部超时） | 字节还在流，但吞吐 ~130KB/s 且频繁停顿 |
| `thread.delay` | **46/46 成功**，平均 16ms、最大 152ms | 20 秒连续 5.1MB（~416KB/s） |

### 12.2 代价：单线程下多客户端会互相饿死

泵消息时新连接进来，`onHttpRead` 会在**当前 fiber 内部**再起一个 fiber 跑它的 handler。
于是形成嵌套：外层 fiber 只有在内层返回后才可能继续推进，而内层是死循环不会返回。
结果就是"最里面那个客户端独占一切"。

5 路并发同时拉流的实测（每路 8 秒累计字节）：

```
simpleHttpServer   2815 / 2928 / 2832 / 3052 / 3024 KB   ← 5 路都完整
asyncHttpServer    3688 /  471 /    0 /  299 /    0 KB   ← 4 路被饿死
```

**结论：异步服务端只适合"一个观看端 + 一批普通接口"。要多路同时看屏幕流，必须用 simpleHttpServer。**

### 12.3 传输细节差异

- **keep-alive 会走 chunked**：`asyncHttpServer` 的 `request.keepAlive` 只有在请求头显式带
  `Connection: keep-alive` 时才为真；为真且没有 `Content-Length` 时自动 `Transfer-Encoding: chunked`，
  每条 `response.write()` 变成一个 chunk。浏览器/fetch 会自动解码，前端不用管；
  自己写裸 socket 客户端时才需要处理分块。
- **断开检测**：客户端断开后 `response.write()` 返回 `false`，错误串是
  `Connection reset by peer #10054`（正常断开）或 `TCP 客户端已断开`（对端对象已销毁）。
  别把 `write` 返回 false 一律当成"发送缓冲满"——10035 那种情况框架会**缓存并返回 true**。
- **`response.close()` 会在 fiber 内抛 `error(null)`** 来解栈，`try/catch` 能捕到，
  `tostring(e)` 就是 `"null"`。所以 handler 里 `catch` 必须先用 `response._headersWritten`
  判断能不能再写错误页，否则会往二进制流里混 HTML。
- 异步版对 `/config/`、`/lib/` 开头的路径**硬编码 403**；静态资源不要放在这两个前缀下。

### 12.4 选型建议

| 场景 | 选哪个 |
| --- | --- |
| 屏幕流要多人同时看 | `simpleHttpServer`（每路一个线程） |
| 界面程序顺带一个本地接口 + 单路预览 | `asyncHttpServer`（不额外开线程，和 GUI 同一消息循环） |
| 需要 WebSocket / 单端口多种协议 | `asyncHttpServer` + `onUpgradeProtocol` |
| 长连接数量不确定、要几百路 | 都不合适，换 WebSocket 或自管 socket |
