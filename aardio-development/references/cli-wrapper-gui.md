# 给 CLI 工具套 GUI（aardio 套壳实战手册）

适用场景：手上已经有一个**命令行工具**（不限语言、32 或 64 位、有没有源码都行），
要给它加一层 Windows 图形界面——批量跑、选项持久化、实时看日志。

aardio 在这个场景的价值只有三条，但每条都很硬：

1. **产物小**：发布出来是几百 KB 的单 exe，不装运行时、不装 .NET/JRE；
2. **界面是原生 Win32**，不是网页套壳，启动快、DPI 正常；
3. **能直接 `CreateProcess` 任何位数的子进程**（见 §2），且管道读写是一等公民。

代价是**不能跨平台**、生态小、语言坑多（见 `language-pitfalls.md`）。
所以典型用法就是：**用 aardio 做"壳"，把真正的活交给那个 CLI**。
本文就是这套壳的标准做法——照着走能避开我踩过的全部坑。

> 参考实现：`aardio-WebClone-GUI`（[WebClone](https://github.com/hexiyou/WebClone) 的
> 批量克隆界面）。六件套库、跨线程攒批、日志双写、停止中断都在里面跑通了。

---

## 0. 先判断值不值得套

| 情况 | 该不该套 |
| --- | --- |
| 一条命令就搞定，参数固定 | **不套**。写个 .bat 更快，还省得维护 |
| 参数多（>5 个）、取值有范围、记不住 | 套。界面把"合法取值"变成控件的物理约束 |
| 要批量跑一批目标，中途要看进度/失败项 | **套，这是最典型的场景** |
| 目标用户是非技术同事 | 套。他们不会开 cmd，但会点按钮 |
| CLI 有交互式问答（提示输入 Y/N） | 先想办法用参数关掉（多数 CLI 有 `-y/--yes`），关不掉就别套——见 §13 |
| 上游已有 GUI，只是缺批量 | 值得只做"批量那一层"，别重做单次界面 |

判断的核心不是"能不能做"，而是**"界面省下的时间是否大于维护界面的时间"**。
批量 + 非技术用户这两条同时成立时，答案是压倒性的"值得"。

---

## 1. 摸底：先把 CLI 摸透，别急着画界面

界面上的每个控件都应该来自 CLI 的一个真实参数。所以第一步不是 `win.form`，是**摸底**。

### 1.1 摸底清单

| 要搞清的事 | 怎么查 | 为什么要紧 |
| --- | --- | --- |
| 全部参数、取值范围、默认值 | `cli --help`、`cli -h`、子命令 `cli sub --help` | 决定 GUI 有哪些控件、范围校验的上下限 |
| **退出码语义** | 跑成功 / 部分失败 / 参数错各一次，`echo %ERRORLEVEL%` | 决定日志里怎么判定"本站成功" |
| 输出编码（UTF-8 / GBK / UTF-16） | 见 §1.2 的探针 | 不设 `codepage` 就是全屏乱码 |
| 输出是否带 `\r`、是否用 `\r` 覆盖同一行做进度条 | 探针里打印字节 hex | 不处理会得到一堆重复残行 |
| stdout 与 stderr 的分工 | 分别重定向到两个文件 | 只读 stdout 可能丢掉真正的错误 |
| 输出目录结构（会自己建子目录吗） | 跑一次看产物树 | 决定"每个目标一个目录"要不要自己做 |
| 有没有副作用文件（清单、锁、缓存） | 跑两次对比目录 diff | 增量/幂等行为会影响批量策略 |
| 有没有交互式提示 | 故意不给必填参数跑一次，看会不会卡住 | **卡住 = 批处理永久挂起**（最致命） |
| 进程会不会常驻（`--watch` 之类） | 看跑完是否退出 | 常驻的需要额外做停止逻辑 |
| 需要哪些环境（证书、代理、字体、PATH） | 在干净目录 + 干净环境跑一次 | 打包分发时容易漏 |

### 1.2 写一个探针脚本，一次把上面全查完

不要用肉眼看终端输出——**看不出编码和行尾**。写成落到文件的探针：

```aardio
//test/probe_env.aardio —— 开跑前先落盘，逐步记录，崩了也能看到最后一步
import process.popen;
import fsys;

var OUT = ..io.fullpath("\test\_probe.log");
var buf = {};
var w = function(s){
	..table.push(buf, tostring(s));
	..string.save(OUT, ..string.join(buf, '\r\n'));
}
w("io._exedir      = " ++ tostring(..io._exedir));
w("fullpath(\"\\\")  = " ++ tostring(..io.fullpath("\")));
w("fsys.getCurDir  = " ++ tostring(..fsys.getCurDir()));

var exe = ..io.fullpath("\bin\mycli.exe");
w("exe exists      = " ++ tostring(..io.exist(exe)));

var p = ..process.popen(exe, {"--help"});
p.codepage = 65001;                        //先赌 UTF-8，乱码再试 936
var i = 0;
while(true){
	var line = p.read();
	if(line === null) break;
	i = i + 1;
	if(i <= 5){
		//关键：打印行尾字节，判断是 \r\n 还是 \n、是不是 \r 覆盖式进度条
		var hex = {};
		for(k = ..math.max(1, #line - 3); #line; 1){
			..table.push(hex, ..string.format("%02X", ..string.byte(..string.sub(line,k,k),1)));
		}
		w("LINE " ++ i ++ " len=" ++ #line ++ " tail=" ++ ..string.join(hex, " "));
		w("   " ++ line);
	}
}
var done, code = p.process.waitAny(15000);
w("lines=" ++ i ++ " done=" ++ tostring(done) ++ " exitCode=" ++ tostring(code));
p.close();
```

**探针必须先写文件再干活**：如果 CLI 卡在交互提示上，或宿主崩溃，你至少能看到"走到哪一步"。

### 1.3 探测结果怎么用

- 编码不是 UTF-8 → 改 `p.codepage = 936`（GBK）或对每行做 `string.fromto(s, 936, 65001)`；
- 行尾带 `\r` → 所有行都要 `stripEol`（`p.read()` 吃掉 `\n` 但**保留** `\r`）；
- 退出码全为 0（很多工具不区分失败）→ 只能靠**输出文本**判成败，在 `tag()` 里做关键词匹配；
- 会卡在交互 → 找 `--yes` / `-y` / `--non-interactive`；找不到就把 stdin 关掉（见 §4.5）。

---

## 2. 32 位宿主跑 64 位 CLI：可以，而且这是常态

aardio 的 IDE 和它发布的 exe **都是 32 位（i386 PE）**。而现代 CLI 常常是 64 位
（.NET NativeAOT、Go、Rust 的默认产物）。这个组合能不能用？**能，完全没问题。**

### 2.1 为什么可以

| 操作 | 32 位进程能不能做 |
| --- | --- |
| `CreateProcess` 启动 64 位 exe | ✅ 可以，位数不影响创建进程 |
| 读写它的 stdout/stderr 管道 | ✅ 管道是内核对象，与位数无关 |
| `WaitForSingleObject` 等它退出、取退出码 | ✅ |
| `TerminateProcess` 杀它 | ✅ |
| **`LoadLibrary` 加载 64 位 DLL** | ❌ **不行**，这是唯一真正受限的地方 |
| 直接读它的内存 / 传指针进去 | ❌ 不行（也用不着） |

结论：**套壳场景（启动 + 管道 + 等退出）100% 可行**；只有"把 CLI 做成 DLL 直接调用"
这条路走不通——而套壳本来就不走那条路。

### 2.2 别信口头结论，用 PE 头断言把它钉住

自检里加一段，把"宿主 32 位 / CLI 64 位 / 管道读得到数据"三件事都断言掉。
以后换机器、换 CLI 版本，跑一次就知道有没有变化：

```aardio
//读 PE 头拿 Machine 字段：0x014C = i386(32位)，0x8664 = x86-64
var peMachine = function(path){
	var f = ..io.file(path, "rb");
	if(!f) return null;
	f.seek("set", 0x3C);                       //e_lfanew
	var off = f.read({INT v}).v;               //PE 头偏移
	f.seek("set", off + 4);                    //跳过 "PE\0\0"
	var machine = f.read({WORD v}).v;
	f.close();
	return machine;
}

check("宿主是 32 位",  peMachine(..io._exepath) == 0x014C, peMachine(..io._exepath));
check("CLI 是 64 位", peMachine(exePath) == 0x8664, peMachine(exePath));
```

这条断言的真正价值：**它证明了"32 位宿主 + 64 位子进程"这个前提确实成立**，
而不是"看起来能跑"。我第一次做这个项目时，用户明确要求验证这一点，而它值得验证。

---

## 3. 工程结构：六件套

界面代码一旦超过 200 行就会失控。**固定按下面拆**，一个能力一个文件：

```
main.aardio                  只有：DSG 界面块 + 事件转发 + 状态机（不写业务）
lib/<cli>/
    _.aardio                 库索引：import 五个子模块 + namespace <cli>;
    util.aardio              路径/文本/URL/时间等无状态工具（不碰界面）
    config.aardio            选项的默认值、范围、读写 JSON
    targets.aardio           批量目标的 TXT 读写与校验
    cli.aardio               参数构造 + popen 运行 + 输出分级
    runner.aardio            工作线程 + 跨线程消息 + 批量调度
test/
    probe_env.aardio         环境探针（§1.2）
    selftest_lib.aardio      无界面自检：util/config/list/cli + 位数断言
    selftest_logbox.aardio   日志框容量与性能自检（§8）
default.aproj                工程文件
```

### 3.1 为什么 `config` 和 `list` 必须分开

| | 选项配置 | 批量目标列表 |
| --- | --- | --- |
| 文件 | `config.json` | `sites.txt` |
| 谁改 | 只有程序改（界面 → 文件） | **用户会用记事本改** |
| 格式 | JSON（嵌套、布尔、数字） | 一行一条纯文本，支持 `#` 注释和空行 |
| 损坏容忍 | 解析失败就整体退回默认值 | 逐行容忍：坏行跳过并提示第几行 |
| 备份价值 | 低（重设一遍就行） | **高**（可能是用户手抄的一百条） |

混在一个文件里的后果：用户用记事本改列表时把 JSON 改坏，程序启动就丢全部选项；
或者程序写 JSON 时把用户的注释和空行吃掉。**必须分开。**

列表文件建议直接带注释头，让用户知道怎么改：

```aardio
var DEFAULT_TEXT = "# 每行一个网址，一行一个\n"
	++ "# 以 # 或 ; 开头的是注释，空行会被忽略\n"
	++ "# 保存后回到程序里点「重新载入」，或直接点「开始」\n"
	++ "https://example.com\n";
```

### 3.2 库的血缘约束（两种写法别混）

`_.aardio` 只做索引，**不要**在里面写实现，而且 import 要写**完整路径**：

```aardio
//lib/mycli/_.aardio
import mycli.util;
import mycli.config;
import mycli.targets;
import mycli.cli;
import mycli.runner;

namespace mycli;
```

子模块有两种写法，**取决于这个文件有没有 `class`**：

| 文件形态 | 文件里写什么 | 对外全名 |
| --- | --- | --- |
| **平铺函数**（无 class，如 util/config/cli） | `namespace mycli.util;` + `appDir = function(){...}` | `mycli.util.appDir` |
| **有 class**（如 runner） | `namespace mycli;` + `class runner {...}` | `mycli.runner` |

规律一句话：**`namespace` 的值 + `class` 的名字 = 你想要的对外全名**。

- 平铺写法没有 class，所以 `namespace` 必须写**完整路径** `mycli.util`；
- class 写法有 `class runner`，所以 `namespace` 只写**父命名空间** `mycli`。

**两种都写错同一个地方**：`namespace mycli.runner;` + `class runner` → 变成 `mycli.runner.runner`，
外部 `mycli.runner(hwnd)` 报 `Attempt to call: table`（见 `language-pitfalls.md` §26）。

经验选择：**没有实例状态就用平铺函数**（util/config/targets/cli 都是），
**需要自己保存 hwnd / 句柄 / 状态才用 class**（runner 是唯一一个）。
平铺写法的好处是调用方少写一层 `()`，也不会踩 ctor 的坑。

---

## 4. `process.popen` 的六个坑

```aardio
import process.popen;
var p = ..process.popen(exePath, argsTable);   //argsTable 是数组，别传字符串
```

| # | 坑 | 现象 | 正确做法 |
| --- | --- | --- | --- |
| 1 | `codepage` 和 CLI 实际输出不匹配 | 中文全乱码（`��ʼ����`） | 见 §4.0，必须实测 |
| 2 | 以为 `p.read()` 返回干净一行 | 行尾残留 `\r`，日志里出现方块 | 每行 `stripEol`（去 `\r` `\n`） |
| 3 | 只读 stdout 不碰 stderr | CLI 报错信息看不到；**且 stderr 管道被填满会把子进程憋死** | 循环里 `p.peekErr(0)` 一并取出 |
| 4 | 直接 `p.close()` 不等退出 | 拿不到退出码，或读到半截输出 | `var done, code = p.process.waitAny(超时)` |
| 5 | 超时判断用 `done` 却不管 `code` | 把"超时"当成"成功 0" | `done == false` 单独分支处理 |
| 6 | 杀掉进程后还去 `close()` 之外的操作 | 句柄泄漏 / 异常 | `kill` → `waitAny` → `close`，按序来 |

### 4.0 `codepage` 到底是什么（三组实测，别再猜）

`p.codepage` 的语义是**「子进程输出是什么编码」**，aardio 负责把它转成内部 UTF-8。
它不是"我要什么编码"，设错方向就是全部中文乱码。

实测：`cmd.exe` 输出「中文测试ABC」，三种设置的结果：

| 设置 | 读到的内容 | 说明 |
| --- | --- | --- |
| `65001` | `���Ĳ���ABC` ❌ | 把 GBK 字节当 UTF-8 解释 |
| `936` | `中文测试ABC` ✅ | 正确：告诉 aardio"子进程是 GBK" |
| `0` | `中文测试ABC`（等价于 ACP） | 按系统 ACP 处理，本机 ACP=936 |

结论与做法：

| CLI 类型 | 用哪个值 |
| --- | --- |
| Node / Go / Rust / Python 写的现代 CLI | `65001`（UTF-8） |
| Windows 自带（`cmd` / `dir` / `where`）、部分老工具 | `936`（GBK） |
| 不确定 | 先用 `0`（跟随系统 ACP），再看中文是否正常 |

**必须做成可配置项**，别硬编码：接一个 GBK 的 CLI 时，用户不该为了改编码去动源码。
放在 `config.json` 里（`"codepage": 936`），界面只透传、不重置——
注意"透传"这点很容易漏：如果 `collect()` 从默认值重建配置，会把用户手改的 `codepage` 又覆盖回 65001。
没进界面的字段要单独存一个变量读进来再写回去。

**能不能自动探测？** 不能可靠地探测。因为 `codepage = 0` 和 `936` 得到的结果一模一样，
而"UTF-8 子进程 + 按 GBK 解释"产生的乱码仍然是合法 UTF-8 字符串，`string.isUtf8` 区分不出来。
要么在界面上给用户一个编码下拉框，要么写进配置文件——后者成本低得多。

### 4.1 一个稳的运行封装

```aardio
//返回 退出码, 错误信息
run = function(exePath, args, onLine, onSpawn, isStopped, codepage){
	var p = ..process.popen(exePath, args);
	if(!p) return null, "无法启动命令行工具（CreateProcess 失败）";

	if(codepage === null || codepage === 0) codepage = 65001;   //见 §4.0
	p.codepage = codepage;

	var pid = 0;
	if(p.process) pid = p.process.id;
	if(onSpawn && pid) onSpawn(pid);    //让上层能"停止"

	var killed = false;
	while(true){
		var line = p.read();
		if(line === null) break;        //子进程关闭了管道 = 输出结束
		line = stripEol(line);          //坑 2
		if(onLine) onLine(line);

		var errText = p.peekErr(0);     //坑 3
		if(errText && #errText && onLine) onLine(stripEol(errText));

		if(isStopped && isStopped()){   //停止：只在这里检查，别在回调里杀
			killed = true;
			if(pid) ..process.kill(pid);
			break;
		}
	}

	var done, code = p.process.waitAny(8000);   //坑 4
	p.close();

	//★ 循环之后必须再查一次停止标志，见 §9.1：
	//  kill 生效时 p.read() 直接返回 null 跳出循环，上面那次检查根本走不到，
	//  而 TerminateProcess(handle,0) 的退出码正好是 0 —— 会被当成"本站成功"。
	if(!killed && isStopped && isStopped()) killed = true;

	if(killed) return null, "已停止";
	if(!done)  return null, "等待进程退出超时";   //坑 5
	return code;
}
```

### 4.2 参数表：数组，不是字符串

```aardio
//对
..process.popen(exe, {"https://a.com", "-o", "C:\\out", "-m", "full"})
//错（整串会被当成一个文件名的参数）
..process.popen(exe, "https://a.com -o C:\\out -m full")
```

路径里带空格时也别自己加引号——`popen` 传数组时由系统负责拼接转义。
**只有要在日志里显示"等价命令行"时才需要引号**，用 `string.args.join`：

```aardio
preview = function(args){ return ..string.args.join(args) };
```

这条预览后面会写进日志。它的价值见 §5.3。

### 4.3 子进程的当前目录

`CreateProcess` 的当前目录默认是**父进程的当前目录**，而 aardio 里"当前目录"和
"应用程序基准目录"（`io.fullpath("\")`）不是一回事：

| 场景 | 当前目录 | `io.fullpath("\")` |
| --- | --- | --- |
| IDE 里按 F5 | 工程目录 | 工程目录 |
| 发布的 exe | 快捷方式的"起始位置"，**可能任意** | **exe 所在目录** |

所以 CLI 的相对路径参数（`-o output`）在不同启动方式下会落到不同地方。
**统一做法：把所有传给 CLI 的路径都先转成绝对路径**（相对程序目录解析）：

```aardio
var isAbs = false;
if(#root >= 2){
	if(..string.sub(root,1,1) == "\\" && ..string.sub(root,2,2) == "\\") isAbs = true;  // UNC
	if(..string.sub(root,2,2) == ":") isAbs = true;                                     // C:
}
if(#root >= 1 && ..string.sub(root,1,1) == "/") isAbs = true;                          // /x
if(!isAbs) root = ..webclone.util.join(..webclone.util.appDir(), root);
```

不要用正则判断路径——aardio 的 `string.find` 模式语法和 Lua 不一样（`language-pitfalls.md` §9）。

### 4.4 千万别在 `onLine` 回调里做重活

`onLine` 是在**读管道的循环里**同步调用的。你在里面弹框、写大文件、画界面，
子进程的输出管道就会堆积；堆满之后**子进程会写阻塞**，看起来就是"CLI 卡死了"。

正确分层：`onLine` 只做"攒到一个数组里 + 偶尔 flush"，所有耗时动作留给别处。

### 4.5 只有一种情况要关掉 stdin

CLI 里有 `Console.ReadLine()` 之类会永久阻塞。如果你确认它不可用参数关闭，
可以在 `popen` 之后立刻关掉 stdin 管道，让它读到 EOF 而自然退出：

```aardio
//注意：不同 aardio 版本成员名可能不同，先试再依赖
try{ p.stdin.close() } catch(e){ }
```

更好的做法还是找 `--yes` / `-y` / `--non-interactive`。**关 stdin 是下策**，
因为它会连带影响那些"读到 EOF 就报错退出"的程序。

---

## 5. 参数构造器：固定顺序，可预览

### 5.1 为什么顺序要固定

同一个界面操作应该产生**逐字节相同**的命令行。这样才能：

- 日志里的"等价命令行"能被用户直接粘到 cmd 里复现 bug；
- 自检里可以断言 `buildArgs(...)` 的**精确内容**，而不是"大概包含"。

```aardio
buildArgs = function(url, opts, outDir){
	var a = {};
	var add = function(v){ ..table.push(a, v) };

	add(url);                                  //位置参数永远第一个
	if(outDir){ add("-o"); add(outDir); }      //带值参数：紧跟值
	add("-m"); if(opts.mode == "full") add("full"); else add("single");
	add("-d");          add(tostring(opts.depth));
	add("-c");          add(tostring(opts.concurrency));
	add("--timeout");   add(tostring(opts.timeout));

	if(opts.proxy && #..string.trim(opts.proxy)){ add("--proxy"); add(..string.trim(opts.proxy)) }
	if(opts.ignoreCertErrors) add("--ignore-cert-errors");   //纯开关：不加值
	if(opts.verbose)          add("-v");

	return a;
}
```

规律：**先位置参数、再带值参数（固定顺序）、最后布尔开关（固定顺序）**。

### 5.2 数字一定要 `tostring`

`add()` 收到数字时 `popen` 一般能处理，但自检里对比字符串会失败。
统一 `tostring()`，并且**先夹范围**：

```aardio
var numOf = function(ctrl, dflt, lo, hi){
	var n = tonumber(ctrl.text);
	if(n === null) n = dflt;
	n = math.floor(n);
	if(n < lo) n = lo;
	if(n > hi) n = hi;
	ctrl.text = tostring(n);    //把纠正结果写回界面，用户能看到被夹了
	return n;
}
```

范围上下限要**实测**得出，不能猜。比如 `-d` 实测 0~100、`-c` 1~64、`--timeout` 5~3600、
`--retry` 0~10。界面上给用户一个不存在的范围，等于制造"参数错误退出码 2"。

### 5.3 把"等价命令行"写进日志

这是套壳 GUI 最被低估的功能。用户报"某个站没抓到"时，你不用问任何问题——
日志里已经有那条命令，粘到 cmd 就能复现。

```
═══ 第 2 / 2 个：https://example.org
    输出：C:\app\output
    命令：https://example.org -o C:\app\output -m single -d 5 -c 8 --timeout 30 --retry 3
```

---

## 6. 线程：为什么必须，以及三条铁律

CLI 一次跑几分钟，界面必须活着（能看日志、能点停止）。所以**必须开工作线程**，
界面线程只收消息、刷控件。

### 6.1 三条铁律

| # | 铁律 | 违反后的现象 |
| --- | --- | --- |
| 1 | 线程函数里**不能引用任何外部变量**，包括同文件的文件级 `var` | 变量是 `null` → 调用报错；如果发生在收尾段，**界面永远停在"正在运行"** |
| 2 | 线程函数需要的所有东西走**形参**传进去，或函数体内自己 `import` | 同上 |
| 3 | 收尾代码必须**独立 `try` 住**，并且无论如何都要发出"完成"消息 | 按钮永久卡死，只能杀进程 |

第 1 条是最隐蔽的。它不是"编译错误"，是运行时 `null`。我踩过一次：
把 `_fmtDuration` 写成文件级函数，工作线程里调它 → `attempt to call null`，
而这句在收尾段 → `wcDone` 再也没发出 → 界面永久卡在"正在克隆"。

**修法不是"记得别用"，而是结构上不给自己机会**：把这类小工具函数**定义在线程函数体内部**。

```aardio
_worker = function(exePath, list, opts, hwnd, logPath, bus, intro){
	import thread;
	import thread.command;
	import mycli.cli;              //顶层 import 的库在这里要重新 import
	import mycli.util;

	//工具函数定义在体内，天然不会引用到外部
	var dur = function(sec){
		sec = ..math.floor(sec);
		if(sec < 60) return sec ++ " 秒";
		var m = ..math.floor(sec / 60);
		return m ++ " 分 " ++ (sec - m * 60) ++ " 秒";
	};
	...
}
```

### 6.2 线程骨架（照抄）

```aardio
_worker = function(exePath, list, opts, hwnd, logPath, bus, intro){
	import thread;
	import thread.command;
	import mycli.cli;
	import mycli.util;

	var total = #list;
	var okCount = 0;
	var failCount = 0;
	var stopped = false;
	var crashMsg = null;
	var t0 = ..time.tick();

	//日志文件：工作线程自己拿句柄自己写，界面卡不卡都不丢
	var logFile = null;
	try{ logFile = ..io.file(logPath, "w+b") } catch(e){ logFile = null }
	var writeFile = function(text){
		if(!logFile) return;
		logFile.write(text ++ '\r\n');
		logFile.flush();
	};

	//---- 攒批推送（详见 §7）----
	var pending = {};
	var lastPost = ..time.tick();
	var flush = function(force){
		if(#pending == 0) return;
		var now = ..time.tick();
		if(!force && (now - lastPost) < 100) return;
		..thread.command.post(hwnd, "wcLog", pending);
		pending = {};
		lastPost = now;
	};
	var emit = function(kind, text){
		text = tostring(text);
		..table.push(pending, {k = kind; t = text});
		writeFile(text);
		flush(false);
	};
	var fail = function(msg){ emit("err", msg); flush(true) };

	//---- 主循环：任何异常都只记下来，不往外抛 ----
	try{
		for(i=1; total; 1){
			if(bus.get("stop")){ stopped = true; break }

			var url = list[i];
			..thread.command.post(hwnd, "wcStatus", {index = i; total = total; url = url});

			var args = ..mycli.cli.buildArgs(url, opts, outDir);
			emit("head", "═══ 第 " ++ i ++ " / " ++ total ++ " 个：" ++ url);
			emit("dim",  "    命令：" ++ ..mycli.cli.preview(args));

			var code, err = ..mycli.cli.run(exePath, args
				,function(line){ emit(..mycli.cli.tag(line), line) }
				,function(pid){ bus.set("pid", pid) }
				,function(){ return bus.get("stop") }
			);
			flush(true);
			bus.set("pid", 0);

			if(err){ failCount = failCount + 1; fail("    × 本站未完成：" ++ err)
			         if(err == "已停止"){ stopped = true; break } }
			elseif(code == 0){ okCount = okCount + 1; emit("ok", "    √ 本站完成") }
			else { failCount = failCount + 1; emit("err", "    × 本站有失败项（退出码 " ++ code ++ "）") }
		}
	}
	catch(e){ crashMsg = tostring(e) }

	//---- 收尾：独立 try，且一定发 wcDone（铁律 3）----
	var seconds = 0;
	try{
		seconds = (..time.tick() - t0) / 1000;
		if(crashMsg) emit("err", "任务异常中断：" ++ crashMsg);
		if(stopped) emit("err", "已停止：成功 " ++ okCount ++ " 个，失败 " ++ failCount ++ " 个，用时 " ++ dur(seconds));
		else{
			var kind = "ok"; if(failCount > 0) kind = "err";
			emit(kind, "全部结束：成功 " ++ okCount ++ " 个，失败 " ++ failCount ++ " 个，用时 " ++ dur(seconds));
		}
		flush(true);
	}
	catch(e){ if(crashMsg === null) crashMsg = tostring(e) }

	if(logFile){ try{ logFile.close() } catch(e){ } }

	try{
		..thread.command.post(hwnd, "wcDone", {
			ok = okCount; fail = failCount; stopped = stopped;
			seconds = seconds; crash = crashMsg; logPath = logPath;
		});
	}
	catch(e){ }
}
```

---

## 7. 跨线程回传：攒批 + 兜底

### 7.1 两条通道

| 方向 | 机制 | 用途 |
| --- | --- | --- |
| 工作线程 → 界面 | `thread.command.post(hwnd, "cmdName", 数据)` | 日志、进度、完成通知 |
| 界面 → 工作线程 | `thread.table()` 共享表的 `set/get` | 停止标志、当前子进程 pid |

界面侧订阅：

```aardio
var cmd = thread.command(winform);
cmd.wcLog    = wcLog;       //一批日志行
cmd.wcStatus = wcStatus;    //进度
cmd.wcDone   = wcDone;      //全部结束
runner = mycli.runner(winform.hwnd);
```

### 7.1.1 最容易漏的一步：**定义了回调，却没订阅**

这三个函数写在 `main.aardio` 里、名字也对、编译也不报错——
但只要少了上面那三行 `cmd.xxx = xxx`，工作线程 `post` 出来的消息就**没有接收方**。

现象非常迷惑人（我在这上面栽过一次，而且是在写本文档的骨架时）：

| 观察点 | 实际表现 |
| --- | --- |
| 日志框 | 只有界面自己写的开场白，之后**一行新内容都没有** |
| 进度条 | 一直停 0 |
| 状态栏 | 永远停在"正在启动…"，直到兜底定时器把它改成"未收到完成通知" |
| **日志文件** | **内容是完整的**，连"全部结束：成功 1 个"都在 |

看到"文件里有、界面没有"这个组合，第一反应就该是**消息没被接收**，而不是线程没跑。

自查三处：

1. `thread.command(winform)` 的对象是否在**起线程之前**就建好并赋值；
2. 回调名是否和 `thread.command.post(hwnd, "wcLog", ...)` 的字符串**逐字一致**（大小写也算）；
3. 回调函数是否在**界面线程**里定义（定义在线程函数里没用）。

### 7.2 必须攒批，否则消息队列会打满

CLI 一秒能刷几十行。一行一次 `post` = 一秒几十次跨线程消息 + 几十次 `appendText`，
界面会明显发涩（实测每行一次 `appendText` 比攒批慢 20 倍，见 §8.2）。

攒批阈值 **100ms** 是个好默认值：肉眼看是实时的，频率又降了一个数量级。

```aardio
var flush = function(force){
	if(#pending == 0) return;
	var now = ..time.tick();
	if(!force && (now - lastPost) < 100) return;
	..thread.command.post(hwnd, "wcLog", pending);
	pending = {};
	lastPost = now;
};
```

**关键：每个站点的结论行之后要 `flush(true)`**，否则用户会看到"最后一句要等 100ms"，
在停止或报错的瞬间尤其明显。

### 7.3 一定要有兜底定时器

工作线程可能因为任何原因（爆栈、被杀、未处理异常）没发出 `wcDone`。
这时如果界面只信 `wcDone`，按钮就永久卡死。加一个 1 秒的定时器兜底：

```aardio
winform.setInterval( function(){
	if(!running) return;
	if(runner && !runner.running()){
		setRunning(false);
		winform.lblStatus.text = "已结束（未收到完成通知，详见日志）";
		appendLog("err", "工作线程已退出但没有发出完成通知，请查看日志文件。");
	}
}, 1000);
```

`runner.running()` 内部顺手 `thread.waitAny(handle, 0)` 回收已退出的线程句柄，
不然句柄会泄漏（`raw.closeHandle`）。

---

## 8. 日志：双写 + 性能（有实测数据）

### 8.1 双写：界面看，文件存

- **界面**（`richedit`）：彩色、可滚动、只保留最近若干万字符；
- **文件**（`.log`）：全量、带时间戳文件名、**由工作线程自己写**。

文件必须由**工作线程**写，不能用界面回调写：界面一旦卡住（用户拖动窗口、
系统繁忙），日志就断了。工作线程 `flush()` 每行，进程被强杀也只丢最后一行。

文件名用时间戳，一次运行一个文件：

```aardio
var logPath = ..webclone.util.join(logDir, "mycli-" ++ ..webclone.util.nowStamp() ++ ".log");
//nowStamp 返回 "20261203-213401"
```

### 8.2 实测数据：真正的性能开关是"追加次数"

用 `test/selftest_logbox.aardio` 实测（2000 行、每行 106 字符，Win10 + aardio 32 位）：

| 方案 | 耗时 | 相对 |
| --- | --- | --- |
| 每行一次 `appendText` | **2672~2968 ms** | 1.0x |
| 每 50 行合并一次 | **110~125 ms** | **快 21~27 倍** |
| 每 200 行合并一次 | **78~110 ms** | **快 24~38 倍** |
| 再叠加"按行裁头" | 慢 **1.5~2.2 倍** | 负优化 |

三个结论，都反直觉：

1. **`limit` 管不住日志膨胀。** 新建 `richedit` 的 `EM_GETLIMITTEXT` 实测只有 **32767**，
   但 `appendText` 走 `EM_REPLACESEL`，**完全不受它约束**——实测灌到 21.4 万字符仍在增长。
   所以"设 limit 防止截断"是个伪需求；`limit` 只挡用户手动输入。
2. **按行裁头是负优化。** 删头部会让 RichEdit 重排整段文本，比不裁还慢 1.5~2.2 倍。
   别写 `EM_LINEFROMCHAR` + `EM_LINEINDEX` + `selText=""` 那套（我写了两轮才承认它没用）。
3. **超长会话的正确兜底是"整体清空"**：`text = ""` 是 O(1)，清完写一行提示，
   告诉用户完整日志在文件里。界面日志的职责是"看当前进度"，不是归档。

### 8.3 落地写法

```aardio
var LOG_KEEP = 2000000;      //界面日志到这个字符数就整体清空
var logChars = 0;            //自己记账，不每次去问控件

var colorOf = function(kind){
	if(kind == "ok")   return 0x007A00;   //绿（COLORREF 是 BGR）
	if(kind == "err")  return 0x0000CC;   //红
	if(kind == "head") return 0x8B3A00;   //深蓝
	if(kind == "info") return 0x606060;   //灰
	return 0x303030;
}

var pushSeg = function(kind, s){
	winform.logBox.appendText({textColor = colorOf(kind)}, s, '\r\n');
	logChars = logChars + #s + 2;
}

//segs = {{k=kind; t=text}, ...}，把连续同色的行合并成一次 appendText
var appendBatch = function(segs){
	var i = 1;
	while(i <= #segs){
		var k = segs[i].k;
		var parts = {};
		while(i <= #segs && segs[i].k == k){
			..table.push(parts, tostring(segs[i].t));
			i = i + 1;
		}
		pushSeg(k, ..string.join(parts, '\r\n'));
	}
	if(logChars > LOG_KEEP){
		winform.logBox.text = "";
		logChars = 0;
		pushSeg("info", "……（界面日志已达上限，已清空；完整内容见 logs 目录下的日志文件）");
	}
}
```

### 8.4 三个必须记住的界面细节

```aardio
//① appendText 只移动插入点，不滚动视图 → 只读框会停在原地
winform.logBox.setSel(-1);
winform.logBox.scroll(7/*_SB_BOTTOM*/);

//② 追加前如果有选区，会留下高亮 → 追加后清掉选区
winform.logBox.setSel(-1);

//③ 清空日志时要把自己的计数器一起归零，否则下一次追加立刻误判超限
winform.logBox.text = "";
logChars = 0;
```

### 8.5 `getLength()` 返回两个值（会咬人）

```aardio
//错：tostring 会收到第二个返回值（一个 table），报
//  'tostring' Bad argument @2 Expected:number Got:table
tostring(winform.logBox.getLength())

//对：先赋值，只取第一个
var n = winform.logBox.getLength();
```

原因：`richedit.getLength()` 内部是 `::User32.SendMessage(hwnd, 0x45F, {INT f;UINT cp}, 0)`，
**aardio 的 raw API 会把传入的结构体参数连同返回值一起返回**。
这个坑对任何"包了 raw API 的库函数"都成立，不只 `getLength`。

顺带记两条数值差异：

| | 换行算几个字符 |
| --- | --- |
| `edit.getLength()` | 2（`\r\n`） |
| `richedit.getLength()` | **1**（`\n`） |

想让 richedit 也按 2 算，用 `getLength(true)`。

### 8.6 日志框的右键菜单（用户会说"不能复制"）

日志框是只读 RichEdit，**没有系统自带右键菜单**，而 `onContextMenu` 对它**静默无效**
（`edit`/`richedit` 不混入 `win.ui.tracker`）。正确做法是挂 `wndproc[0x007B]` + `win.ui.popmenu`：

```aardio
winform.logBox.wndproc = { [0x007B/*_WM_CONTEXTMENU*/] = function(hwnd,message,wParam,lParam){
	var x,y = ..win.getMessagePos(lParam);
	if(x == -1 && y == -1) x,y = ..win.getMessagePos();    //菜单键
	..win.setForeground(winform.hwnd, true);
	var min,max = winform.logBox.getSel();                 //两个值=选区，一个值=插入点
	var hasSel = (type(max)=="number") && (max > min);
	var menu = ..win.ui.popmenu(winform);
	menu.add(hasSel ? "复制选中" : "复制全部日志", function(id){
		if(hasSel){ winform.logBox.copy(); } else { exportAllLog(); }
	});
	menu.popup(x, y, true);
	menu.close();
	return 0;
}};
```

完整项（全选 / 导出 / 打开日志目录）与选区单位、`::SetFocus` 陷阱见
`gui-and-project.md` §3.2。

---

## 9. 停止与中断

> 两个必踩点先提醒：**界面「停止」按钮很可能因为 `on ? 0 : 1` 一直是灰的**
> （aardio 三元真分支不能是假值，见 `language-pitfalls.md` §18）；
> **被 kill 的进程退出码是 0**，会被误判成"本站成功"（见 §9.1）。

停止要分两层，缺一层体验就错：

```aardio
//界面「停止」按钮
stop = function(){
	if(!this.$running) return;
	this.$bus.set("stop", true);          //① 标志位：站点之间不再继续
	var pid = this.$bus.get("pid");
	if(pid && pid != 0){
		try{ ..process.kill(pid) }         //② 当前子进程立刻断
		catch(e){ }
	}
}
```

- **只置标志位**：当前站点会跑完（可能几分钟），用户以为点了没反应；
- **只杀进程**：kill 之后 `p.read()` 立刻返回 null，循环退出，但下一个站点还会继续跑。

两层都要，并在日志里把语义讲清楚：`正在停止…（当前站点会被中断）`。

另外 `kill` 之后 `waitAny` 仍要调用，否则句柄泄漏；`cli.run()` 里的 `waitAny(8000)`
顺便把退出码取走，`p.close()` 再回收管道。

### 9.1 杀掉的进程退出码是 0 —— 别拿它当"成功"

`process.kill(pid)` 的实现是 `this.suspend(); this.terminate(exitcode)`，
而 `terminate(exitcode = 0)` 走到 `TerminateProcess(handle, 0)`
（`lib/process/_.aardio:203-213`）。**所以被我们杀掉的 CLI，退出码就是 0**，
和"任务全部成功"完全同码。

叠加上停止检查的时序问题就更隐蔽：

```
读循环里：每读到一行才查一次 isStopped()
kill 生效 → p.read() 返回 null → 直接 break（没走到那次检查）
→ killed 仍是 false → 返回 code 0 → 上层记成"本站完成 +1"
```

实测现象：点了停止，进程确实死了，状态栏却报"成功 1 个"，用户完全无法理解。
两处都要改：

```aardio
//① cli.run：循环退出后再查一次（见 §4.1 末尾那行）
if(!killed && isStopped && isStopped()) killed = true;

//② 工作线程：主动中断不要计入失败，否则收尾变成"成功 0 个，失败 1 个"，看着像出错
if(err){
	if(err == "已停止"){ stopped = true; emit("dim", "· 本站已中断（不计入失败）"); break }
	failCount = failCount + 1; fail("× 本站未完成：" ++ err);
}
```

反过来，如果上层想用退出码区分「被杀」和「完成」，可以自己传非 0：但 `process.kill(pid)`
这个便捷函数**没有 exitcode 形参**，只能改调 `process(pid).kill(1)`。
更省事的做法就是上面这条「停止标志优先于退出码」，代价是用户点停止时这一站刚好自己
跑完会被记成"已停止"少数一个成功项 —— 宁可少报成功，也不要谎报成功。

另外 plus 控件（自绘）改 `disabled` **不会自动重绘**，置灰后补一次 `redraw()`，
否则按钮视觉上还停在上一次的状态，和"点了没反应"长得一模一样。

### 9.2 收尾时所有「活着的迹象」要一起复位

停止最容易漏的不是杀进程，而是**界面上的残留状态**。实测：按钮已经变灰、状态栏已经
写"已停止"，但进度条还横在 2/40 的位置，用户第一反应是「没停干净，它还在跑」。

| 控件 | 跑完 | 停止 / 崩溃 | 为什么 |
| --- | --- | --- | --- |
| 进度条 `pos` | 拉到 `max` | **0** | 停在半途 = "还在跑"的视觉信号 |
| 计数标签 `N / M` | 停在 `M / M` | **"0 / 0"** | 和进度条同进退，别只清一个 |
| 开始 / 停止按钮 | 开始可用、停止置灰 | 同左 | 由 `setRunning(false)` 统一处理 |
| 已完成数量 | 写进状态栏文字 | 同左 | "已停止：成功 2 个，失败 0 个" |

抽一个函数，**每个收尾入口都调它**——这是关键，因为收尾入口不止一个：

```aardio
var resetProgress = function(){
	winform.progress.pos = 0;
	winform.lblProgress.text = "0 / 0";
}
//① wcDone 里 res.stopped / res.crash
//② wcDone 的兜底分支（res 不是表）
//③ 1 秒轮询定时器里"工作线程已退出但没发 wcDone"那条
```

第 ③ 条最容易被忘：它本来就是防"线程崩了按钮卡死"的兜底，同样不能让进度条留在半途。

---

## 10. 持久化：宽容解析 + 范围夹取

配置文件的底线是**永远不要因为文件坏而启动失败**：

```aardio
load = function(filePath){
	var cfg = defaults();                       //先拿一份默认值
	if(!..io.exist(filePath)) return cfg;

	var text = util.readText(filePath);          //内部处理 BOM / UTF-16 / GBK
	if(!text) return cfg, "配置文件为空，已使用默认值";

	var ok, obj = true, null;
	try{ obj = ..web.json.parse(text) }
	catch(e){ ok = false }

	if(!ok || type(obj) != "table"){
		return cfg, "配置文件格式有误，已使用默认值（原文件已备份为 .bak）";
	}
	//逐字段取，缺的用默认值，多的忽略
	...
	return normalize(cfg);
}
```

要点：

| 要点 | 理由 |
| --- | --- |
| 先造默认值再覆盖 | 加新字段时老配置文件自然兼容 |
| `try` 住 `json.parse` | 用户手改过、磁盘写一半、编码错都会炸 |
| 逐字段取，不用整体替换 | 多余字段忽略、缺失字段补默认 |
| 数值夹到合法范围 | 手改成 `99999` 也不至于让 CLI 报参数错误 |
| 布尔兼容字符串 | 手写成 `"true"` / `"1"` / `"yes"` 也要认 |
| 坏文件先备份 `.bak` | 用户还有救回的机会 |

写文件用 `web.json.save(path, cfg, true, false)`（第三个参数控制格式化缩进），
**保存时机**用"每次点开始前 + 关窗前"，不要每次控件变动都写盘。

---

## 11. 打包发布

```
dist/
  MyGui.exe                  ← aardio 发布的 32 位单文件
  bin/mycli.exe              ← 子 CLI（64 位也行）
  config.json                ← 首次运行自动生成
  sites.txt                  ← 首次运行自动生成
  logs/                      ← 运行时建
  output/                    ← 运行时建
```

| 事项 | 做法 |
| --- | --- |
| 子 CLI 放哪 | 固定 `bin/` 子目录，`cli.resolve()` 按 `配置路径 → 程序目录\bin\ → 程序目录\` 顺序找 |
| 找不到时 | 返回明确错误："找不到 xxx.exe：请把它放到程序目录的 bin 子目录下"，别只说"启动失败" |
| 数据目录 | 一律用 `io.fullpath("\")`（程序目录），实现绿色便携 |
| 只读目录 | 若程序被放在 `C:\Program Files`，写 `config.json` 会失败——**必须 `try` 住并降级到提示**，不能崩 |
| 位数 | 子 CLI 可以是 64 位，不影响（§2）；但**不能**要求宿主加载 64 位 DLL |
| 体积 | 三百多 KB 是常态；子 CLI 多大就是多大，压不动（别重复打包） |

发布后**必须**把它单独复制到一个空目录跑一次——只有这时还正常，才说明资源真嵌进去了、
路径真没写死（见 `verification.md`）。

---

## 12. 验证清单

按顺序做，每层都能独立失败：

| # | 层 | 做什么 | 通过标准 |
| --- | --- | --- | --- |
| 1 | 探针 | `test/probe_env.aardio` | 编码、行尾、退出码、路径基准全部有记录 |
| 2 | 库自检 | `test/selftest_lib.aardio` | util/config/list/cli 断言全过；**含 32/64 位断言** |
| 3 | 界面自检 | `test/selftest_logbox.aardio` | 日志容量、攒批、清空计数全过 |
| 4 | 接口级 | 用一个真实目标跑 `cli.run()` | 退出码 0、产物文件真的存在 |
| 5 | 端到端 | 启动 exe → `BM_CLICK` 点"开始" → 截图 + 读日志文件 | 界面有彩色日志、进度满、状态栏结论正确 |
| 6 | 发布 | exe 拷到空目录单独跑 | 同上 |
| 7 | 异常路径 | 目标全部无效 / 中途点停止 / 断开网络 | 日志红色、状态栏给出明确结论、按钮恢复可用 |

第 4 层最容易漏：**断言产物文件存在**，而不是只断言退出码。
很多 CLI 会"成功退出但什么都没干"（目标为空、参数被忽略）。

第 7 层是套壳程序的质量分水岭：批量工具的用户最常遇到的不是你测过的好路径。

---

## 13. 常见 CLI 怪癖对照表

| 怪癖 | 现象 | 处理 |
| --- | --- | --- |
| 交互式确认（`Are you sure? [y/N]`） | 批处理永久挂起，界面卡在第一个站点 | 找 `-y/--yes`；实在没有就关 stdin |
| ANSI 颜色码（`\x1b[32m`） | 日志里出现 `←[32m` 之类的乱码 | 剥掉：从 `\x1b[` 到 `m` 整段删除；或给 CLI 加 `--no-color` |
| 进度条用 `\r` 回到行首 | 一行里堆了几十个百分比 | 遇到 `\r` 就截断取最后一段；或只保留每 N 个 |
| 输出被全缓冲 | 日志长时间不动，结束时一股脑出来 | 优先给 CLI 加 `--line-buffered`/`-u`；无解就接受"阶段性输出" |
| 退出码永远 0 | 失败了也显示成功 | **只能靠输出文本判**：在 `tag()` 里匹配关键词，并优先判否定词（"失败 0 项" ≠ 失败） |
| 中文路径报错 | 英文路径正常 | 检查 CLI 是否不支持非 ASCII；必要时用短临时目录中转 |
| 单文件 exe 首次启动慢 | 首站耗时明显长 | 正常（自解压/预热），日志里加"首次启动可能较慢"提示 |
| 需要管理员权限 | 静默失败或返回码怪 | 在 README 写明，界面启动时检测并提示 |
| 同一域名多次输入 | 产物互相覆盖 | 自己判重并给第 2 个起加 `_2` 后缀（见 §14 的坑） |

### 13.1 日志分级的关键词判定的正确顺序

关键词判定最容易写错。核心原则：**先判"带编号的行"，再判否定短语，最后才判正向词**。

```aardio
tag = function(line){
	if(!line) return "plain";
	var numbered = ..string.left(line,1) == "[";     //"[    4] 完成：…失败 0 项"
	if(..string.indexOf(line, "失败 0 项")){          //先判这个整体短语
		if(numbered) return "info";                  //带编号 = 进度行，不算结论
		return "ok";
	}
	if(..string.indexOf(line, "参数错误")) return "err";
	if(..string.indexOf(line, "失败"))     return "err";
	if(numbered) return "info";
	if(..string.indexOf(line, "完成："))   return "ok";
	return "plain";
}
```

写成"含'完成'就是 ok"会把 `失败 0 项` 这种行判错，也会把 `未完成` 判成成功。

---

## 14. 批量调度的四个具体决定

做第二个套壳项目时，这四个问题会原样再来一遍，照抄结论即可：

| 决定 | 推荐 | 理由 |
| --- | --- | --- |
| 串行还是并发 | **串行** | CLI 自己常有内部并发（`-c 8`）；外面再叠并发会抢带宽、日志交错、停止语义变复杂 |
| 每个目标一个子目录，还是共用一个 | 看 CLI 会不会自己按域名建目录。**会 → 共用根目录**（增量清单才统一） | 实测 WebClone 自己建 `<out>/<域名>/`，共用根目录时 `.webclone-manifest.json` 一份就够 |
| 同一域名出现多次 | 第 2 个起加 `_2` 后缀 | 否则第二个把第一个覆盖，用户以为"没抓" |
| 首页/入口失败的判定 | 以**退出码**为主，输出文本为辅 | 文本判定的假阳性率一定比退出码高 |

同域名去重的最小实现：

```aardio
//先数每个域名出现几次
var hostCount = {};
for(i=1; total; 1){
	var h = util.hostOf(list[i]);
	var c = hostCount[h]; if(c === null) c = 0;
	hostCount[h] = c + 1;
}
//运行时按出现次序编号
var hostSeen = {};
var dirFor = function(url){
	var host = util.hostOf(url);
	var seen = hostSeen[host]; if(seen === null) seen = 0;
	hostSeen[host] = seen + 1;
	if(hostCount[host] > 1 && seen > 0) return util.join(root, label ++ "_" ++ (seen+1));
	return root;
}
```

---

## 15. 开工顺序（照这个走，别跳）

1. `cli --help` + 探针脚本 → 把 §1.1 那张表填满；
2. 复制 `assets/cli-gui-skeleton/`，改名（README 里有改名清单）；
3. 先写 `cli.aardio` 的 `buildArgs`，在 `selftest_lib.aardio` 里**断言精确参数**；
4. 写 `cli.aardio` 的 `run`，用真实目标跑通，断言"退出码 0 **且产物存在**"；
5. 再写 `runner.aardio`（线程 + 攒批 + 收尾必发 `wcDone`）；
6. 最后才画界面，把控件一个个接到 `collect()` / `apply()`；
7. 跑 §12 的七层验证，第 6、7 层别省。

**顺序颠倒的代价**：先画界面再发现 CLI 会卡在交互提示，前面的布局全白做。
