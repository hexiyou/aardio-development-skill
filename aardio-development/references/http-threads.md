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

**先记住这个管道模型**：`simpleHttpServer` 每个 TCP 连接只处理**一个**请求，
处理完就关；`response.open()` 里把 `Connection: close` **硬编码写死**
（源码注释：「线线程服务端不支持 Keep-Alive」）。所以它做不了 HTTP/1.1 长连接复用，
也没法在响应之后继续用这条连接——这是后面 §13「能不能挂反代」和能不能做 WebSocket 的根因。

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

## 13. 在 simpleHttpServer 上给子路由挂反向代理：能做与不能做

典型诉求：老工程已经用 `simpleHttpServer` 起了一个站点，现在想把 `/api/` 这一段
交给另一个后端服务（Python/Go/Node），其余路由保持不变。

### 13.1 先说结论：不要改库，包一层

| 做法 | 可行性 | 结论 |
| --- | --- | --- |
| 改 `lib/wsock/tcp/simpleHttpServer.aardio` 源码 | 技术上能跑 | **绝对不要**。官方库在安装目录，换机器/升级 IDE 立刻被覆盖；它还是 `web.dav.server` 的基类，改了波及其它库 |
| 在工程 `lib/` 下放一份同名副本覆盖（shadow） | 能生效（工程库优先于安装目录） | 也不建议。等于 1000 行 fork，官方一改就失同步 |
| 在 `app` 回调最前面加前置拦截 | **推荐** | 零侵入，只加十几行判断；原路由一行不动 |
| 继承或包装成 `xxxProxy` 类，内部仍调用 `server.run(app)` | **推荐**（要复用时） | 转发逻辑收进自己的 `lib/`，`main.aardio` 只多一行 |

前置拦截的形态（`app` 的第一个参数是 **response**，不是 request）：

```aardio
server.run(
	function(response, request, session){
		if(..string.startsWith(request.pathInfo, "/api/", true)){
			return apiProxy.handle(response, request);   // 处理完自己 close
		}
		// ↓ 以下原有逻辑一行不动
		...
	}
)
```

### 13.2 这个库的硬约束（决定了能力边界）

以下都是从源码读出来的，不是推测：

| 事实 | 出处 | 后果 |
| --- | --- | --- |
| 一个 TCP 连接只处理一个请求，完了就关 | `run()` 里 `response.close(true)` 之后归还线程 | 没有 keep-alive，每个前端请求都要新建一条到后端的 TCP |
| `Connection: close` 是硬编码 | `response.open()` 里 `owner.headers.Connection = "close"` | 无法协商长连接；也无法在响应后继续用这条连接 |
| worker 线程数固定，默认 2 | `this.threadNum = 2` + `thread.works(threadNum, …)` | 同步转发时**一个慢后端就能吃掉一半容量**；两个慢请求 = 整站（含静态页）转圈 |
| 请求体只按 `Content-Length` 读 | `postData()` 里 `socketClient.read(request.contentLength)` | **chunked 上传会静默丢 body**，不报错 |
| `socketClient` 是 `run()` 的闭包私有变量 | 没有挂到 `request` / `response` 上 | 拿不到裸 socket → **做不了 WebSocket / 101 双向隧道** |
| 响应头由框架统一写 | `response.open()` 先写 `Content-Type` 再遍历 `headers` | `Content-Type` 塞进 `headers` 会写**两遍**；`Connection`/`Date` 会被框架的写法盖掉 |
| 重复头已被合并 | 解析时 `httpHeaders[lastHeaderKey] = h[2]` | 多个 `Cookie`、多个 `Accept` 只剩最后一个，转发是有损的 |
| `request.pathInfo` 已被 URL 解码 | `inet.url.decode(environ.PATH_INFO)` | **不能直接拼进请求行**；中文/空格会变成非法请求。要用 `request.uri` 截原始路径 |

对比一下：`asyncHttpServer` 有 `onUpgradeProtocol(client, request, response, session)`，
**把裸 client 交出来了**，所以在它上面能做真正的 WebSocket 隧道。`simpleHttpServer` 没有这个口子。

### 13.3 能力边界一览

| 场景 | 能不能 |
| --- | --- |
| GET/POST + `Content-Length` 的 JSON/HTML 接口 | ✅ 可以 |
| 响应是普通长度或 chunked（解块后转发） | ✅ 可以，但 chunked 只能「读一块写一块」，不能原样透传字节 |
| 大文件下载（几百 MB） | ⚠️ 勉强，会长时间占住 worker |
| 前端 chunked 上传（`Transfer-Encoding: chunked`） | ❌ 读不到 body，必须回 `411` |
| SSE / 长轮询 / 流式响应 | ⚠️ 单向可以，但 worker 被钉住，只能撑极少量并发 |
| WebSocket / `Upgrade: websocket` | ❌ 拿不到 socket，做不了 |
| `Expect: 100-continue` | ❌ 框架不回应 100，客户端会白等 1 秒 |
| 高 QPS（几十以上） | ❌ 无 keep-alive + 2 worker，TIME_WAIT 和排队都会炸 |

### 13.4 真要写的话，这六件事一件都不能漏

1. **连接和收发都要显式设超时**：`client.connect(ip,port)` **没有超时参数**，
   后端不可达时会一直等到系统 SYN 重试耗尽（Winsock 默认十几到二十几秒，取决于系统设置），
   直接把 worker 焊死。
   用 `connectTimeout(ip, port, 3)`（单位是**秒**）+ `setTimeouts(5000, 10000)`（单位**毫秒**）。
2. **chunked 请求体直接拒绝**，别装作能处理：`request.headers["transfer-encoding"]` 有值就回 411。
3. **构造转发路径用 `request.uri` 而不是 `request.pathInfo`**：前者是原始未解码的。
4. **`Content-Type` 走 `response.contentType` / `response.charset`**，不要塞 `headers`；
   `Content-Length`、`Connection`、`Date` 也不要透传（框架会自己写）。
5. **响应体用 `readBuffer` + `response.writeBuffer` 流式搬**，不要 `read(len)`——
   `read(len)` 内部是 `do{ recv }while(len)`，**会一直阻塞到读满 len 字节或对端关闭**；
   SSE、chunked 边收边发、大文件慢网络都会长时间拿不到数据，worker 就这么被钉住。
6. **`response.close()` 不要包在 `try` 里**：它靠抛 `error(null)` 解栈，catch 到的是 `"null"`。

骨架（只保留要点，按自己工程补细节）：

```aardio
import wsock.tcp.client;
var CRLF = '\r\n';

var proxyPass = function(response, request, upHost, upPort, prefix){
	var hdrs = request.headers;

	// 1. chunked 请求体读不了，明确拒绝（静默丢 body 比报错更糟）
	//    判 null 而不是判真值：空串在 aardio 里是真
	if(hdrs["transfer-encoding"] !== null){
		response.status = "411 Length Required";
		response.write("chunked request body is not supported");
		response.close();
		return;
	}

	// 2. 带超时连上游（connect 无超时参数，必须用 connectTimeout）
	var c = ..wsock.tcp.client();
	if(!c.connectTimeout(upHost, upPort, 3)){
		c.close();
		response.errorStatus(502, "upstream unreachable");
		return;
	}
	c.setTimeouts(5000, 10000);

	// 3. 用 request.uri 截原始路径（pathInfo 已解码，含中文会拼出非法请求行）
	var uri = request.uri;
	var q = ..string.indexOf(uri, "?");
	var rawPath = q ? ..string.left(uri, q - 1) : uri;
	var target = ..string.slice(rawPath, #prefix + 1, #rawPath);
	if(!#target) target = "/";
	if(q) target = target ++ ..string.slice(uri, q, #uri);

	var lines = { request.method ++ " " ++ target ++ " " ++ request.protocol };
	..table.push(lines, "Host: " ++ upHost ++ ":" ++ upPort);
	..table.push(lines, "X-Forwarded-For: " ++ request.remoteAddr);
	..table.push(lines, "X-Forwarded-Proto: " ++ request.scheme);
	if(request.host) ..table.push(lines, "X-Forwarded-Host: " ++ request.host);

	for(k, v in hdrs){
		if(type(k) != "string") continue;              // 数字下标是 {name;value} 对，跳过
		if(k == "host" or k == "connection" or k == "keep-alive"
			or k == "transfer-encoding" or k == "content-length") continue;
		..table.push(lines, k ++ ": " ++ v);           // 键已是小写，HTTP 头大小写不敏感
	}

	var body = request.postData();                     // 只有 Content-Length 时才有值
	if(body) ..table.push(lines, "Content-Length: " ++ #body);

	if(!c.write(..string.join(lines, CRLF) ++ CRLF ++ CRLF)){ c.close(); response.errorStatus(502); return; }
	if(body) c.write(body);

	// 4. 读上游响应头（readTo 的返回值不含结束串，且逐字节读，只适合头部）
	var head = c.readTo(CRLF ++ CRLF);
	if(!head){ c.close(); response.errorStatus(502, "no response head"); return; }

	var headLines = ..string.splitEx(head, CRLF);       // 注意：这里必须是 2 字节的真 CRLF
	var sp = ..string.indexOf(headLines[1], " ");
	response.status = sp ? ..string.slice(headLines[1], sp + 1) : "502 Bad Gateway";

	var clen;
	for(i=2; #headLines; 1){
		var line = headLines[i];
		var sep = ..string.indexOf(line, ":");
		if(!sep) continue;
		var name  = ..string.trim(..string.left(line, sep - 1));
		var value = ..string.trim(..string.slice(line, sep + 1, #line));
		var lower = ..string.lower(name);

		if(lower == "content-type"){
			// 走 contentType/charset：塞进 headers 会被框架写两遍
			var semi = ..string.indexOf(value, ";");
			response.contentType = semi ? ..string.trim(..string.left(value, semi - 1)) : value;
			var cs = ..string.match(value, "charset=([^;]+)");
			response.charset = cs ? ..string.trim(cs) : "";
			continue;
		}
		if(lower == "content-length"){ clen = ..tonumber(value); continue; }   // 自己按 clen 搬
		if(lower == "connection" or lower == "transfer-encoding" or lower == "date") continue;
		// 其余头照抄。同名多条合成表，框架遍历 headers 时会把表值逐条写成同名头
		if(response.headers[name] === null) response.headers[name] = value;
		elseif(type(response.headers[name]) == "table") ..table.push(response.headers[name], value);
		else response.headers[name] = { response.headers[name]; value };
	}

	// 5. 流式搬 body：read(len) 会一直阻塞到读满，必须用 readBuffer
	//    注意区分「有长度(含 0)」和「没长度」：clen 为 0 时不能进无长度分支，否则会空等
	var buf = ..raw.buffer(65536);
	if(clen !== null){
		var left = clen;
		while(left > 0){
			var n = c.readBuffer(buf, ..math.min(left, 65536));
			if(!n) break;
			if(!response.writeBuffer(buf, n)) break;   // 返回 false = 客户端已断
			left = left - n;
		}
	}
	else{
		// 无 Content-Length（chunked 或 EOF 分帧）：搬到对端关闭为止
		while(true){
			var n = c.readBuffer(buf, 65536);
			if(!n) break;
			if(!response.writeBuffer(buf, n)) break;
		}
	}

	c.close();
	response.close();                                  // 别包 try：它靠抛 error(null) 解栈
};
```

### 13.5 什么时候不要这么干

出现下面任意一条，就别在这个库上叠转发了，把这一段前置给一个真正的代理：

- 需要 WebSocket、SSE 多路、chunked 上传；
- 并发超过个位数（2 个 worker 是硬顶）；
- 需要 keep-alive、连接池、重试、熔断；
- 需要精确透传响应头（多 `Set-Cookie`、`Content-Encoding`、`Vary`）；
- 只是想「一个端口分流」——这本来就是 **nginx / 本仓库 `httpproxy`** 的活，
  在前面加一层比在应用里改十行更省事，而且不动老代码。

一句话：**`simpleHttpServer` 是「管道式」的网页服务端，不是代理服务器**。
它的 `app` 钩子可以用来做「一次性单向 HTTP 转发」，但不能把它变成网关。

## 14. 服务端渲染页面里的前端过滤（内联 JS 的三条纪律）

给自写的目录列表 / 数据列表加「输入关键字即时过滤」时，最省事的形态是**一次渲染完整列表 +
内联 JS 过滤**（无后端接口、无 XHR、刷新即恢复）。aardio 里拼这段 HTML 有三条硬纪律：

**① 内联 JS 里一个反斜杠都不要写。** aardio 的双引号串和单引号串都**不处理** `\` 转义
（`"\r\n"` 是 4 个字符，`'\'` 会把后面的引号吃掉导致整段编译失败，见 `language-pitfalls.md` §9）。
所以不要用 `replace(/[.*+?^${}()|[\]\\]/g,'\\$&')` 这类正则转义，也不要写 `\n` 拼接；
改用 `indexOf` 做子串匹配、`split(' ')` 做多关键字 AND：

```aardio
'<script>(function(){var q=document.getElementById("q"),rows=[].slice.call(document.querySelectorAll("tbody tr"));'
++ 'function apply(){var ks=q.value.trim().toLowerCase().split(" ").filter(function(s){return s.length>0;});'
++ 'rows.forEach(function(r){var n=r.getAttribute("data-name")||"";'
++ 'var ok=ks.every(function(k){return n.indexOf(k)>=0;});r.style.display=ok?"":"none";});}'
++ 'q.addEventListener("input",apply);apply();})();</script>'
```

**② 匹配字段放在 `data-*` 属性里，不要从显示文本反推。** 显示文本里可能有实体（`&amp;`）、
空格、中文后缀截断；给每行同时输出 `data-name="<小写文件名><目录再加/>"`，属性值一律
`string.html.escape`。要按类型/大小筛，就再加 `data-kind` / `data-size`，JS 侧同一套 `every()`。

**③ 结构性行要单独标出来。** 「上级目录」这类固定行给 `data-up`，有搜索词时隐藏、清空时恢复，
不然过滤后它夹在结果里很突兀；空目录干脆不渲染搜索框。

按键与状态文案：`/` 或 `Ctrl+F` 聚焦（`preventDefault` 掉浏览器自带的查找）、`Esc` 清空、
计数写 `匹配 3 / 28 项`，无命中给一行「没有匹配项」占位。

**验证必须真派发 `input` 事件**（`tools/ui_search.js` + headless Edge + CDP）：

```js
// Runtime.evaluate 里：只改 value 不会触发 listener，必须补一次事件
const q = document.getElementById('q');
q.value = 'log';
q.dispatchEvent(new Event('input', { bubbles: true }));
```

断言：初始全部可见 → 过滤后命中行数正确 → 多关键字是 AND（不是 OR）→ 计数文案 →
无命中时全部隐藏 → 清空后恢复 → 子目录页的上级目录行被隐藏。

## 15. simpleHttpServer 的两个内存/阻塞陷阱（都要改库才能躲）

官方 `wsock/tcp/simpleHttpServer.aardio` 在「把请求交给你的回调」之前就做了两件事，业务层拦不住：

### 15.1 POST 会被无条件整读进内存（峰值 ≈ 2 × Content-Length）

`:707-712` 在调用 app 之前：

```aardio
if (environ.REQUEST_METHOD == "POST") {
    if ( environ.CONTENT_TYPE && ..string.find(environ.CONTENT_TYPE,"@@application/x-www-form-urlencoded") ) {
        var postData = request.postData();      // ← 这里
        if(postData) request.post = ..inet.url.splitParameters(postData,'\&');
    }
}
```

`postData()` → `socketClient.read(contentLength)` → `client.readAlloc(len)` 里 `realloc(len)` 按**声明长度**
建缓冲，读完再 `raw.tostring(p,1,size)` **复制一份**。所以峰值是 body 的 2 倍：实测 300 MB 的
form POST 让 32 位进程 Peak 从 53 MB 冲到 **640 MB**，断开后才回落到 41 MB。

更阴的是"声明很大但慢慢发"：只发 100 B、声明 300 MB 时，内存几乎不涨（`realloc` 只占地址空间不提交），
但**连接会把一个工作线程钉死**，直到客户端发完或断开才进回调 —— 这也是一条慢速 DoS。

**修法（本项目做法）**：给自动读取加长度上限，小表单行为完全不变：

```aardio
if( request.contentLength && request.contentLength <= 1048576 ){
    var postData = request.postData();
    if(postData) request.post = ..inet.url.splitParameters(postData,'\&');
}
```

大 body 想读的业务自己调 `request.postData()`（按需，谁读谁负责）。

### 15.2 同名用户库副本会被标准库遮住 → 只能改名

想改上面那行，就得有一份自己的 `simpleHttpServer.aardio`。**但放在 `lib/wsock/tcp/simpleHttpServer.aardio`
是不生效的**：官方文档 `library-guide/import.md` 明确 import 顺序是
**内置库 → 公共库（标准库）→ 用户库**，同名用户库永远被遮。

实测证据：把副本放进去、加 `setTimeouts(30000,30000)` 并重新发布，慢连接仍然 45 秒不断、300 MB POST
仍然 +600 MB —— 改动一行都没执行。换成 `lib/fileserver/httpsrv.aardio`（`namespace fileserver; class httpsrv`，
`mainThread` 段改 `namespace httpsrv`），由业务代码显式 `import fileserver.httpsrv` 之后才生效。

改名的注意点：
- 文件里所有 `wsock.tcp.simpleHttpServer` 自引用都要跟着改（含 `mainThread.start` 里的
  `import wsock.tcp.simpleHttpServer` 与 `wsock.tcp.simpleHttpServer(...)`，否则 mainThread 启动的还是官方无补丁版）；
- 末尾 `namespace server{...}` 那段若存在，改成 `namespace <父命名空间>.server`，别去覆盖标准库的同名表；
- 文件头写清「官方版本路径 + 行数 + 只改了哪几处 + 带 ★ 标记」，升级时覆盖回来再重新落改动
  （`grep "★副本改动"` 就是完整 diff）。

### 15.3 设了发送超时，就必须检查 `writeBuffer` 的第二个返回值

`client.writeBuffer(str,len)` 在 socket 非阻塞或 `SO_SNDTIMEO` 超时（10035 = WSAEWOULDBLOCK）时，
会把这块数据 **`raw.buffer(str)` 复制一份** 塞进 `owner.sendbuffer10035` 队列，然后返回 `true,10035`。
这个队列只由 `asyncClient`/`asyncServer` 的 onWrite 消费，**同步的 simpleHttpServer 没人消费**。

所以静态文件循环里只判第一个返回值是致命的：一旦超时，后面每一块都复制进队列，几 GB 文件就被整份
搬进内存（比不加超时还坏）。正确写法：

```aardio
var ok, pending = response.writeBuffer(buffer, got);
if(!ok) break;
if(pending == 10035) break;    // 排队中 = 客户端太慢，主动放弃这条响应
```

### 15.4 顺带：阻塞 socket + 每连接一线程 ⇒ `threadNum` 就是并发上限

`this.threadNum = 2`（默认）而 `simpleHttpServer` 不设任何收发超时，后果是**几个慢连接就能把服务堵死**：
实测 4 线程 + 4 条 1 KB/s 的下载，第 5 个正常请求 8 秒拿不到响应。合理配置是
`threadNum` 16~32 + 在 accept 后立刻 `socketClient.setTimeouts(30000, 30000)`（recv 超时顺带防 slowloris）。

### 15.5 目录页/大响应：别整页拼串，设条目上限

`string.join` 出来的整页字符串在 `response.write` 时会再被复制一份；几十万条目的目录光拼串就几百 MB。
正确形态是「页头 → 每 N 行一次 write → 页尾」，不设 `Content-Length`（框架固定 `Connection: close`，
客户端读到 EOF 即结束），并且**枚举时就设上限**（`fsys.enum` 回调里 `return false` 提前停），
尺寸/时间取 `findData`（`nFileSizeLow/High` + `ftLastWriteTime`），别对每个文件再 `CreateFile` 一次：
3 万条目目录实测 13.8 秒 → 0.22 秒，就是这一处 `sizeOf/mtimeOf` 的差别。

## 16. 条件请求（If-None-Match / If-Modified-Since）的正确口径

自己写 `sendFile` 时不要只做 ETag，`If-Modified-Since` 补上后整体是这样的：

```aardio
var inm = request.headers["if-none-match"];
if(type(inm) == "table") inm = ..string.join(inm, ",");   // 同名头多次 = 多值 table
var notModified = false;
if(inm !== null){                     //RFC 7232 §3.3：INM 存在就**不再看** IMS
    if(..string.trim(inm) == "*") notModified = true;
    else{
        var list = ..string.split(inm, ",");
        for(i=1;#list;1){             //★ 不能写 for v in list（拿到的是下标）
            var v = ..string.trim(list[i]);
            if(..string.startsWith(v,"W/")) v = ..string.right(v,#v-2);   //弱校验前缀
            if(v == etag){ notModified = true; break; }
        }
    }
}
else{
    var since = request.headers["if-modified-since"];
    if(since){
        var semi = ..string.find(since,";");                  //老客户端会跟 "; length=..."
        if(semi) since = ..string.left(since, semi-1);
        var tm = null; try{ tm = ..time.gmt(since); } catch(e){ }
        if(tm && mtime) notModified = ..math.floor(tonumber(mtime)) <= tonumber(tm);
    }
}
```

四条要点：

1. **优先级**：只要请求里有 `If-None-Match`（哪怕值不匹配），就必须忽略
   `If-Modified-Since`。反过来（先判时间再判 ETag）会让缓存语义反掉。
2. **文件时间要向下取整**：HTTP 日期只到秒，文件 mtime 带亚秒。直接 `mtime <= tm`
   会把"同一秒内"判成已修改，304 永远命中不到。
3. **非法日期要忽略**，不能因为解析失败就 304，也不能 500。
4. **304 也要带 `ETag` / `Last-Modified`**（它们在判条件之前就写进 headers，别在
   304 分支里清空）；响应体必须是空。

实机验收（curl）：

```
curl -I 得到 Last-Modified；带同一个日期再请求 → 304 size=0
日期改成 2000-01-01 → 200 且 body 完整
带一个错的 If-None-Match + 对的 If-Modified-Since → 200（证明优先级）
```
