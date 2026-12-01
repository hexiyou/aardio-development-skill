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

## 9. 字符串与模式匹配（这里最容易凭其他语言的经验写错）

| 调用 | 返回 |
| --- | --- |
| `string.find(s, pat)` | **起始位置、结束位置**（找不到返回 null） |
| `string.match(s, pat)` | **匹配到的字符串**；有捕获组时返回各组内容（不是位置！） |
| `string.gmatch(s, pat)` | 迭代器，逐个给出匹配 |
| `#s` | 字节长度 |
| `s ++ t` | 连接（不是 `+`） |
| `string.replace(s, pat, rep)` | 返回**被替换的次数**，同时原地改 s |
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
