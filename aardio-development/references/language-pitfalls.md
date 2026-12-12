# aardio 语言与运行时硬规则

以下每条都是实测踩出来的，违反后的**报错文本并列在条目里**，方便直接对照。
查证方法：`grep -rn "关键字" H:/Extra/aardio-202612/lib/`。

---

## 1. import 的三件套：文件、namespace、同名 class

`import dxgi.types;` 实际做三件事：找到 `lib/dxgi/types.aardio` → 执行它 → 要求它在
`dxgi` 命名空间下注册一个**与文件名同名的 class**（`class types`）。

```
lib/dxgi/types.aardio   →  必须有 class types{ ... }
lib/dxgi/cursor.aardio  →  必须有 class cursor{ ... }
```

缺少同名 class 的报错是：

```
namespace not found!
```

这个报错**不会**告诉你是哪个文件缺 class，所以新增模块时先照抄下面骨架：

```aardio
import raw.interface;          //本文件用到什么就 import 什么
namespace dxgi;                //← 平铺声明，分号结尾

dxRect = class{ INT left; INT top; INT right; INT bottom; }   //导出的结构体/常量
MY_CONST = 87;                                                 //导出的常量

class types{                    //← 与文件名同名，只为满足 import 规则
	ctor(){
		this.names = "DXGI 结构体声明";
	}
}
```

**索引文件 `_.aardio` 是例外**：它只写 import 列表 + `namespace dxgi;`，不需要 class。
实测 `import dxgi;` 能正常工作：

```aardio
//lib/dxgi/_.aardio
import dxgi.types;
import dxgi.cursor;
import dxgi.desktopDuplication;
namespace dxgi;
```

## 2. `namespace x{ ... }` 块会静默丢常量

错误写法（直觉上更"整齐"，实际会坏）：

```aardio
namespace dxgi{
	DXGI_FORMAT_B8G8R8A8_UNORM = 87;   //← 落到了 dxgi.dxgi 下
}
```

结果是 `dxgi.DXGI_FORMAT_B8G8R8A8_UNORM` 为 null，而且**不报错**，一路传到 API 调用才炸。
更糟的是：如果这个文件里连 class 都没有，额外还会报 `namespace not found!`。

正确写法：文件头部 `namespace dxgi;` 一行声明，之后所有导出成员**顶格**写。

## 3. `ctor` 必须是第一个成员，且不能调用同类方法

```aardio
class desktopDuplication{
	//✗ 这样写会直接语法/运行失败：ctor 不是第一个成员
	open = function(){ ... }
	ctor(){ ... }
}
```

即使 ctor 是第一个成员，`ctor` 执行时实例**还没有挂上类原型**，此时：

```aardio
ctor(){
	this.init();     //✗ this.init 是 null
}
```

因此约定：**所有需要被 ctor 调用的逻辑都写成文件级函数，第一个参数显式传 `me`。**

```aardio
namespace dxgi;

var _open, _pickOutput, _createDevice;   //← 前置声明，见第 4 条

_open = function(me){
	_pickOutput(me);
	_createDevice(me);
	return true;
}

class desktopDuplication{
	ctor(monitorIndex = 1, options){      //← 第一个成员
		this.monitorIndex = monitorIndex;
		this.$desktop = null;
		_open(this);                       //← 调文件级函数，不碰 this.方法
	}

	open = function(){                     //← ctor 之外的普通方法，可以随便写
		_close(this);
		return _open(this);
	}
}
```

好处：ctor 与普通方法共用同一套实现，改一处即可。

## 4. `var` 是编译期作用域，互调必须前置声明

aardio 在**编译期**解析 `var`：后面才 `var` 的名字，前面写好的函数体里看不见。
所以「A 调 B、B 又调 A」必须先在文件顶部占位：

```aardio
var _open, _grab, _close;   //先声明（此时是 null）

_open   = function(me){ ... _grab(me) ... }
_grab   = function(me){ ... }
_close  = function(me){ ... }
```

现象：函数里拿到 null，报 "attempt to call a nil value" 一类错误。

## 5. 字段前缀：`_` 只读，`$` 可写

aardio 的实例字段有命名约定：

- `_name`：ctor 外**只读**。在 `grab()` 里写 `this._count = 1` 会静默失败或报错；
- `$name`：普通可写字段，用来放内部状态（COM 指针、缓冲区、计数器）。

```aardio
ctor(){
	this.closed = false;
	this.$dupl = null;        //内部状态：可写
}
grab = function(){
	this.$dupl = something;   //✓
}
```

## 6. 类方法里访问全局要加 `..`

类方法体内的裸名字优先在 `self` 上解析。所以在 `class` 里写：

```aardio
start = function(){
	var bus = dxgi.frameStream.openBus();   //✗ 去 self.dxgi 找，null
	var bus = ..dxgi.frameStream.openBus(); //✓
	var n = raw.sizeof(desc);               //✗
	var n = ..raw.sizeof(desc);             //✓
}
```

文件级函数（不在 class 内）同样建议统一加 `..`，养成习惯就不会漏。
但注意：`import` 进来的**本命名空间成员**（同文件里声明的 `dxRect` 等）不加前缀也可见。

## 7. 异常与循环控制

- **没有 `finally`**。清理逻辑要么写在 `catch` 里，要么用「先置标志再统一收尾」的写法。
- **`try{ ... return x ... }` 里的 `return` 不会返回外层函数**。`try` 是独立作用域，
  `return` 只结束 try 块本身；外层函数继续往下走，最后「什么都没返回」。
  这一点在**回调里尤其致命**：`proxykit.core` 把 handler 的返回值当作成功标志，
  于是每条连接都多记一次 error，但日志里看不到任何异常。

```aardio
serve = function(sock){
	try{
		while(true){
			if(ioStopping()) return true;   //✗ 只是结束 try 块，函数继续往下
		}
	}
	catch(e){ ... }
	return true;
};
```

```aardio
serve = function(sock){
	var done = false, errMsg = null;
	try{
		while(!done){
			if(ioStopping()){ done = true; continue; }   //✓ 标志位收尾
		}
	}
	catch(e){ errMsg = tostring(e); }
	return errMsg === null, errMsg;                       //✓ return 只写在 try 外面
};
```

排查特征：**函数「什么都没返回」，但没有任何异常日志**；或者回调里所有 `break`
都变成了「继续跑」。先数一下 `return` 是不是写在 try 里。

- `continue` / `break` **不能出现在 `catch` 块内**，会报语法错误。改成 if 反向判断：

```aardio
for(i=1;#list;1){
	try{
		handle(list[i]);
	}
	catch(e){
		if(..string.find(tostring(e), "timeout")){
			//跳过这一项：不做任何事，自然进入下一轮
		}
		else{
			error(e, 2);
		}
	}
}
```

- 抛错：`error("DESKTOP_LOST", 2)`；判断：`catch(e){ if(tostring(e) == "DESKTOP_LOST") ... }`。
  **自定义错误用字符串常量最稳**，比错误对象好判断。

## 8. 真值判断：空字符串是真

```aardio
if(""){ }        //← 成立！空串是真值
```

判断"有无内容"必须显式比较长度：

```aardio
if(#s > 0){ }
if(s != null and #s > 0){ }
```

同理，函数返回 `null` 与返回 `""` 是两种情况，别混用。

**并且这一条直接决定了 `:` 和 `?:` 的行为**——见第 18 条，那个坑会静默改掉你的数据。

## 9. 字符串与模式匹配（这里最容易凭其他语言的经验写错）

| 调用 | 返回 |
| --- | --- |
| `string.find(s, pat)` | **起始位置、结束位置**（找不到返回 null） |
| `string.match(s, pat)` | **匹配到的字符串**；有捕获组时返回各组内容（不是位置！） |
| `string.gmatch(s, pat)` | 迭代器，逐个给出匹配 |
| `#s` | 字节长度 |
| `s ++ t` | 连接（不是 `+`） |
| `string.replace(s, pat, rep)` | **两个值：新串, 替换次数**（不改原串；实测 `v1,v2 = replace('a\nb\nc','\n','|')` → `"a|b|c" , 2`） |
| `string.split(s, sep)` | 表 |
| `string.indexOf(s, sub)` | 子串首位置（纯文本查找，不是模式） |

**陷阱一：`string.match` 返回的是内容，不是位置。**

```aardio
var r = ..string.match("127.0.0.1:8090", "\d+");   // r == "127"
var a, b = ..string.match("abc123", "([a-z]+)(\d+)");  // a=="abc", b=="123"
```

**陷阱二：模式串不是纯文本，`.` `:` `$` `^` `(` `[` 都有含义。**

- `.` = 任意单字节字符；`:` = **任意多字节字符（中文）**；
- `\d` 数字、`\s` 空白、`\w` 字母数字、`\a` 字母、`\p` 标点；
- `()` = 捕获组（每多一组，多一个返回值）；`<>` = 非捕获组（可加量词，可嵌套）；
- `^` / `$` = 首/尾锚点；`p+` `p*` `p{2,3}` = 量词。

所以匹配冒号必须按字面量处理。实测 `string.match("127.0.0.1:8090", "(\d+):(\d+)$")` 返回 null ——
因为 `:` 在这里表示「多字节字符」，而不是冒号。官方文档给了「模式串前加 `@` 禁用模式语法」
（`@` 表示原样二进制匹配、`@@` 原样文本匹配、`<@...@>` 局部禁用）这类写法，
但拆 `ip:port` 这种活最稳的还是纯文本函数：

```aardio
var sep = ..string.indexOf(addr, ":");          //纯文本查找，不受模式语法影响
var ip   = ..string.trim(..string.left(addr, sep - 1));
var port = ..string.trim(..string.right(addr, -sep - 1));
```

**陷阱三：要纯文本查找就用 `string.indexOf`，不要硬写模式串。**
解析 `ip:port`、`a=b`、`key=value` 这类配置，`indexOf` + `left/right` 比模式串稳得多。

**陷阱四：`string.replace` 的第二个返回值会「漏」进容器和函数返回值。**

它返回 `(新串, 替换次数)`。`var s = string.replace(...)` 只取第一个，看起来完全正常，
所以问题只在下面两种写法里突然冒出来：

```aardio
//✗ push 会收到两个值：表里多出一个数字元素
table.push(buf, ..string.replace(text,'\n',' '));

//✗ return 会把两个值都带出去，调用方 table.push 时同样多塞一个数字
var flatten = function(t){ return ..string.replace(t,'\n',' '); };
```

现象极其隐蔽：本项目日志缓冲里每行后面多一个 `0`（那正是「无匹配，替换 0 次」），
读侧按行补差时全错位。**一律先赋局部变量，只 return 那个字符串**。
根因是 aardio 的多值返回会一路透传，`table.push(t, f())` / `return f()` 都不截断；
凡是「返回多个值」的内置函数（`string.match` 的捕获组同理）都要留意。

**陷阱四：双引号字符串不解释转义 —— `"\r\n"` 是 4 个字符，不是换行。**

```aardio
#"abc"          //3
#"\r\n"         //4 ← 反斜杠、r、反斜杠、n
#'\r\n'         //2 ← 单引号才解释转义，这才是真正的 CRLF
```

双引号只把 `\"` 和 `\\` 当作转义，其它反斜杠一律保留字面量；**单引号字符串才解释
`\r \n \t \x..` 全套**。所以：

- 拼 HTTP 报文、协议帧、要写文件的文本 → **一律用单引号定义 CRLF 常量**：

```aardio
var CRLF = '\r\n';                 //✓ 2 字节
var head = "HTTP/1.1 200 OK" ++ CRLF ++ "Server: x" ++ CRLF ++ CRLF;
```

- 反过来，**模式串**（`string.find` / `match` / `replace` 的第 2 个参数）用双引号写
  `"\r\n"` 反而是对的，因为那里 `\r\n` 是模式语法、由正则引擎解释。

最隐蔽的后果是**比较永远不成立**：`string.right(head,4) == "\r\n\r\n"` 恒为 false
（右边是 8 个字符），于是断言全红、解析全错，而打印出来肉眼看是「一样的」。
排查方法：`tostring(#s)` 打长度，不要打内容。

**陷阱五：`string.split` 对含转义/模式的 separator 不可靠。**

```aardio
string.split("a\r\nb\r\nc\r\n", "\r\n")    //实测切成 12 段（把 \ r \ n 四个字符都当分隔符）
string.split("a\r\nb", '\r\n')              //实测一段都切不开
```

`string.split` 内部把 separator 当**模式串**处理，遇到 `\r\n` 这种既不是纯文本
也不是合法单模式的东西，行为就没法预期。要按固定字节切分，自己写：

```aardio
// 只用 indexOf，不受模式语法影响
var splitBy = function(s,sep){
	var out = [], start = 1, len = #s, n = #sep;
	while(start <= len){
		var pos = ..string.indexOf(..string.slice(s,start,len), sep);
		if(!pos){ ..table.push(out, ..string.slice(s,start,len)); break; }
		..table.push(out, ..string.slice(s,start,start+pos-2));
		start = start + pos - 1 + n;
	}
	return out;
};
```

同理 `string.splitEx(s, "\r\n")` 在拆 HTTP 头时也会出其不意——要么传真正的
两字节 CRLF，要么用自己的 `splitBy`。

路径拼接用 `io.joinpath` 或统一正斜杠 `/`：aardio 的 `io.*` 都吃 `/`。

## 10. 32 位宿主带来的连锁影响

aardio 桌面版进程是 32 位：

- `ptr` / `pointer` / `ADDR` = 4 字节，`long` = 4 字节；
- Windows 结构体按 **x86** 计算（`DXGI_OUTPUT_DESC` 是 92 不是 96）；
- COM vtable 槽位是 4 字节指针；
- 单帧大图编码（1080p JPEG）耗时 10~30ms，帧率上限约 30fps；
- 一旦某天用 64 位宿主编译，所有结构体尺寸整体变化 → 必须靠 `types.check()` 自检兜住。

## 11. 线程函数不能有闭包

`thread(...)` 传进去的函数是**按源码在新线程重新编译**的，只保留参数和自己 import 的模块：

```aardio
var prefix = "abc";
thread(
	function(){
		print(prefix);          //✗ 新线程里 prefix 是 null
		import dxgi.frameStream;  //✓ 只靠 import
	}
)
```

推论：
- 线程函数要用的数据全部走**参数**或 `thread.table` 总线；
- 线程函数体里重新 `import` 一遍需要的东西（顶层 import 不会自动带过去）；
- GUI 对象（`winform`）**不能**在线程里直接操作，要用 `winform.postMessage` / 回调丢回界面线程；
- 传给 `simpleHttpServer` 的 `app` 函数同理，必须自包含。

## 12. 时间、睡眠、位运算

```aardio
var t0 = ..time.tick();                    //毫秒计时（相对），适合算 fps/耗时
var now = ..time().format("%H:%M:%S");     //格式化当前时间
..sleep(8);                                //毫秒
var hex = ..string.format("%08X", hr >>> 0);  //HRESULT 是负数，>>> 0 转无符号再格式化
```

`>>>` 是无符号右移，常用来把负的 HRESULT 变回 0x887A0027 这种形态打印。

**位运算符只有一套，别按 C/JS 的直觉填：**

```aardio
a & b      //按位与
a | b      //按位或
a ^ b      //按位异或  ← 不是 ~
~a         //按位取反（一元）
a << n     //左移
a >> n     //算术右移
a >>> n    //无符号右移（HRESULT 变回 0x887A0027 用它）
```

所以 WebSocket 掩码、CRC、flags 位标志统一写 `b ^ mask`。
`math` 命名空间下**没有** `xor/band/bor`（`math.xor` 是 nil），
`bit32` 库也不存在——不要 `try` 着找，直接用运算符。

`::` 前缀的保留常量名（`::Kernel32`、`::User32`）**首字母必须大写**，
写成 `::kernel32` 会被当成普通标识符而报 not found。

## 13. 库路径解析顺序

`import dxgi.types` 依次在：当前工程 `lib\` → IDE 安装目录 `lib\` → 用户库目录 中查找。
所以调试期把库放在工程 `lib/` 下即可，不需要安装。也正因为如此，
**同名库（比如工程里的 `lib/win/`）会遮蔽官方库**，遇到"官方函数行为不对"先确认没被遮蔽。

## 14. 命名冲突黑名单

以下名字是 aardio 内置类型/常量，不能直接用作自己的 class 名或全局变量名：

`POINT`、`RECT`、`SIZE`、`STRING`、`INT`、`WORD`、`BYTE`、`ADDR`、`BOOL`、`time`、`string`、`table`、`math`、`io`、`raw`、`win`、`thread`、`process`。

报错形如：

```
Can't modify the constant : 'POINT'
```

修法：加业务前缀（`dxPoint`、`dxRect`），或直接用内联匿名 `struct` 规避。

**另有一批是「保留字」，连当局部变量都不行**（报错完全不提"保留字"）：

```aardio
var self = io.fullpath("/test/x.aardio");   //✗ {Expected}:'<name>'  {Near}:'self'
var selfPath = io.fullpath("/test/x.aardio");   //✓
```

实测于 aardio v46.46.6：`self` 会报 `{Error}:`（空）+ `{Expected}:'<name>'` + `{Near}:'self'`。
同类可用的替代名：`me`、`selfPath`、`thisCtrl`。`this` 在方法体里是隐式参数，也别当变量名用。

## 15. 类还没声明就挂静态成员 / 实例方法与静态同名（会崩进程）

aardio 的「静态成员」本质上就是**往类表上赋值**，所以有两件事必须按顺序、按名字小心处理。

**坑一：类还没建立就赋值**

```aardio
namespace dxgi;
liveStream.requestKeyframe = function(){ ... };   // ← 此时 class liveStream 还不存在
class liveStream{ ... }
```

报错：

```
{Attempt to}: _set table
{Kind}: self(namespace)
{Name}: 'liveStream'
{Type}: null
```

顺序必须是：`class X{ ... }` → 然后才可以 `X.静态 = function`。

**坑二：静态成员与实例方法同名 → 自我递归 → 进程无提示消失**

```aardio
class liveStream{
	stats = function(){
		return ..dxgi.liveStream.stats();   // 想调"静态版"
	}
}
liveStream.stats = function(){ ... };       // 静态赋值把上面的实例方法覆盖掉了
```

`live.stats()` 实际执行的是后面那个静态函数；静态函数体里再调 `..dxgi.liveStream.stats()`
就是调自己 → 无限递归 → 栈溢出。**症状特别迷惑：脚本连第一行日志都没写，IDE 进程直接消失，
没有任何错误框。** 第一次遇到很容易误判成"环境问题"或"驱动崩溃"。

规则与诊断：

- 实例方法和静态成员**用不同名字**（`getStats()` / `stats()`、`instanceBus()` / `latest()`）；
- 「日志一行都没写 + 进程消失」这个组合，先怀疑爆栈/递归，再看其它；
- 想确认可以用二分法：注释掉可疑的函数体，看进程是否还活着。

## 16. `sleep` 不处理窗口消息，`win.delay` / `thread.delay` 才处理

这条看起来像常识，但它是「界面莫名卡死」和「异步服务端整个停摆」的同一个根因。

实测方法（5 行）：界面线程里挂一个 50ms 定时器，然后分别延时 1 秒，数定时器走了几次。

```aardio
winform.setInterval(function(){ ticks = ticks + 1; }, 50);
..sleep(1000);                 // ticks 不变（0 次）
..win.delay(1000);             // ticks 涨 17 次
..thread.delay(1000);          // ticks 涨 16 次
```

`thread.delay` 是**按线程类型自动分流**的版本：界面线程（导入过 win / win.ui）里执行
`win.delay`，普通工作线程里退化成 `sleep`。所以「一份代码要同时能跑在 UI 线程和工作线程」
时，等待一律写 `..thread.delay(ms)`，不要写 `..sleep(ms)`。

推论：任何「轮询等状态变化」的循环（等帧、等任务、等 flag），如果可能被 UI 线程执行，
就必须用 `thread.delay`；只有确定在工作线程里才可以用 `sleep`。

## 17. `error(null)` 是"安静地终止当前协程"，但 `catch` 能捕到

aardio 标准库常用 `error(null)` 从深层逻辑里直接解栈（例如 HTTP 框架的 `response.close()`：
关闭响应后抛 `error(null)` 结束这个请求的 fiber）。它没有消息文本：

```aardio
try{ ..error(null); } catch(e){ tostring(e) }   // -> "null"
```

所以 handler 里 `catch` 到的错误是 `null` 时，不要以为是"没错误"，
它往往意味着"框架已经把这个响应关掉了"。这时**不能再写响应体**，只能退出：

```aardio
catch(e){
	if(!response._headersWritten) response.errorStatus(500, tostring(e));
	//否则什么都不做，让框架收尾
}
```

## 18. `a : b` 是「按真值取默认」，会吃掉 `false` / `0`；它还会污染 `?:`

**这是最危险的一条：不报错、不抛异常，数据被静默替换。**

`a : b` 不是空值合并（null coalescing），而是「a 为假值就取 b」。而 aardio 的假值包括
`false` 和 `0`（空串反而是真）。实测（逐条打印过）：

| 表达式 | 结果 |
| --- | --- |
| `(false) : true` | **`true`** |
| `(false) : false` | `false` |
| `(0) : 25` | **`25`** |
| `(0.0) : 25` | **`25`** |
| `(null) : 7` | `7` |
| `("") : "DEFAULT"` | `""`（空串是真，不替换） |
| `(1) : 25` | `1` |

后果一：**三元表达式在真分支为假值时退化成假分支**。

```aardio
var KIND_KEYFRAME = 0;
var KIND_PATCH    = 1;
var kind = isKey ? KIND_KEYFRAME : KIND_PATCH;
// 实测 kind == 1（！）—— true ? 0 : 1 的结果是 1
```

真实事故：推流库里写 `(frame.keyframe ? FS_KIND_KEYFRAME : FS_KIND_PATCH)`，
关键帧常量正好是 `0`，于是**每一张关键帧都被标成补丁**发出去。接收端永远等不到
「先清画布」的指令，画面拼成一团，而服务端日志一切正常、字节数也对。

后果二：任何 `bus.get(k) : 默认值` 的写法都会把显式传入的 `0`/`false` 换成默认值：

```aardio
// 用户传 { targetFps = 0 } 表示「不节流」，结果被悄悄换成默认 25
init[k] = (this.options[k] !== null) ? this.options[k] : v;   // ✗ 0 会走 else
init[k] = bus.get("opt." .. k) : 25;                          // ✗ 同样是 0 → 25
```

**写法约定（本技能包统一口径）：**

```aardio
// ✓ 三元：真分支永远不要放 0 / false / null
var kind = FS_KIND_PATCH;
if(frame.keyframe){ kind = FS_KIND_KEYFRAME; }

// ✓ 取默认：显式判 null
if(v === null or v === undefined){ v = default } else { out[k] = v; }

// ✓ 只想「空就换默认」，明确知道 0 也算空时，才用 :
var ms = opt.timeoutMs : 3000;

// ✓ UI 状态开关（checked / disabled）同样别写 x ? 0 : 1，统一走一个转换函数
var b2i = function(b){ if(b) return 1; return 0; }
tab.checked = b2i(idx == 1);      //✗ 写成 idx==1 ? 1 : 0 好像没事，反过来 idx==1 ? 0 : 1 恒为 1
btnStop.disabled = b2i(!running); //✗ 写成 running ? 0 : 1 → 恒为 1，按钮永远灰着
```

已踩过的两个症状，都出自同一个 `? 0 : 1`：**分页/页签按钮两个同时高亮**（另一个本该
`checked = 0`，实际拿到 1），**「停止」按钮在运行中始终不可点**。这类"界面状态不对"的
bug 不会报错，只能靠读回控件状态或采样截图发现（见 `references/verification.md`）。

排查特征：**日志/统计全对，但某一个字段的值恰好等于默认值**。
第一位怀疑对象就是这里；用 `tostring()` 打印前后值，或直接读出来比较。

**附带后果：`:` 在「函数实参」位置会被解析成具名参数，直接编译失败。**

```aardio
foo(a, b : c)          //✗ 语法错误：预期 ',' 或 ')'，靠近 ':'
foo(a, b, c ? 1 : 2)   //✓ 三元要写全，不能省成 a : b
```

这个错误的可怕之处是**没有任何输出**：脚本一个字都不写日志、不弹框、IDE 也不停在
出错行，表现和「文件没被运行」一模一样。所以只要遇到「日志文件是空的 / 建都没建」，
先检查最近改过的那一行里有没有孤立的 `:`，再怀疑运行链路。

测试代码里最容易犯，例如断言想写「失败时附上备选信息」：
`check("名字", cond, err : head)` —— 改成 `check("名字", cond, err ? err : head)` 或
先 `var info = err; if(info===null) info = head;` 再传。

## 19. `string.byte(str, i)` 返回「从 i 开始的全部字节」，不是第 i 个字节

它是个多返回值函数（本质是给 `for` 用的迭代式返回），只在「当单个值使用」时才碰巧正确。

```aardio
var s = "ABCDEFGHIJKL";
var a, b, c = ..string.byte(s, 3);    // a=67 'C', b=68 'D', c=69 'E'  ← 后面全给出来了
var x = ..string.byte(s, 3);          // x=67，只取第一个，看起来正常
```

两个致命副作用：

1. **大字符串直接栈溢出**。返回值个数 ≈ 剩余字节数，18 万字节的 JPEG 会报：

```
{Error}:stack overflow (string slice too long)
```

   实测临界点在 4~6 万字节之间（4 万 OK、6 万抛错）。
2. **一放进别的函数参数里就炸**。多返回值会被摊平成多个实参：

```aardio
..tostring(..string.byte(s, 3))       // -> tostring(67, 68, 69) -> base out of range
```

**安全写法：先 `sub` 出单个字节再取。**

```aardio
var head = ..string.sub(packet, 1, 12);                     //只切需要的头部
var kind = ..string.byte(..string.sub(head, 3, 3), 1);      //✓ 第 3 个字节
var mag  = ..string.hex(..string.left(packet, 4), " ");     //✓ 或者整段转 hex 再看
```

顺带两条相关实测：
- `string.hex(s, " ")` 每个字节前都带分隔符（首字节前也有一个空格），比较前先 `string.trim`；
- `s[[n]]` 取的是**字符**（可能多字节），取字节值必须走 `string.byte`。


---

## 20. `namespace` 里的常量，在「类内联方法体」里解析不到（拿到 null）

同一个名字，在**文件级函数**里能用，在 `class X{ m = function(){…} }` 的**方法体里**就是 `null`：

```
{Attempt to}:perform arithmetic on
{Kind}:self(namespace)
{Name}:'WA_BUF_SILENT'
{Type}:null
```

成因：文件级函数里的裸名是编译期 upvalue（能直接取到），而类方法体里的裸名走的是**动态全局查找**，
在 `namespace wasapi` 块内会落到 `self(namespace)` 上，跨文件定义的命名空间成员并不在那张表里。

```aardio
namespace wasapi;

var _open = function(me, opt){
	var flow = WA_FLOW_CAPTURE;        //✓ 文件级函数：裸名可用
};

class capture{
	read = function(){
		var f = ..wasapi.WA_BUF_SILENT;   //✓ 类方法体：必须写 ..（根命名空间）
	};
}
```

配套的三条同类规则（都在本库踩过）：

| 写法 | 结果 |
| --- | --- |
| `namespace wasapi;` 块内写 `wasapi.X` | `_get table {Name}:'wasapi' {Type}:null`（这个名字在块内是空的） |
| 块内直接写 `pcall(...)` / `sleep(...)` | `{Attempt to}:call {Name}:'pcall' {Type}:null` → 写 `..pcall(` |
| `var _open;` 之后又写 `var _open = function…` | 后者是**遮蔽**，ctor 里看到的还是 nil → `{Attempt to}:call {Name}:'_open' {Type}:null` |

## 21. `raw.loadDll()` 返回 cdata，不能挂字段

```aardio
var ole32 = ..raw.loadDll("ole32.dll");
ole32.CoTaskMemFree = ole32.api("CoTaskMemFree", "void(ptr p)");   //✗ 不支持此操作:_set table
```

DLL 句柄是 cdata，不是表。函数指针必须另存一个变量：

```aardio
var _ole32 = ..raw.loadDll("ole32.dll");
var _coTaskMemFree = _ole32.api("CoTaskMemFree", "void(ptr p)");    //✓
```

## 22. `_PKEY_NAME` 这种「下划线 + 全大写」会被当成常量语法

```aardio
var _PKEY_NAME = "{a45c254e-…},14";
```

编译期就报（不是运行期）：

```
文件: …\capture.aardio 错误行号:#123
预期:'<name>'
靠近:'_PKEY_NAME<constant>'
```

`_小写` 开头（`_cellPtr`、`_regStr`）完全没问题，**只有 `_` + 全大写**会被词法层当成常量。
命名统一用 `WA_` / `FS_` 之类的业务前缀即可。

## 23. 测试脚本自己也会踩 `a : b` 的坑（假失败）

```aardio
if((bus.get("running") : true) == false){ stopped = true; }   //✗ 永远不会成立
```

`running=false` 时 `(false : true)` 按真值取默认 → 得到 `true`，条件恒假。
表现是「库明明停了，测试一直判失败」，很容易误判成库的 bug（这次就是这样，白查了半天）。

```aardio
var rv = bus.get("running");
if(rv === false){ stopped = true; }        //✓ 先取值，再显式比较
```

## 24. 审计「读到的值是 null」时的固定顺序

这次 `WA_BUF_SILENT` 为 null，先后排除了「线程环境」「import 顺序」「常量没定义」三种猜测，
最后才定位到「类方法体内的名字解析」。顺序建议固定为：

1. 在**同一文件**的文件级函数里打印一次（能拿到 → 说明定义没问题）；
2. 在**类方法体内**打印一次（拿不到 → 就是 §20）；
3. 再怀疑线程：把同一段代码丢进 `thread.create(function(){ … })` 里跑一遍。
   注意线程函数**不能有闭包**（见 §11），所以里面只能 `import` + 用参数。

## 25. 日志文件是空的：按这个顺序查，别猜

「脚本一行日志都没写」有三种完全不同的原因，用下面的顺序能在 2 分钟内定位，
不要一上来就怀疑 import 或环境。

| 顺序 | 检查 | 判据 | 结论 |
| --- | --- | --- | --- |
| 1 | 日志文件**存在但为空**？ | `ls -la` 看 mtime 是否就是刚才 | 文件被创建过 → 脚本确实开始跑了，往后看 |
| 2 | 文件**根本没被创建**？ | 目录里没有这个文件 | 脚本没执行到第一行 `string.save` → 编译期错误 |
| 3 | 编译期错误最常见是什么 | 实参位置有孤立 `:`（§18 末尾）、`_` + 全大写常量名（§22）、`break` 在 catch 里（§7） | 改掉即可，IDE 不会停在出错行 |
| 4 | 进程还在，窗口没出来 | 用窗口枚举工具看有没有 `#32770` 弹框 | 未捕获异常被 IDE 弹成模态框，**把脚本线程整个卡死**，必须 PostMessage 关掉 |
| 5 | 进程直接消失 | 见 SKILL.md「脚本一行日志都没写，IDE 进程直接消失」 | 多半是爆栈（实例方法与静态成员同名） |

推论（写自检脚本时照做）：

- **第一条日志要在 import 之后立刻写**，并且带上能区分阶段的文本；
- 每个阶段再加一条（`import ok` / `funcs defined` / `before show`），
  这样「最后一条是哪句」就直接告诉你在哪一段断的；
- 整个 `main()` 用 `call(main,null)` 包起来，把 `tostring(err)` 写进同一个日志——
  否则错误只存在于那个会卡死线程的弹框里。

## 26. 子命名空间会让类名多一层（`namespace a.b;` + `class b` = `a.b.b`）

库文件的三件套是「`import` 列表里的名字 + `namespace` 声明 + 同名 `class`」。
**`namespace` 那一行写的是「父命名空间」，不是「这个类的全名」。**

```aardio
//lib/mycli/runner.aardio
import thread;
namespace mycli;          //✓ 父命名空间
class runner { ctor(hwnd){ ... } }
// → 对外是 mycli.runner
```

```aardio
//lib/mycli/runner.aardio
namespace mycli.runner;   //✗ 写成了全名
class runner { ... }
// → 实际变成 mycli.runner.runner
// → 外部 mycli.runner(hwnd) 变成「调用一张表」
```

现象：`Attempt to call: table`，且**报在调用点**（比如 `main.aardio:360`），
看起来像是「类构造失败」，实际是名字多了一层。

对照组最容易混的是**单文件库**（`lib/foo.aardio` 这种由 `import foo` 直接加载的）：
那种文件里 `namespace foo;` + `class foo` 正好等于 `foo`，是对的。
**凡是 `lib/<name>/<module>.aardio` 的子模块，`namespace` 一律只写 `<name>`。**

判断口诀：`namespace` 的值 + `class` 的值 = 你想让外部用的全名。

### 但「没有 class 的文件」是另一回事

上面那条**只对「文件里有同名 class」成立**。如果子模块用的是**平铺函数**（没有 class），
`namespace` 就必须写**完整路径**，否则这些函数根本没有落脚点：

```aardio
//lib/mycli/util.aardio —— 平铺写法（无 class）
namespace mycli.util;          //✓ 完整路径，appDir 就挂在 mycli.util 下
appDir = function(){ return ..io.fullpath("\") };
```

```aardio
//lib/mycli/runner.aardio —— class 写法
namespace mycli;               //✓ 父命名空间，class runner 补上最后一段
class runner { ctor(hwnd){ ... } }
```

两种写法都能被 `import mycli.util` / `import mycli.runner` 正确加载，
**区别只在「有没有 class 要补最后那一段」**：

| 文件内容 | `namespace` 写 | 结果 |
| --- | --- | --- |
| `appDir = function(){}`（无 class） | `mycli.util` | `mycli.util.appDir` ✓ |
| `class util {}` | `mycli` | `mycli.util` ✓ |
| `class util {}` | `mycli.util` | `mycli.util.util` ✗ |
| `appDir = function(){}`（无 class） | `mycli` | 函数挂在 `mycli` 下，`mycli.util.appDir` 是 null ✗ |

选型建议：**没有实例状态就用平铺函数**（少一层 `()`、不踩 ctor 的坑），
**需要保存 hwnd / 句柄 / 内部状态才用 class**。

## 27. 线程函数调不到文件级 `var`：而且它是静默 `null`

§11 说了「线程函数不能有闭包」。这里补一个更隐蔽的变体：**连同一文件里的文件级 `var` 也调不到**。

```aardio
var _fmtDuration = function(sec){ ... };     //文件级

_worker = function(a, b){                    //线程入口
	//...
	emit("用时 " ++ _fmtDuration(sec));      //✗ null → attempt to call null
}
```

为什么会这样：`thread.create()` 把函数**按源码重新编译**到新线程里，
新线程没有这个文件的编译期上下文，`var` 全是 `null`。
它不是编译错误，所以你写完、IDE 也不报错，直到运行到那一行才炸。

**真正致命的不是报错，是报在哪一段**：

| 出错位置 | 后果 |
| --- | --- |
| 主循环体里 | 主循环被 `try` 兜住，还能走到收尾 → 日志里有一条"异常中断"，能查 |
| **收尾段里** | 「发完成通知」这句永远执行不到 → **界面按钮永久卡死**，只能杀进程 |

所以两条规则一起用：

1. 线程里要用的工具函数，**定义在 `_worker` 函数体内部**（天然没有外部引用问题）；
2. 收尾段（统计 + `wcDone`）**单独再套一个 `try`**，并且把 `wcDone` 也 `try` 住。

```aardio
_worker = function(...){
	import thread.command;

	var dur = function(sec){ ... };          //① 体内定义

	try{ /* 主循环 */ }
	catch(e){ crashMsg = tostring(e) }

	var seconds = 0;
	try{ /* 统计并 emit 结论 */ }            //② 收尾独立 try
	catch(e){ if(crashMsg === null) crashMsg = tostring(e) }

	try{ ..thread.command.post(hwnd, "wcDone", {...}) }   //③ 一定发得出去
	catch(e){ }
}
```

再配一个界面侧的兜底定时器（1 秒轮询 `runner.running()`），三保险。

## 28. `string.split` 是「按字符集合拆」，而且不能直接 `for-in`

两个独立的陷阱，经常一起踩：

```aardio
//① 按字符集合拆，不是按整串拆
..string.split("a,b;c", ",;")          // → {"a","b","c"}     ✓ 看起来正常
..string.split("a<SEP>b", "<SEP>")     // → {"a","","","b",""} ✗ 按字符 < S E P > 全拆了

//如果要按整词拆：
..string.splitLiteral("a<SEP>b", "<SEP>")   // → {"a","b"}
```

```aardio
//② 返回值是表，但 for-in 会把它当迭代器调用
for(k, v in ..string.split(text, "\n")){ ... }
// → Attempt to call: table

//正确：先赋给局部变量，再用数值 for
var lines = ..string.split(text, "\n");
for(i=1; #lines; 1){ ... }
```

**但真正需要「按行拆」时，两个都别用**——`string.split(text, "\r\n")` 会把
每一个 `\r` 和每一个 `\n` 都当分隔符，连续空行被吞、行数对不上。
手写一个按行拆分更可靠。**关键是先归一化行尾再切**——如果在循环里逐个判断 `\r`，
"单独 `\r` 作行尾"这种情况会被漏掉（我第一版就是这样，自检里 `a\r\nb\nc\rd\r\n` 只切出 3 段）：

```aardio
splitLines = function(text){
	var out = {};
	if(!text) return out;
	text = tostring(text);

	//① 先把 CRLF 和单独的 CR 都变成 LF，后面只按 LF 切
	text = ..string.replaceLiteral(text, '\r\n', '\n');
	text = ..string.replaceLiteral(text, '\r', '\n');

	var start = 1;
	var len = #text;
	while(start <= len){
		var pos = ..string.indexOf(..string.slice(text,start,len), '\n');
		if(!pos){ ..table.push(out, ..string.slice(text,start,len)); break; }
		..table.push(out, ..string.slice(text,start,start + pos - 2));
		start = start + pos;
	}
	return out;
}
```

自检断言要覆盖三种行尾混用：

```aardio
var sl = splitLines('a\r\nb\nc\rd\r\n');   //★注意用单引号
check("三种行尾都吃", #sl == 4, #sl);
```

顺带一个高频"假失败"：**自检脚本自己用双引号写 `"a\r\nb"`**，那是 19 个字面字符、没有真实换行，
于是断言 a 全挂但程序本身没错。见到"逻辑明显正确却整片 FAIL"，先检查测试里的引号。

## 29. `::SendMessage` 的 `wParam` 不接受裸 number，整数要用 `::SendMessageInt`

```aardio
::SendMessage(hwnd, 0xC9/*_EM_LINEFROMCHAR*/, 12345, 0)
// → 'SendMessage' Bad argument @3
//    {Expected}:pointer  {Got}:number
```

`::SendMessage` 的形参按 `pointer` 声明；传纯整数要换 `::SendMessageInt`：

```aardio
::SendMessageInt(hwnd, 0xC9/*_EM_LINEFROMCHAR*/, cut, 0)
```

判断依据：**看官方库源码怎么写的**。`win/ui/ctrl/richedit.aardio` 里凡是传数值的
一律 `::SendMessageInt(hwnd, msg, wParam, lParam)`，凡是要传结构体的才用 `::User32.SendMessage`。

## 30. 包了 raw API 的库函数，可能返回「额外的一个结构体」

`richedit.getLength()` 看着像返回一个数字，实际上：

```aardio
//lib/win/ui/ctrl/richedit.aardio
getLength = function(raw){
	if(raw) return ::SendMessage(owner.hwnd, 0xE/*_WM_GETTEXTLENGTH*/);
	return ::User32.SendMessage(owner.hwnd, 0x45F/*_EM_GETTEXTLENGTHEX*/, {INT f = 0;UINT cp = 1200}, 0)
};
```

**aardio 的 raw API 会把传入的结构体参数连着返回值一起返回**，所以它返回 `(len, struct)` 两个值。
单看 `local n = f()` 没问题；一旦嵌套进别的调用就出事：

```aardio
tostring(winform.logBox.getLength())
// → 'tostring' Bad argument @2  {Expected}:number  {Got}:table
//   因为第二个返回值被当成 tostring 的第 2 个参数传了进去
```

规则：

- **任何「包了 raw API 的库函数」，调用后先赋值再使用**，别直接嵌套；
- 判断方法：打开库源码，看里面有没有 `{...}` 结构体实参——有就一定会多返回一个；
- 同类可疑函数：`getLength` / `getTextRange` / `getCharformat` 等一切带结构体的 getter。

## 31. 事件名按控件不同：combobox 是 `onSelChange`，`onSelChanged` 静默失效

控件的通知消息靠 `_commandFuncnames` 表映射成回调名，**名字写错不会报错，只是永远不触发**。
`combobox` 的映射（`lib/win/ui/ctrl/combobox.aardio:44`）：

```aardio
this._commandFuncnames = {
    [1/*_CBN_SELCHANGE*/]="onSelChange";
    [3/*_CBN_SETFOCUS*/] ="onFocusGot";
    [4/*_CBN_KILLFOCUS*/]="onFocusLost";
    [5/*_CBN_EDITCHANGE*/]="onEditChange";
}
```

只认 `onSelChange`。`onSelChanged` 是 **listview / treeview / explorer / grid** 才有的名字
（`listview.aardio:1324` 处才有 `onSelChange = onSelChanged` 的反向别名）。写成 `onSelChanged`
→ 赋值成功、代码看着"有处理"、点下拉毫无反应，靠 self-test 或 e2e 才会发现。

对照表（写之前先查 `_commandFuncnames` 与 `metaProperty` 里的别名）：

| 控件 | 选中/内容变化 | 失焦 | 说明 |
| --- | --- | --- | --- |
| `combobox` | `onSelChange` | `onFocusLost`（`onKillFocus` 是别名） | 无 `onSelChanged` |
| `listbox` | `onSelChange` | — | 同上 |
| `edit` | `onChange` | `onFocusLost`（`onKillFocus` 是别名） | — |
| `listview` | `onSelChanged` / `onItemChanged` / `onCheckedChanged` | — | 名字带 d |
| `treeview` | `onSelChanged` | — | 名字带 d |

自查命令：

```bash
grep -n "_commandFuncnames" -A6 <aardio>/lib/win/ui/ctrl/<控件>.aardio
grep -rn "onSelChanged" <aardio>/lib/win/ui/ctrl/metaProperty/_.aardio   # 有无别名
```

## 32. `EM_SETCUEBANNER` 可以用，但带指针的消息不能跨进程发

给文本框加"空时灰字提示"是有现成 API 的：`winform.edtExt.setCueBannerText("提示", false)`
（`lib/win/ui/ctrl/edit.aardio:159` → `SendMessage(hwnd, 0x1501, alwaysShow, s)`）。
第二个参数为真时始终显示，默认只在失焦且为空时显示——所以它天然适合「留空 = 全部文件」这类
默认语义。XP 不支持该消息但调用不报错。

反过来，**测试脚本从别的进程发带结构体/指针的消息会直接把目标进程打崩**：

```python
# ✗ 跨进程不可用：lParam 是本进程的指针，目标进程解引用就是 AV
user32.SendMessageW(logbox, 0x04DE, 0, ctypes.byref(POINT(0, 0)))   # EM_SETSCROLLPOS
```

只有被系统"编组"的消息（`WM_GETTEXT` / `WM_SETTEXT` / `CB_GETLBTEXT` 等）才跨进程安全；
纯数值参数的消息（`WM_VSCROLL` / `CB_SETCURSEL` / `WM_KEYDOWN`）也安全。

## 33. `fsys.dlg.save` 第 5 位是 `flag`，不是文件名 → `perform arithmetic on 'flag'`

`fsys.dlg.save` 的真实签名（`lib/fsys/dlg.aardio:141`）：

```aardio
save = function(filter, title, initialDir, hwndOwner, flag = 0, defFile){ ... }
//                                                    ↑ 第5位是数字常量     ↑ 第6位才是默认文件名
```

把默认文件名当第 5 位传进去（很自然，因为前 4 位刚好都能对上都想要的东西），会在
`ofn.flags = 0x80000 /*_OFN_EXPLORER*/ | flag`（:169）炸：

```
perform arithmetic on local 'flag' (string)
```

**正确写法是用包装好的 `saveOp`**——它固定带 `OFN_OVERWRITEPROMPT`，第 5 位就是默认文件名：

```aardio
var path = ..fsys.dlg.saveOp("日志文件|*.log;*.txt|所有文件|*.*|", "导出运行日志",
    logDir, winform.hwnd, defName);          //(filter,title,initialDir,hwndOwner,defFile)
if(!path) return;                            //用户取消 = null
```

两个连带问题：

- **`initialDir` 不存在时，系统会弹"文件名无效"**（不是 aardio 报错，是 shell 对话框拒绝该路径）。
  弹框前先 `ensureDir(dir)`；测试脚本也要先 `os.makedirs`，否则每次自动化都卡在这个提示框上；
- `save` 里对 `initialDir` / `hwndOwner` / `flag` / `defFile` 有一堆 **Deprecated 位置兼容判断**
  （:144-153，靠类型和 `hwnd` 键猜你的意图）。别利用它，按签名老实传，否则换个版本就翻车。

## 34. 窗口过程里的异常，aardio 只弹一次框，之后静默失效

`winform.xxx.wndproc` 里抛出的异常会被 aardio 转成 `RAW CALLBACK ERROR` 模态框。关键在于：
**同一个位置只弹一次**。第二次再走到同一条出错语句时既不弹框也不打印，功能就是"没反应"。

用户视角的报障因此长这样：

> "第一次点报错，忽略错误提示后再点一次，全选能用了，但导出按钮毫无反应。"

实际是：第一次点 → 抛错弹框；第二次点 → 同一处抛错但静默，而且**出错语句之前的副作用已经生效**
（`selectAll()` 在报错行之前，所以"看着正常"），之后的语句全被跳过（对话框永远弹不出来）。

两条纪律：

```aardio
//① 回调一律 try/catch，并把异常写进自己的日志（IDE 关闭后这是唯一线索）
try{ doWork(); }
catch(e){ try{ uiLog("err", tostring(e)); }catch(e2){} }

//② 别用"再点一次看看"来判断修好了没有 —— 要验的是那一次调用的完整结果（文件落盘/状态变化）
```

排查顺序：先看有没有 `RAW CALLBACK ERROR` 的历史截图/日志，再在可疑回调**第一行**写
`string.save(调试文件, "enter")`，看它到底有没有进去、停在哪一句。

## 35. `string.rep` 不存在；`string.repeat(n, s)` 的参数顺序是反的

其他语言都是 `rep(s, n)`，aardio 是**先次数后内容**，而且函数名是 `repeat`：

```aardio
var line = ..string.repeat(20, "-");      //✓ 20 个 "-"
var line = ..string.rep("-", 20);         //✗ rep 不存在 → 调 null
```

调用不存在的函数报的是 `Attempt to call: null`，**但如果在定时器/事件回调里，异常会被吞成
"这段功能整体没反应"**（同 §34 的"只弹一次"效应）。判断方法一样：在回调开头落一个心跳文件。

## 36. `::` 是内核/全局命名空间，界面函数取不到就是 `null`

`::SendMessage`、`::PtInRect`、`::GetClientRect` 能用，是因为 aardio 在 `::` 下额外声明了一层
user32/kernel32 的常用 API；**没被声明过的就是 null**，调用时报得莫名其妙：

```aardio
::SetFocus(box.hwnd);        //✗ call 'SetFocus' (type: null)   ← SetFocus 没在 :: 里
..win.setFocus(box.hwnd);    //✓ 界面层面用 win.* 封装
```

同类：`win.getFocus` 这类界面函数都有 `win.*` 封装，别假设 user32 全员都能从 `::` 里取到——
`::` 下只覆盖了被显式声明的那批。判断规律：**`win.*` 里有同名封装就用封装**，别硬套 `::`。

**`::` 只认「大写开头的全局常量名」，这条限制的报错完全看不出原因**：

```aardio
::win.getStyle(h);          //✗ 编译错误：
                            //  The first letter of the reserved constant name must be capitalized!
..win.getStyle(h);          //✓ 命名空间成员：裸名或 .. 前缀
```

即 `::` 后面那一段会被当**保留常量**解析，小写开头的标识符直接判语法错。
同一类报错还会在你写错 API 名时出现 —— 因为它先去词法层报错，不会告诉你"函数不存在"。

顺带记牢界面查询 API 的**真实名字**（写错也报上面那条，很容易误判成语法问题）：

| 想要 | 正确写法 | 不存在的写法 |
| --- | --- | --- |
| 窗口类名 | `win.getClass(hwnd)` → `"Button"` / `"Edit"` / `"AARDIO_FORM"` | ~~`win.getClassName`~~ |
| 窗口样式位 | `win.getStyle(hwnd)`（= `GetWindowLong(GWL_STYLE)`，可传掩码） | ~~`win.getStyleBits`~~ |
| 扩展样式位 | `win.getStyleEx(hwnd, 掩码)` | ~~`win.getExStyle`~~ |
| 窗口图标 | 没有封装，见 `gui-styling.md` §11.8 | — |

源码位置：`lib/win/_.aardio:61`（getStyle）/`:68`（getStyleEx）/`:151-153`（getClass）。
注意 `getStyle` 的第二个参数是**掩码**，`win.getStyle(h, 0xF)` 直接得到低 4 位。

延迟同理：`::Sleep(1200)` 是 null（`Sleep` 也没声明），要等用 `..win.delay(1200)`
（内部 `peekMessage`+`dispatch`，会泵消息）或 `..thread.delay(ms)`（纯睡，不泵消息）。
被 `try/catch` 包着的时候，这个 null 调用只会让"等待"变成"不等"，
表现为"探针跑得飞快但界面状态全是旧的"——很像控件没反应，其实是没等。

## 37. 事件回调的返回值：`null` 才等于「没处理」，`false` 是「已处理，别管了」

`win.ui` 的消息分发是这一行（`lib/win/ui/_.aardio:275`）：

```aardio
var result = proc(this,hwnd,message,wParam,lParam)
if( result !== null ) return result;      //← 只把 null 当"未处理"
return this._defWindowProc(hwnd,message,wParam,lParam);
```

所以**返回 `false` 会阻止系统默认处理**，而不是"返回 false 表示不做"。
两类回调的语义又刚好相反，坑就在这儿：

| 回调 | 想"放行/取消" | 想"拦截" |
| --- | --- | --- |
| `onClose` | `return true`（真的关） | `return false`（取消关闭，`_.aardio:773` 特判） |
| `onMinimize` | **不返回**（`null`，走默认最小化） | `return true`（取消最小化，改成隐藏到托盘） |

`onMinimize` 里写 `return false` 的实际表现：点标题栏最小化按钮**毫无反应**，
窗口既不最小化也不隐藏，日志里也没有任何异常——因为消息被当成"已处理"了。
同类风险：任何自己挂的 `wndproc[msg]` 处理函数，不想接管就别 `return` 任何值。

## 38. 控件的 `wndproc` 表：**4 个参数**、`this` 没绑定、表键必须归一化

想在控件默认过程之外接一条消息（典型：把 `BS_OWNERDRAW` 弄丢的 `BM_GETCHECK` 接回来），
写法是给控件挂一个「消息 ID → 函数」的表：

```aardio
ctrl.wndproc = {
	[0x00F0/*_BM_GETCHECK*/] = function(hwnd, message, wParam, lParam){
		if(STATE[_key(hwnd)].checked) return 1;
		return 0;
	};
}
```

下面三个坑**叠在一起**，症状全都长成「钩子好像没生效」：

### 38.1 处理器是 4 个参数，写成 5 个也不会报错

```aardio
function(ctrl, hwnd, message, wParam, lParam)   //✗ 多了 ctrl
function(hwnd, message, wParam, lParam)          //✓
```

多写一个参数**没有任何报错**，实参整体右移一位：形参 `hwnd` 里其实是 `message` 的值。
于是所有 `STATE[hwnd]` 查表落空、返回值全错。
表现极迷惑：**钩子确实被调用了**（在里面写日志文件有输出），但拿到的值全是错的。

判据：处理器里先落一行 `tostring(hwnd) ++ "," ++ tostring(message)`，
如果 `message` 不等于你挂钩的那条消息号，就是参数错位（右移了）。

> 窗体那边的 raw 字段是另一个名字：`win[["wndproc__"]]`（4 参），控件才是表式 `wndproc`。

### 38.2 `this` 在这条链里**没有绑定**

`win.ui.tracker` 里能用 `this`，是因为它 ctor 里写了 `this = ctrl`（一个闭包变量），
不是语言给的动态 `this`。照抄就会踩：

```aardio
[custom] = function(hwnd, msg, w, l){ this.redraw(); }    //✗ this 是 null → 抛异常，还被 §34 吞掉
[custom] = function(hwnd, msg, w, l){ ctrl.redraw(); }    //✓ 用外层闭包捕获的控件
```

### 38.3 表键要 `tonumber()` 归一化（`addr` ≠ 整数）

`ctrl.hwnd` 是 **`addr`（指针型）**，回调形参里的 `hwnd` 是**普通整数**，两者当表键**不相等**：

```aardio
var STATE = {};
STATE[ctrl.hwnd] = st;          //键是 addr
// 回调里 STATE[hwnd] === null  ← 明明同一个窗口
```

统一入口：

```aardio
_key = function(x){
	if(!x) return 0;
	if(type(x) == type.table && x.hwnd) x = x.hwnd;   //允许直接传控件对象
	var n = tonumber(x);
	if(n === null) return 0;
	return n;
};
```

### 38.4 排查顺序（别一上来怀疑机制）

1. 先在表里放一条**自定义消息**（如 `0x464`）返回 `42`，外部 `::SendMessageInt` 去问；
   拿到 42 → 机制是通的，问题在参数位置或表键类型（§38.1 / §38.3）。
2. 拿到 null → 表根本没挂上：控件对象是否被 `redraw()`/重建替换过；
   或赋值时写成了 `ctrl.wndproc[msg] = fn`（**这是在读一个不存在的表再写**，不会合并）。
3. 想「不接管」就别 `return` 任何值（`null` 才等于未处理，见 §37）。

### 38.5 为什么需要它：`BS_OWNERDRAW` 会弄丢 `BM_GETCHECK`/`BM_SETCHECK`

给 `BUTTON` 加 `BS_OWNERDRAW`（样式低 4 位 `0xB`）之后它**不再是 `BS_AUTOCHECKBOX`**，
系统不再维护勾选态：`BM_GETCHECK` 恒返回 0，`BM_SETCHECK` 无效，
连 aardio 自己的 `ctrl.checked` 也恒为 `false`。
要么用 §38 的表把这两条消息接回来，要么所有读写都走自己的 `theme.check/isChecked`。
完整做法与为什么不用 plus 控件，见 `gui-styling.md` §11.3。

## 39. `fsys.enum` 的回调里**不能再调 `fsys.findData`**

枚举目录时想让回调顺手取文件的属性，最自然的写法是把 `fullpath` 再喂给 `fsys.findData`：

```aardio
fsys.enum(dir,"*.*",function(dir,filename,fullpath,findData){
	var st = fsys.findData(fullpath);      //✗ 直接把这次枚举搞坏
	...
})
```

后果不是报错，而是 `findData` 内部又开了一次 `FindFirstFile`，把外层的枚举状态顶掉，
于是**回调拿到的 `findData` 字段全变 `null`**，报出来是
`{Name}:'dwFileAttributes' {Type}:null` —— 看起来像结构体声明问题，其实是枚举被破坏。

正确做法：**回调第 4 个参数就是已经填好的 `findData`**（`dwFileAttributes`、`ftLastWriteTime`、
`nFileSizeHigh/Low` 都在里面），直接用它，零额外系统调用：

```aardio
fsys.enum(dir,"*.*",function(dir,filename,fullpath,findData){
	if(!filename) return;
	var isDir = (findData.dwFileAttributes & 0x10/*_FILE_ATTRIBUTE_DIRECTORY*/) != 0;
	var size = findData.nFileSizeHigh * 0x100000000 + findData.nFileSizeLow;
	var ft = findData.ftLastWriteTime;
	...
})
```

顺带两条同一族的结论：

- 要"收满就停"就在回调里 `return false`（见 `http-threads.md` §15.5），别 `break`；
- 目录项的时间用 `findData.ftLastWriteTime` 时是 **UTC 的 FILETIME**，要本地时间得
  `FileTimeToLocalFileTime` 再 `FileTimeToSystemTime`（`fsys.fromFileTime` 只做后者，
  直接格式化会**差一个时区**，本项目实测差 8 小时）：

```aardio
var ftLocal = ..raw.buffer(8);
var tm = ::SYSTEMTIME();
if(::Kernel32.FileTimeToLocalFileTime(findData.ftLastWriteTime,ftLocal)
	&& ::Kernel32.FileTimeToSystemTime(ftLocal,tm)){
	var s = ..string.format("%04d-%02d-%02d %02d:%02d:%02d",tm.wYear,tm.wMonth,tm.wDay,tm.wHour,tm.wMinute,tm.wSecond);
}
```

## 40. 模块文件要写自己的**子命名空间**，而且这个错 `loadcode` 查不出来

`lib/a/b.aardio` 想被 `import a.b` 找到，文件里必须顶格写 **`namespace a.b;`**：

```aardio
//lib/renamer/dlg.aardio
namespace renamer.dlg;      //✓  写成 namespace renamer; 就找不到
```

写成父命名空间时的现象是运行期 `namespace not found!`，而**语法体检（`loadcode`）完全正常** ——
它只编译语法、不执行模块注册，所以"体检全绿 + 一跑就报"要优先怀疑命名空间/import 链，
而不是语法。

对照 `SKILL.md` 硬规则 1：**平铺函数**（文件里全是 `xxx = function(){}`）写 `namespace a.b;`；
**有 class** 时写 `namespace a;` + `class b`（类名会自动变成 `a.b`）。

## 41. 时间是 UTC 还是本地：`fsys.fromFileTime` / `lastModified` 都返回 **UTC 时间对象**

`fsys.fromFileTime` 的实现是 `time(,'!%Y/%m/%d %H:%M:%S')` + `FileTimeToSystemTime(ft)`。
FILETIME 本身就是 UTC，格式串首字符 `!` 又明确标了「这是 UTC」，所以拿到的是
**UTC 时间对象**，不是本地时间（官方库里那句注释容易让人误解）。

```aardio
var t = ..fsys.fromFileTime(findData.ftLastWriteTime);
t.format("%Y-%m-%d %H:%M")          //→ 15:15（UTC 墙钟，比北京时间早 8 小时）
t.local().format("%Y-%m-%d %H:%M")  //→ 23:15 ✅
```

`fsys.file.lastModified()` 同理：内部 `tm.write.toGmtTime()`，返回 format 为
`!%a, %d %b %Y %H:%M:%S GMT` 的 UTC 对象。**要显示给人看就 `.local()`；要写
HTTP 头就直接 `tostring(t)`**（它已经是 RFC1123 GMT，别再套 `time.gmt()`）。

`t.local()` 会原地改对象并返回自身（`t.local(true)` 才返回副本）；它靠格式串首字符
`!` 判断需不需要换算，重复调用是安全的。

## 42. time 对象是 **table**：塞进 `response.headers` 会静默丢头

`type(time())` == `"table"`，`#time()` == `0`。而 simpleHttpServer 写响应头是：

```aardio
for (k, v in owner.headers) {
    if( type(v) != 'table' ) owner.write(k, ": ", v, '\r\n');
    else for(i=1;#v) owner.write(k, ": ", v[i], '\r\n');   // 多值头（Set-Cookie）
}
```

所以 `response.headers["Last-Modified"] = ..time.gmt(mtime)` **一行都不会发出去**：
它进了「多值头」分支，而 `#time对象 == 0`，循环零次。响应里既没有这个头，也不报错。

同一类坑还有：`headers["Date"]`（官方库里用的是 `tostring(..time.gmt())`，是对的）。
**任何写进 headers 的时间都必须 `tostring()`**。

诊断手法：要断言「某个头存在」时，别只测业务语义，直接抓原始响应头看这一行在不在
（`http.afterSend` 里 `readHeader()` 无参），缺失的头在业务层完全没有异常迹象。

## 43. `for v in 表` 拿到的是**下标**，不是元素值

```aardio
var t = ..string.split("a,b,c", ",");
for v in t { /* v 是 1,2,3，不是 "a","b","c" */ }
```

aardio 的泛型 for 遇到 table 会按「数组下标」迭代（等价于 `for(i=1;#t;1)`），
所以 `for v in t` 里 `v` 全是数字。后面再拿它当字符串用（`string.trim(v)`、
`string.find(v, ...)`）就会抛错。

真实现场：写 HTTP 条件请求时用 `for v in ..string.split(inm, ",")` 逐个比对 ETag，
`string.trim(1)` 直接抛异常 → **每个带 If-None-Match 的请求都变成 500**，而
错误只在 `response.error` 的 `<pre>` 里，对外表现就是"某类请求突然全 500"。

正确写法二选一：

```aardio
for(i=1; #list; 1){ var v = ..string.trim(list[i]); ... }   // 显式下标（推荐）
for k,v in ..table.each(list) { ... }                        // 值迭代用 table.each
```

`for line in ..string.lines(text)` 那种能用，是因为 `string.lines` 返回的是**迭代器函数**，
不是 table —— 两者别混。

## 44. 批量文件操作：路径会在批内「自己过期」，两阶段改名必须**按深度分组**

这条是踩了两轮才定位的，两件事捆在一起：

**(1) 两阶段改名不能整批一把梭。** 常见做法是「先把本批全部源改成临时名，再逐个改成最终名」，
用来处理 `A→B、B→A` 互换和只改大小写。但如果同一批里既有某文件夹、又有它内部的文件：

```
阶段一：文件 f.txt → ~rn_1_tmp    （父目录还叫 leaf，正常）
阶段一：目录 leaf   → ~rn_2_tmp   （父目录本身改名）
阶段二：~rn_1_tmp → f2.txt        （父目录路径已失效 → 0x3 系统找不到指定的路径）
```

只按「深度降序」排**不够**，因为整个阶段一在阶段二之前就跑完了。正确做法是
**先按源路径深度分组，每组内部完整走完两阶段再动上一层**：

```aardio
var groups = 按深度降序切组(list,"src");
for(g=1;#groups;1){
    for(i=1;#groups[g];1){ 改临时名 }   // 只这一层
    for(i=1;#groups[g];1){ 改最终名 }
}
```

**(2) 记录下来的绝对路径会过期。** 计划阶段算出的 `dst = 目录 + 新名`，用的是**当时**的父目录。
父目录后来也改了名，子项的 `dst` 就指向一个不存在的目录。于是撤销、后续的「改时间」、
列表里显示的路径全部错位，报错还是那个 0x3。

两条硬要求：

- 动盘之后要用「旧目录 → 新目录」映射把路径**重新翻译成磁盘上的真实路径**，再落记录、再 `markRenamed`；
- 翻译是**最长前缀替换**，而且替换结果**还要再翻一次**（嵌套两级 `a→a2`、`a\b→a\b2` 时
  `a\b\x` 必须先到 `a\b2\x` 再到 `a2\b2\x`），同时要带 visited 集合防 `a↔b` 互换打转。

哪些记录是目录？别拿文件系统去试探（此刻可能已经被改过名），用「**这条路径是否出现在
别人的父目录链上**」来判断：把所有 op 的 `src` 逐级向上取父目录收集成集合，
集合里的就是目录。文件不可能成为别人的父目录，所以这个判据是干净的。

```aardio
//旧 -> 新（只收目录）
for each op: if(ok && dirKeys[lower(op.src)]) trans[lower(op.src)] = op.dst;
//翻译 + 落记录（记录第 1 列 = 改完后真实路径，第 2 列 = 撤销后应回到的路径）
op.finalPath = path.translate(trans, op.dst);
```

实例项目：`aardio-MultiRename` 的 `lib/renamer/path.aardio`（`dirKeySet` / `translate`）
与 `lib/renamer/exec.aardio`（`_groupByDepth` / `_applyMoves` / `_runRename`）。
自检里对应的用例叫「深→浅改名」「文件与文件夹改时间」「撤销时间」。
