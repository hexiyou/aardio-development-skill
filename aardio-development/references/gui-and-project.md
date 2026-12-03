# 界面与工程组织

aardio 的界面是**纯 Win32 控件**，写法是把控件属性写成一张表交给 `win.form`。
IDE 设计器生成的 `/*DSG{{*/ ... /*}}*/` 块可以手改，改完设计器仍能识别（保持块内格式）。

---

## 1. 主窗口骨架

```aardio
import win.ui;

/*DSG{{*/
var winform = win.form(text="我的工具";right=780;bottom=520)
winform.add(
	logBox={cls="listbox";left=12;top=12;right=768;bottom=418;bgcolor=0xFFFFFF;
	        anchors={left=1;top=1;right=1;bottom=1};edge=1;items={};vscroll=1;z=1};
	btnRun={cls="button";left=244;top=432;right=374;bottom=466;text="开始";z=2}
)
/*}}*/

winform.show();
return win.loopMessage();
```

- `/*DSG{{*/` 与 `/*}}*/` 是设计器的锚点，不要删；里面保持「一个控件一行/一段」，避免设计器解析失败。
- `add(...)` 的参数**必须是「名字 = 属性表」的形式**，`cls` 小写。直接塞一张匿名表
  （`add({cls="edit";...})`）**不报错**，但控件不会被创建，后面 `winform.edtXxx` 得到 null，
  在别处一用就崩——这类「控件不存在」的问题先看 add 的写法。
- `add` 之后要取引用的，全都要显式赋给局部变量，别指望自动生成：
  `var edtLog = winform.edtLog;`（漏掉一个，插件的静态检查也发现不了）。
- `z` 决定叠放次序，必须唯一。
- 以 `win.loopMessage()` 结尾把消息循环交给系统；**不要自己写 while 循环**。

## 1.1 窗口缩放与控件自适应（`anchors`）

**这是 aardio GUI 最容易做错、也最容易被误解的一处。**

### 1.1.1 不写 `anchors` 不等于「位置固定」

直觉是「没设锚定，控件就待在原地」。**错。** 默认行为是**位置按窗口比例放大、尺寸不变**，
所以窗口一放大，控件就四散错位、互相压住，看起来像布局被毁了。

源码依据（`lib/win/ui/_.aardio`，WM_SIZE 处理）：

```aardio
//① 默认所有控件都进自动调整表（第 2064 行，autoResize 默认 null）
if( (opt.autoResize === null) || (opt.autoResize) )
    owner._ctrlAutoResize[ctrl.hwnd] = ctrl;
```

```aardio
//② 没设 dl 时走这条（第 578 行）：位置按比例缩放，宽度不缩放
if( ctrl[["dl"]] ){ ... } else l = defCtrl.left * scaleX ;
//                             ^^^^^^^^^^^^^^^^^^^^^ 就是错位的根源
```

所以**每个要参与布局的控件都必须显式给 `anchors`**，哪怕只是 `{left=1;top=1}`。

### 1.1.2 四个字段的精确语义

`anchors={left=;top=;right=;bottom=}` 被原样存成控件上的 `dl/dt/dr/db`，
计算逻辑在 `_.aardio` 第 570~620 行。**值只有两类：`1` 和 `<1 的小数`，含义完全不同。**

| 字段 | 值 | 计算式 | 含义 |
| --- | --- | --- | --- |
| `left` | `1` | `l = 设计left * dpiScale` | 左边界**像素固定**，不随窗口动 |
| `left` | `0.016` | `l = 父.left + 父.width * 0.016` | 左边界 = **父宽度的 1.6%** |
| `top` | `1` | `t = 设计top * dpiScale` | 上边界**像素固定** |
| `right` | `1` | `r = 父.right - (设计父right - 设计ctrl.right) * dpiScale` | **右边距固定像素** |
| `right` | `0.1` | `r = 父.right - 父.width * 0.1` | 右边距 = **父宽度的 10%** |
| `bottom` | `1` | 同 right | **底边距固定像素** |
| `bottom` | `0.067` | 同 right | 底边距 = **父高度的 6.7%** |

推论（很关键）：

- **只给 `left`/`top`、不给 `right`/`bottom`** → 宽高都**保持设计值**，只有位置动；
- **给 `right=1`** → 控件被横向拉伸（右边界贴住窗口右侧）；
- **给 `bottom=1`** → 控件被纵向拉伸；
- **给了 `right` 却没给 `left`**（比如 `{top=1;right=1}`）→ 宽度不变、整体贴右边，
  这是「右列贴右」的正确写法，不是「只给 left 就固定」。

### 1.1.3 三种典型配法

```aardio
//A. 钉死不动（小控件、按钮、标签）
anchors={left=1;top=1}

//B. 贴着窗口边、四边一起伸缩（日志框、主文本区）
anchors={left=1;top=1;right=1;bottom=1}

//C. 底部工具条：左边固定、贴底
anchors={left=1;bottom=1}
```

### 1.1.4 两列分栏：只能用小数比例

> 只适用于「一条分界线」。分栏里还要摆成组控件时，看 1.1.9 / `gui-styling.md` §7，别用小数硬撑。

`anchors` 没有「按比例分栏」的开关，想把左列宽度做成窗口宽度的 48.8%、
右列占剩下的部分，就得用小数（**设计坐标 ÷ 设计客户区尺寸**）：

```aardio
//设计客户区 1000 x 712，左列占 x=16..488，右列占 x=508..984
lblSites  ={...;anchors={left=1;     top=1; right=0.512}}   //右边界 = W - 0.512W = 0.488W
lblOpts   ={...;anchors={left=0.508; top=1; right=1}}       //左边界 = 0.508W，右边距 16px
logBox    ={...;anchors={left=1; top=1; right=1; bottom=1}}
```

| 目标 | 换算 |
| --- | --- |
| 左边界在 x 处 | `left = x / 设计宽` |
| 右边界在 x 处 | `right = (设计宽 - x) / 设计宽` |
| 上边界在 y 处 | `top = y / 设计高` |
| 底边界在 y 处 | `bottom = (设计高 - y) / 设计高` |

### 1.1.5 两个必踩的坑

**坑 1：把 `right=0.016` 当成「右边距 16px」。**
`0.016` 是「父宽度的 1.6%」。实测 1920 宽的窗口，边距从 16px 变成 **31px**，
贴边控件会一起往里缩。**要固定像素边距只能写 `1`**（`1` 走的是 `父.right - 设计右边距`）。

**坑 2：以为「不写 `left` 就默认固定」。**
不写 `left` = 按 `scaleX` 缩放，窗口放大 1.9 倍，控件左边界也放大 1.9 倍。

### 1.1.6 配一个最小尺寸，否则缩小会重叠

小数比例分栏时，右列里那些**宽度固定**的输入框是按比例左移的；窗口比设计尺寸还窄时
它们就会互相挤压重叠。用官方库钉住下限：

```aardio
import win.ui.minmax;        //★不 import 的话 winform.minmax 是 null，运行到那行才炸
...
winform.minmax(1000, 712);   //设计客户区尺寸；之后窗口最小就是这个大小
```

`minmax` 内部会做 DPI 换算和 `AdjustWindowRectEx`，传**客户区**尺寸。

### 1.1.7 设计器会覆盖手写的 `anchors`
`/*DSG{{*/ ... /*}}*/` 块由设计器维护。**在设计器里改完保存，小数锚定会被改写成勾选值（1）**，
分栏比例就没了。所以：

- 要么别用设计器改这个界面；
- 要么改完重新按 1.1.4 的公式把小数补回去；
- 要么干脆用「左列固定宽度 + 右列贴右」这种纯 `1` 的方案，牺牲一点分栏比例。

### 1.1.8 怎么验（不要只靠眼看）

用 `EnumChildWindows` 抓所有控件的客户区矩形，在三种尺寸下各抓一遍做对比：

```python
# 初始 → ShowWindow(SW_MAXIMIZE) → SetWindowPos(1400x900)
# 断言：日志框宽高都变大、右边距/底边距不变、左右两列不重叠、
#       所有控件都在客户区内、反复最大化/还原后回到原位（不漂移）
```

实测数据（WebClone GUI，41 个控件）：

| 场景 | 客户区 | 日志框 |
| --- | --- | --- |
| 初始 | 1001 x 713 | 968 x 276 |
| 最大化 | 1920 x 1017 | 1887 x 580 |
| 拖到 1400x900 | 1384 x 861 | 1351 x 424 |
| 三次最大化/还原后 | 1000 x 712 | 967 x 275（差 1px 是边框，不漂移） |

比例验算：1484 宽时左列右边界实测 724，`0.488 × 1484 = 724`；右列左边界 753，`0.508 × 1484 = 754`。

### 1.1.9 什么时候「不该」用小数 anchors

小数是**父尺寸的百分比**，不是像素：位置按比例放大、**宽度不变**。所以它只适合表达
「一条分界线」（两列分栏的边界），**不适合摆一组控件**。

WebClone GUI 的实测（设计 1000 宽 → 最大化 1920）：

| 控件 | 设计 x | 最大化后实测 x | 结果 |
| --- | --- | --- | --- |
| 第 1 个按钮 | 32 | 57~61 | 边距翻倍 |
| 第 2 个按钮 | 160 | 307 | 与上一个间隔 246px（设计只有 8px） |
| 第 3 个按钮 | 278 | 537 | 同上 |

一组本该紧贴的按钮被均匀拉散，视觉上就是「布局碎了」；同一份比例配置在多次 resize 后
还会差几像素（61 vs 57、534 vs 537），说明它也不是像素精确的工具。

**判据**：界面上有「卡片 + 成组按钮 + 数字行」这类结构时，直接放弃 `anchors`，
改用 `winform.preadjust` 按设计坐标一次性重排。做法、时序依据和四类算子见
`gui-styling.md` §7（`preadjust` 在 `_.aardio:697`，早于 `redraw():704`；
而 `onSize` 是 `adjust` 的别名，在 `:713`，晚于重绘 → 会留残影）。

## 2. 控件与事件

| 控件 `cls` | 常用属性 | 常用事件 |
| --- | --- | --- |
| `button` | `text`、`disabled` | `oncommand(id, event)` |
| `edit` | `text`、`edge`、`disabled` | `oncommand` |
| `static` | `text`、`transparent` | — |
| `listbox` | `items`、`vscroll` | `oncommand` |
| `checkbox` | `checked` | `oncommand` |

要圆角、悬停色、图标、选中态换字形时，以上四种交互控件换成 `plus`（`notify=1` 才有
`oncommand`；复选框/单选的点击与 `radioGroup` 互斥由框架自动处理），卡片底用 `bkplus`。
完整写法见 `gui-styling.md` §3、§4。

**`edit` 控件只认 CRLF**：把磁盘上的文本（通常是 LF）直接塞进 `edit.text`，
整个内容会挤成一行，`\n` 全部失效。多行只读框（日志、配置预览）必须先归一化：

```aardio
var toCrlf = function(t){
	if(!t) return "";
	var out = [], start = 1, len = #t;
	while(start <= len){
		var pos = ..string.indexOf(..string.slice(t,start,len), '\n');
		if(!pos){ ..table.push(out, ..string.slice(t,start,len)); break; }
		var line = ..string.slice(t,start,start + pos - 2);
		if(..string.right(line,1) == '\r') line = ..string.left(line,#line - 1);
		..table.push(out, line);
		start = start + pos;
	}
	return ..string.join(out, '\r\n');
};
```

反向问题：从 `edit.text` 取出来的是 CRLF，写 JSON / 存文件前要 `string.replace(s, '\r\n', '\n')`，
否则 `string.load` 回来又是 CRLF，反复切换会产生无意义的 diff。
只读多行框记得 `readonly=1;multiline=1;vscroll=1`，否则用户能改、且没有滚动条。

```aardio
winform.btnRun.oncommand = function(id, event){
	winform.btnRun.disabled = 1;
	try{
		doWork();
	}
	catch(e){
		winform.logBox.add("失败：" ++ tostring(e));
	}
	winform.btnRun.disabled = 0;
}

winform.onClose = function(hwnd, message, wParam, lParam){
	//在这里释放线程、关服务，返回 true 才是真的关闭
	if(svc){ svc.stop(); svc = null; }
	return true;
}
```

## 3. 日志面板（最简单的调试手段）

最简单的做法是 `listbox`，适合"几十行、不需要颜色"的调试日志：

```aardio
var logLine = function(msg){
	var ts = ..time().format("%H:%M:%S");
	var n = winform.logBox.add("[" ++ ts ++ "] " ++ tostring(msg));
	winform.logBox.ensureVisible(n);      //自动滚到底
}
```

- 永远用 `tostring(msg)` 包一层，错误对象也能打；
- 多行错误压成一行再进状态栏：先按行拆（别用 `string.split`，见 `language-pitfalls.md` §28），取第一个非空行；
- 定时刷新状态栏用 `winform.setInterval(fn, 1000)`，**不要在界面线程 sleep 轮询**。

### 3.1 要彩色 / 要上千行：换 `richedit` + 三条硬结论

`listbox` 上限低、不能上色。日志量大或要分级着色（错误红、成功绿）时用 `richedit`。
实测结论（`test/selftest_logbox.aardio`，2000 行 × 106 字符）：

| 结论 | 数据 | 该怎么做 |
| --- | --- | --- |
| **追加次数才是性能开关** | 逐行 `appendText` 2672ms；50 行攒一批 110ms（**快 21 倍**） | 把连续同色的行用 `string.join(parts,'\r\n')` 合成一次 `appendText` |
| **`limit` 管不住膨胀** | 新建 richedit 的 `EM_GETLIMITTEXT` 只有 32767，但 `appendText` 走 `EM_REPLACESEL` 不受约束（实测灌到 21.4 万字符仍在增长） | 别指望 `limit` 防截断；自己记字符数 |
| **按行裁头是负优化** | 删头部比不删慢 **1.5~2.2 倍**（要重排整段） | 超长会话直接 `text = ""` 整体清空（O(1)），写一行"完整日志见文件" |

三个必须记住的细节：

```aardio
//① appendText 只移动插入点，不滚动视图 → 只读框会停住不动
winform.logBox.setSel(-1);
winform.logBox.scroll(7/*_SB_BOTTOM*/);

//② 追加前若有选区会留下高亮 → 追加完清掉选区
winform.logBox.setSel(-1);

//③ 清空日志时自己的计数器要一起归零，否则下次追加立刻误判超限
winform.logBox.text = "";
logChars = 0;
```

另外 `richedit.getLength()` **返回两个值**（第二个是内部结构体），
别写成 `tostring(c.getLength())`，见 `language-pitfalls.md` §30。
`richedit` 的 `getLength()` 把换行算 **1** 个字符（`edit` 算 2）。

完整落地写法（含颜色映射、批量合并、上限兜底）见 `cli-wrapper-gui.md` §8。

## 4. 定时器与线程的边界

```aardio
winform.setInterval(refreshStat, 1000);   //界面线程定时器，1 秒
```

界面线程只做三件事：读总线 → 更新控件 → 转发用户操作。
耗时活（抓屏、编码、网络）全部在库内部的线程里；界面通过 `thread.table` 读状态。
**不要在线程里碰 `winform`**，要更新界面就置标志让定时器去读。

## 5. `.aproj` 工程文件

```xml
<?xml version="1.0" encoding="utf-8"?>
<project ver="10" name="MyTool" libEmbed="true" ui="win" output="MyTool.exe"
         CompanyName="aardio" FileDescription="说明" publishDir="/dist/">
	<file name="main.aardio" path="main.aardio"/>
	<folder name="网页资源" path="web" embed="false"/>
	<folder name="测试脚本" path="test" embed="false"/>
</project>
```

- `embed="true"` 的目录会作为**资源文件**打包，运行时用 `/web/index.html` 这类路径 `string.load`；
- `embed="false"` 的目录（网页、测试、工具）不打包，调试期照常可用；
- `libEmbed="true"` 表示 `lib/` 也打包进去；
- 输出目录由 `publishDir` 决定，发布产物落在 `dist/`；
- 不要在 `.aproj` 里写 XML 注释 —— IDE 会重写这个文件，注释和手改的属性可能丢失，说明写到 README。

## 5.1 把文件编进 EXE：`$` 包含操作符（首页白屏就查这里）

**发布后读不到网页/资源，是这个语言最高频的"本地能跑、exe 不行"问题。**

根因：路径以单个 `/` 开头表示「应用程序基准目录」——开发时是工程根目录，
**发布后变成 EXE 所在目录**。此时 `web/` 并不在 EXE 旁边，`string.load` 自然失败。

正确做法是把文件**编译期**嵌进去：

```aardio
var _page = $"/web/index.html";          //主程序自己的资源：工程根 / EXE 目录
var _opt  = $"?/web/optional.css";       //开头加 ?：文件不存在时返回 null，而不是编译报错

var _libPage = $"?~/lib/dxgi/web/index.html";  //库自带的资源：按"库搜索根"找
```

实测行为（IDE 2026-12 版）：

| 写法 | 编译期去哪找 | 说明 |
| --- | --- | --- |
| `$"/web/a.html"` | 应用程序基准目录（开发时工程根，发布时 EXE 目录） | 只认宿主，库拷到别的工程就失效 |
| `$"~/lib/<name>/web/a.html"` | 库搜索根：工程 `lib\` → 安装目录 `lib\` → 用户库 | **库自带资源必须用这个** |
| `$"?..."` | 同上，但文件缺失时给 `null` | 让"没有页面的工程"也能编译 |

`~` 只在**编译期**有意义：运行时 `io.fullpath("~")` 会得到一个名为 `~` 的普通子目录，别拿去读文件。

- 路径以 `/` 开头 = 应用程序基准目录（开发时工程根；发布后 EXE 目录，但编译期已固化，无关）；
- `$` 是**原样二进制嵌入**，不会编译 aardio 源码 —— 嵌源码请用内嵌资源目录 + `string.load`；
- **已被 `$` 包含的文件不要再放进 `embed="true"` 目录**，否则同一份文件嵌两次，EXE 白胖。

改完要**重新发布**才生效；IDE 里按 F5 每次都会重新编译，所以开发时感觉不到差别。

如果确实要读内嵌资源目录（`embed="true"`）的文件，才需要双兜底：

```aardio
var candidates = { "/web/index.html" };                 //发布后的资源路径
var abs = ..io.fullpath("/web/index.html");             //IDE 调试时的硬盘路径
if(abs) ..table.push(candidates, abs);
for(i=1;#candidates;1){
	if(..io.exists(candidates[i], 0)){ s = ..string.load(candidates[i]); break; }
}
```

判断到底哪条路生效，最直接的办法：把 exe **单独**复制到一个空目录运行，
功能还正常就说明真的嵌进去了。

## 6. 用户库的组织方式

```
lib/myapp/_.aardio         索引：import 各模块 + namespace myapp;
lib/myapp/core.aardio      必须含 class core{...}
lib/myapp/server.aardio    必须含 class server{...}
```

索引文件的作用是「一次 import 拿到整包」，同时给 IDE 补全提供根名字：

```aardio
//lib/myapp/_.aardio
import myapp.core;
import myapp.server;
namespace myapp;
```

拆库的判断标准：**这段代码离开当前界面还能用吗？**
能用 → 进 `lib/`；只有当前窗口会用 → 留 `main.aardio`。
本案例的硬约束就是：`main.aardio` 只放界面 + 启停转发，DXGI 全部在 `lib/dxgi/` 下，
这样整个目录能原样拷到下一个工程。

## 7. intellisense 注释

库文件末尾加一段，IDE 里悬停和补全就有说明：

```aardio
/**intellisense()
myapp.core = 一句话说明这个类是什么。
myapp.core(.(a,b) = 构造参数说明。
!myapp_core.run(__/*参数说明*/) = 方法返回值说明。
!myapp_core.name = 属性说明。
end intellisense**/
```

规则：类用 `myapp.core`，实例成员用 `myapp_core.xxx`（下划线代替点）。
它只是注释，写错不影响运行，但**一旦写错 IDE 补全就消失**，容易误判成"库没加载"。

## 8. 单实例与启动参数

```aardio
import process;
if(..process.exist("MyTool.exe", 2)){       //已有实例
	..win.msgbox("程序已在运行");
	return;
}
```

命令行参数用 `.._ARGV`（表，`_ARGV[1]` 起为参数）。
aardio 从 IDE 运行时 `_ARGV` 是空表，不要用它判断"是否被双击运行"。

## 9. 关窗即退出的陷阱

默认关闭主窗口后，如果还有线程在跑，进程可能残留。
标准收尾：在 `onClose` 里停掉所有线程与网络，再 `return true`。
如果线程需要时间退出，先置 `closed` 标志、`sleep` 一小会儿再返回，
否则用户会看到「窗口关了但 exe 还在任务管理器里」。
