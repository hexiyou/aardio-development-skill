# 窗口美化手册（无边框标题栏 / 卡片 / plus 皮肤 / 图标 / 字体 / 布局时机）

把「能用」的 aardio 界面做成「像现代桌面软件」的样子，实际只有五件事：
**标题栏自绘、底色分层、控件换 plus、图标用字体、字体逐个写**。
再加一件几乎所有人都会踩的事：**布局时机**。

本文所有结论都在 aardio 2026-12 版（`H:\Extra\aardio-202612`）实测过，
样板工程是 `aardio-WebClone-GUI`（1000×760，51 个控件，含复选框/单选/进度/日志）。

---

## 0. 先判断值不值得

| 情况 | 建议 |
| --- | --- |
| 内部小工具、几十行、用完就扔 | 不要美化。原生 `win.form` + `button` 半天就能交付 |
| 会被别人用、要发出去、界面是产品的一部分 | 值得，且必须一次做对（下面整套 ≈ 250 行代码） |
| 已经有界面，只想「好看一点」 | 只做 §1 标题栏 + §2 配色，收益 80%，成本 20% |

美化的**主要风险不是难看，是布局散架**（§7）和**文字发虚**（§6）。
这两件事的排查成本远高于写皮肤本身。

---

## 1. 无边框窗口 + 自绘标题栏（`win.ui.simpleWindow`）

### 1.1 三步接入

```aardio
import win.ui.minmax;          //winform.minmax 需要
import win.ui.simpleWindow;    //标题栏（内部已 import shadow / resizeBorder / plus / minmax）
import fonts.fontAwesome;      //如果要用字体图标

/*DSG{{*/
var winform = win.form(text="我的工具";right=1000;bottom=760;
	bgcolor=0x1E2A38;          //★这个颜色就是标题栏底色
	border="none";             //★必须是 none，不要用「隐藏标题栏 + resizable」
	font=LOGFONT(h=-13;name='Microsoft YaHei UI'))
winform.add(
bgBody={cls="bkplus";left=0;top=48;right=1000;bottom=760;bgcolor=0xF5F7FA;z=1};
/* 其余控件 top 一律从 48 起 —— 上面 48px 是标题栏的地盘 */
)
/*}}*/

var shell = win.ui.simpleWindow(winform, -14, 46, 46, 48);
//                                          ^字号 ^按钮宽 ^按钮高 ^标题栏高
```

构造函数签名（`lib/win/ui/simpleWindow.aardio:11`）：

```aardio
ctor(winform, fontSize, width=33, height=27, theight)
// theight 省略时 = height*2；fontSize 省略时 Win10+ 为 -10，旧系统 -12/-14
```

它做的事（读源码比读文档快）：

| 行 | 动作 | 你需要知道的 |
| --- | --- | --- |
| `:14` | `modifyStyle` 去掉 `WS_BORDER / WS_DLGFRAME / WS_SIZEBOX` | 所以 DSG 里写 `border="none"` 才一致 |
| `:21-50` | Win10+ 用 **Segoe Fluent Icons**（自动退化 Segoe MDL2 Assets），旧系统用 Marlett | 字形码是软微私有区，别自己换成 FontAwesome |
| `:61-64` | 加 `titlebarClose`、`titlebar`（透明 plus，`z=4`，`anchors=top/left/right`） | `titlebar` 铺满标题栏左半部分 |
| `:91,126` | 只有窗口带 `WS_MAXIMIZEBOX`/`WS_MINIMIZEBOX` 才创建 max/min 按钮 | 想禁止最大化就别给这两个样式 |
| `:110` | 给**窗体**挂 `adjust` 回调，切换 max↔restore 图标 | 所以**不要**自己再占用 `winform.adjust`（见 §7.5） |
| `:152` | `win.ui.shadow(targetForm,65,10)` | 阴影 + 拖边缘改大小，**不用再单独调用 shadow** |
| `:153` | `win.ui.minmax(targetForm)`（无参） | 副作用：**最小尺寸被钉成当前窗口尺寸**，见 §1.4 |
| `:168` | 100ms 后若没显式 skin，按标题栏底色亮度自动选 dark/light 皮肤 | 见 §1.3 |

### 1.2 顶部 48px 是「预留区」，不是客户区

标题栏控件画在窗口背景之上，`top=0..48` 这块**不能放其它有句柄的控件**，
否则会盖住标题栏（官方 `details` 注释明说；要避免就用 `win.ui.simpleWindow3`，
它用 `orphanWindow` 悬浮，不被遮挡）。

所以：**所有业务控件的 `top` 都从 48 开始**，DSG 里窗口高度 = 客户区 + 48。

```aardio
winform.minmax(1000, 760);   //★传窗口尺寸（含 48），不是 712 的客户区
```

### 1.3 标题栏配色与按钮皮肤

```aardio
var shell = win.ui.simpleWindow(winform, -14, 46, 46, 48);

//① 整条按钮栏先套一套统一皮肤（同 plus 的 skin 语法）
shell.skin({
	background = {hover = 0x2EFFFFFF; active = 0x4DFFFFFF; default = 0x00FFFFFF};
	color      = {hover = 0xFFFFFFFF; active = 0xFFFFFFFF; default = 0xFFFFFFFF};
});

//② 关闭按钮单独改红底（必须在 shell.skin 之后，否则被覆盖）
shell.titlebarClose.skin({
	background = {hover = 0xFFE81123; active = 0xFFF1707A; default = 0x00FFFFFF};
	color      = {hover = 0xFFFFFFFF; active = 0xFFFFFFFF; default = 0xFFFFFFFF};
});

//③ 标题文字
shell.titlebar.font = ::LOGFONT(h=-15;name='Microsoft YaHei UI';weight=600);
shell.titlebar.textPadding = {left = 20; top = 14};   //默认 {left=15;top=4}，在 48px 里会顶到上边
shell.titlebar.text = "我的工具";

//④ ★argbColor 必须写在所有 skin() 之后
shell.titlebar.argbColor = 0xFFFFFFFF;
```

`argbColor` 的顺序陷阱有源码依据（`simpleWindow.aardio:210`）：

```aardio
skin = function(style){
	...
	this.titlebar.argbColor = this.titlebarClose.argbColor;   //← 用关闭按钮的图标色覆盖标题色
	this.titlebar.redraw();
}
```

所以「先设颜色、后调 skin」= 颜色被吃掉，标题变成和按钮同色（深色底上直接看不见）。

**关于 100ms 自动 skin**：构造函数里 `setTimeout(...,100)`，只有 `!this.$style`
（即你没调过 `shell.skin`）时才按标题栏像素亮度自动挑 `darkStyle`/`lightStyle`。
你显式调过就不会触发。深色标题栏 + 白字属于「反色」场景，**一定要自己 skin**，
不要依赖自动判断（自动判断取的是关闭按钮左上角像素，控件一多容易取错）。

### 1.4 与 shadow / minmax 的关系（两个副作用）

- **不要**再单独 `win.ui.shadow(winform)`，simpleWindow 已经调过；重复调用会叠两层阴影。
- simpleWindow 内部 `win.ui.minmax(targetForm)` **无参**调用 = 把最小尺寸钉成「当前尺寸」。
  如果你的窗口在 `show()` 前改过大小，最小尺寸会跟着变。所以自己再调一次：
  `winform.minmax(1000, 760)`（`import win.ui.minmax;` 不能省，否则 `minmax` 是 null，运行到那行才炸）。
- `border="none"` 的窗口**没有**系统标题栏消息，拖动/双击最大化由 simpleWindow 的
  `titlebar.onMouseDown → targetForm.hitCaption()` 转发；要自己做就调
  `winform.hitCaption() / hitMax() / hitMin() / hitClose()`，**不要**自己算鼠标位移。

### 1.5 验收标准

- 标题栏能拖、能双击最大化、右上三个按钮位置正常、关闭按钮悬停变红；
- 窗口四边能拖大（阴影区），拖的时候不闪；
- 最大化后标题栏高度**不变**（48px），按钮跟着右边走（`anchors={top=1;right=1}` 是它自己加的）；
- 任务栏预览、Aero Snap（拖到屏幕边缘）正常 —— 这几条都由 shadow 保证，别自己重写。

---

## 2. 配色系统：两套颜色写法，混了就出错

| 用途 | 格式 | 例子 | 谁用 |
| --- | --- | --- | --- |
| **COLORREF** `0x00BBGGRR` | 不带 alpha，**R 和 B 是反的** | `0x00DF6C2D` = RGB(45,108,223) | `win.form(bgcolor=)`、`static/edit/richedit/progress` 的 `color` / `bgcolor` |
| **ARGB** `0xAARRGGBB` | 带透明度，A=00 表示全透明 | `0xFF2D6CDF`、`0x00FFFFFF` | `plus.skin()` 的 `background/color/border/iconColor` |
| **`bkplus.bgcolor` 两者都收** | 6 位当 COLORREF 自动反转，8 位当 ARGB 原样用 | `0xF5F7FA` → RGB(250,247,245) | 卡片底、竖条、底板 |

最省事的记法：**`skin()` 里的颜色按 `#RRGGBB` 顺读；`bgcolor`/`color` 属性按 `BGR` 倒读。**

### 2.1 ★窗口底色是 COLORREF，写反了颜色就不对

```aardio
win.form(bgcolor=0x1E2A38)      //以为是"深蓝灰 #1E2A38"
```

实测画出来是 **RGB(56,42,30) 暖深灰**（`0x1E2A38` 被当 COLORREF 解释：R=0x38, G=0x2A, B=0x1E）。
想要真正的 `#1E2A38` 必须写 `0x382A1E`。本项目在 1000×760 下采样标题栏像素确认过：

```
final_normal.png @ (400,20) = (56, 42, 30)      //0x1E2A38 作为 COLORREF
```

这个偏差**不难看，但和设计稿不一致**，而且很难自己发现（深色差一点点肉眼分辨不出）。
改之前先用 `PIL.Image.getpixel` 采一次标题栏像素。

### 2.2 `bkplus.bgcolor` 会自己判断（源码 `lib/win/ui/ctrl/bkplus.aardio:31-36`）

```aardio
if(tParam.bgcolor!==null){
	if(!(tParam.bgcolor & 0xFF000000)){                       //没有 alpha 字节 = 当 COLORREF
		this.backgroundColor = ..gdi.rgbReverse(tParam.bgcolor) | 0xFF000000;
	}
	else this.backgroundColor = tParam.bgcolor;                //有 alpha = 当 ARGB，原样用
}
```

所以 `bkplus` 写 `0xF5F7FA` 得到 RGB(250,247,245)（浅暖灰），**和 `win.form` 的行为不一样**。
同一份色板抄到这两处时，窗口那一个要自己 `rgbReverse`（即 R/B 互换），否则差一个色阶。

深色标题栏 + 浅色主体的完整色板（实测协调，可直接抄）：

```aardio
标题栏底      0x1E2A38      //COLORREF，实际是 RGB(56,42,30) 暖深灰；要 #1E2A38 写 0x382A1E
主体底        0xF5F7FA      //bkplus，反转为 RGB(250,247,245)
卡片底        0xFFFFFF
卡片描边      0xE4E9F2      //1px，radius 10
主色（蓝）    0x2D6CDF      hover 0x3C7BEA  active 0x1F55B8    //skin 用 ARGB，顺读
主文字        0x2A3B4D
次文字        0x6B7688
弱文字/提示   0x8A94A6
错误/停止     0xD64545
成功          0x2E7D32
分隔线        0xE4E9F2
```

---

## 3. 卡片：`bkplus` 是唯一正确选择

`bkplus` 是**无窗口的直绘背景控件**（`onlyDirectDrawBackground`），支持圆角、边框、直接写 `text`，
最适合当卡片底和竖条：

```aardio
card={cls="bkplus";left=16;top=60;right=488;bottom=418;
      bgcolor=0xFFFFFF;
      border={color=0xE4E9F2;width=1;radius=10};
      z=2};
bar ={cls="bkplus";left=32;top=76;right=36;bottom=94;
      bgcolor=0x2D6CDF;border={radius=2};z=6};   //标题前的 4px 蓝色竖条
```

要点：

- `z` 必须唯一，卡片要压在 `bgBody` 之上、控件之下（`z` 递增即可）；
- `bkplus` **没有句柄**，所以不会被标题栏遮挡，也不受 `anchors` 之外的重绘问题影响；
- 卡片内的 `static` 要把 `bgcolor` 写成**卡片色**，否则是难看的灰块
  （`static` 不会自动透明；也可以用 `transparent=1`，但深色/圆角场景下直接写颜色更稳）；
- 想给卡片做「标题 + 右侧说明」，说明标签用 `align="right"` 钉在卡片右边，
  重排时跟着 `c1r` 走（§7.4）。

---

## 4. 用 `plus` 取代 button / checkbox / radiobutton

原生的 `button/checkbox/radiobutton` 无法改圆角、无法改悬停色、图标只能用 BMP。
`plus` 是一个自绘的通用控件，**一套 skin 覆盖三种角色**。

### 4.1 换控件的机械步骤

| 原控件 | 换成 | 必加的属性 |
| --- | --- | --- |
| `button` | `cls="plus"` | `notify=1`（否则没有 `oncommand`） |
| `checkbox` | `cls="plus"` | `notify=1` + `iconText`（空心框）+ `textPadding={left=24}` |
| `radiobutton` | `cls="plus"` | `notify=1` + `iconText` + `radioGroup="<组名>"` |

`notify=1` 不是可选项：plus 默认把鼠标消息吃掉，不 notify 就永远收不到点击。

### 4.2 skin 的完整状态表

```aardio
ctrl.skin({
	background = {default=;hover=;active=;disabled=;};   //填充
	color      = {default=;hover=;active=;disabled=;};   //文字
	iconColor  = {default=;hover=;active=;disabled=;};   //图标
	border     = {default={radius=;color=;width=};hover={...};active={...}};
	scale      = ...;                                     //整体缩放，一般不用
	checked    = {iconText=;color={...};iconColor={...};} //★选中态单独一套
});
```

三套现成皮肤（WebClone 项目实测）：

```aardio
//主操作：实心蓝
var skinPrimary = function(ctrl){
	ctrl.skin({
		background = {default=0xFF2D6CDF;hover=0xFF3C7BEA;active=0xFF1F55B8;disabled=0xFFE9EDF5};
		color      = {default=0xFFFFFFFF;hover=0xFFFFFFFF;active=0xFFFFFFFF;disabled=0xFFA9B3C4};
		border     = {default={radius=7}};
	});
}

//次要操作：白底细描边，悬停变淡蓝
var skinGhost = function(ctrl){
	ctrl.skin({
		background = {default=0xFFFFFFFF;hover=0xFFF1F5FD;active=0xFFE4EDFB;disabled=0xFFFAFBFD};
		color      = {default=0xFF3D4A5C;hover=0xFF2D6CDF;active=0xFF1F55B8;disabled=0xFFAAB4C4};
		border     = {
			default = {radius=7;color=0xFFDCE3EE;width=1};
			hover   = {radius=7;color=0xFF9FBCEC;width=1};
		};
	});
}

//停止/危险：红字淡红底
var skinDanger = function(ctrl){
	ctrl.skin({
		background = {default=0xFFFFF7F7;hover=0xFFFDECEC;active=0xFFF9DADA;disabled=0xFFFAFBFD};
		color      = {default=0xFFD64545;hover=0xFFC32E2E;active=0xFFAD2323;disabled=0xFFAAB4C4};
		border     = {default={radius=7;color=0xFFF3CDCD;width=1};hover={radius=7;color=0xFFE39C9C;width=1}};
	});
}
```

`border` 的 `hover` 只写要变的部分（这里 radius 必须重复写，否则悬停时圆角丢失）。

### 4.3 复选框 / 单选框

```aardio
//复选框：空心方框 → 打勾方框
var skinCheck = function(ctrl){
	ctrl.skin({
		color     = {default=0xFF3D4A5C;hover=0xFF2D6CDF;active=0xFF1F55B8;disabled=0xFFAAB4C4};
		iconColor = {default=0xFF9AA6B8;hover=0xFF2D6CDF;disabled=0xFFC6CEDB};
		checked = {
			iconText = '\uF046';                                  //★选中态换字形
			color    = {default=0xFF2D6CDF;hover=0xFF1F55B8;disabled=0xFFAAB4C4};
			iconColor= {default=0xFF2D6CDF;hover=0xFF1F55B8;disabled=0xFFC6CEDB};
		};
	});
}

//单选框：空心圆带点 → 实心圆点
var skinRadio = function(ctrl){
	ctrl.skin({
		color     = {default=0xFF3D4A5C;hover=0xFF2D6CDF;active=0xFF1F55B8};
		iconColor = {default=0xFF9AA6B8;hover=0xFF2D6CDF};
		checked = {iconText='\uF192'; color={default=0xFF2D6CDF;hover=0xFF1F55B8};
		           iconColor={default=0xFF2D6CDF;hover=0xFF1F55B8}};
	});
}
```

- **点击选中是自动的**：`lib/win/ui/tracker.aardio` 的 `_WM_LBUTTONUP` 里会
  `state.checked = !state.checked`，不用自己写 `oncommand` 去翻转；
- **翻转发生在回调之前**（`tracker.aardio:85` 先翻、`:91` 才 `oncommand`）→
  **`oncommand` 里绝对不要再翻一次**，翻两下等于没翻，`config` 还会白写一遍。
  本项目踩过：加了手动翻转后点复选框，**点击前后控件区域像素差 0.00**（看起来"点不动"），
  在 oncommand 里 `string.save` 一下才发现读到的 `checked` 已经是新值；
- **单选互斥也是自动的**：同一 `radioGroup` 的控件由 tracker 分组，点一个自动取消其它；
- 但**业务逻辑**要自己挂 `oncommand`，且用 `ctrl.checked` 读值（`checked` 是 0/1）。

### 4.4 图标 + 文字的排版

plus 的图标不是「图片」，是**图标字体 + padding** 摆出来的，所以字号和内边距要手调：

```aardio
btn={cls="plus";text="用记事本打开";
     align="left";                                    //文字在控件内左对齐
     font=LOGFONT(h=-12;name='Microsoft YaHei UI');
     iconStyle={align="left";                         //图标也左对齐
                font=LOGFONT(h=-12;name='FontAwesome');//★图标字体单独指定
                padding={left=10}};                    //图标距左边 10px
     iconText='\uF040';
     textPadding={left=26};                           //★文字避让图标的距离
     notify=1;z=10};
```

经验值（1000×760 下实测，`h=-12` 按钮文字）：

| 场景 | `iconStyle.padding.left` | `textPadding.left` | 图标字号 |
| --- | --- | --- | --- |
| 32px 高按钮，图标 + 4 字 | 10 | 26 | -12 |
| 32px 高按钮，图标 + 4 字（偏紧凑） | 12 | 30 | -12 |
| 20px 高复选框 | 3 | 24 | **-14** |
| 22px 高单选框 | 3 | 24 | **-14** |

复选框/单选框用 3/24 是因为字形本身自带空白，`padding` 一大就顶出控件。
**图标字号比文字大 2px 是常态**（方形/圆形符号在小字号下笔画会糊）。

### 4.5 交互陷阱（重要）

| 现象 | 原因 | 解法 |
| --- | --- | --- |
| 自动化点击「没反应」 | plus 不是 native button，**不响应 `BM_CLICK`**；而且**`SendMessage` 派发鼠标消息不保证触发**（见下方实测） | 首选 `PostMessage(WM_LBUTTONDOWN 0x0201)` + `WM_LBUTTONUP 0x0202`，lParam = `y*65536 + x`（控件客户区坐标，鼠标可以停在别处）；备选真实鼠标 |
| `PostMessage` 也没触发 | lParam 不是控件客户区坐标（`PtInRect` 不通过），或漏了 `notify=1` | 用 `GetWindowRect` + `ScreenToClient` 算中心点；补 `notify=1` |
| 点击后「第二次就没反应」、第一次弹过 `RAW CALLBACK ERROR` | 窗口过程异常 aardio 只弹一次框，之后静默失效 | 回调里 `try/catch` 并落日志，见 `gui-and-project.md` §3.2 |
| 点击无回调 | 漏了 `notify=1` | 补上 |
| 选中态不变色 | 只在 `skin.color` 写了颜色，没写 `checked.color` | 补 `checked={...}` |
| 悬停时圆角变方 | `border.hover` 只写了 `color`，漏了 `radius` | 每个状态都把 `radius` 写全 |
| 禁用态是「花」的 | `disabled` 没配色，用了系统默认 | 三套色都要给 `disabled` |
| **运行期按钮该亮起来却一直是灰的、点了没反应** | `ctrl.disabled = on ? 0 : 1` —— 三元真分支是 `0` 会退化，恒为 1（`language-pitfalls.md` §18） | 先折成 0/1：`var d = 0; if(on) d = 1;`，再 `a.disabled = d; b.disabled = 1 - d;` |
| 改完 `disabled` 视觉没跟上（还停在上一次的样子） | plus 是自绘控件，属性变更不保证重绘 | 改完补一次 `ctrl.redraw()`（本项目实测有效，代价可忽略） |

**`SendMessage` 为什么不可靠（实测数据，同一按钮、同一坐标、同一时序）：**

| 观测点（按钮的 `oncommand` 做什么） | `SendMessage` DOWN+UP | `PostMessage` DOWN+UP |
| --- | --- | --- |
| 打开模态对话框（"导出日志" → 另存为） | **两次都没触发**，也没报错 | 两次都触发（鼠标停在屏幕角落） |
| 只改剪贴板 / 界面（"复制全部"） | 两次都触发 | 两次都触发 |
| 真实 `mouse_event`（对照组） | — | 都触发 |

差别在 `oncommand` 的内容：`SendMessage` 是**同步 RPC**，回调里一旦进模态消息循环，
发送侧的行为就不再可控（返回值、后续 UP 消息的派发都可能被推迟/吞掉）。
所以要"点 plus"就统一用 **`PostMessage`**：它不抢焦点、不移动鼠标、不需要窗口前台，
判据只依赖消息序列 + tracker 里的 `PtInRect`（`tracker.aardio:71-95`）。
真实鼠标只在"必须验一遍用户真实操作路径"时用，注意它会抢焦点、可能把窗口拖到前台。

---

## 5. FontAwesome 图标

### 5.1 引入

```aardio
import fonts.fontAwesome;            //库只是把 TTF 注册进进程
...
font=LOGFONT(h=-12;name='FontAwesome')   //在 iconStyle 里指名即可
```

`import` 不能省：它负责把字体文件注册到本进程，否则 `name='FontAwesome'` 会回退成系统字体，
图标位置显示成方框或空白（**不报错**，这是最容易漏的一步）。

**但直接用这个 `import` 有副作用，见 §5.4 —— 只要程序会交付给别人用，就应该用下面那种写法。**

### 5.2 本项目用到的字形（已用 TTF cmap 解析验证存在）

| 码位 | 名称 | 外观 | 用途 |
| --- | --- | --- | --- |
| `\uF096` | `fa-square-o` | 空心方框 | 复选框未选中 |
| `\uF046` | `fa-check-square-o` | 打勾方框 | 复选框选中 |
| `\uF10C` | `fa-circle-o` | 空心圆 | 单选框未选中 |
| `\uF192` | `fa-dot-circle-o` | 空心圆带点 | 单选框选中 |
| `\uF040` | `fa-pencil` | 铅笔 | 编辑 |
| `\uF021` | `fa-refresh` | 循环箭头 | 重新载入 |
| `\uF12D` | `fa-eraser` | 橡皮 | 清空 |
| `\uF115` | `fa-folder-o` | 文件夹 | 打开目录 |
| `\uF0F6` | `fa-file-text-o` | 文档 | 日志 |
| `\uF04B` / `\uF04D` | play / stop | 三角 / 方块 | 开始 / 停止 |

**不要用 `\uF0C8`（`fa-square`，实心方块）当复选框未选中** —— 视觉上就是个占位符，
看起来像「控件没画出来」。同理 `\uF111`（实心圆）当单选未选中也不对。

更多字形码在 `lib/av/video/text.aardio`（官方库自带的一张表）。

### 5.3 自己验证「某个字形到底在不在」

字体缺字形时**不报错**，只画空白或方框，所以必须查 cmap：

```python
# python + fontTools：直接读 TTF 的 cmap，确认码位存在
from fontTools.ttLib import TTFont
f = TTFont(r"H:\Extra\aardio-202612\lib\fonts\FontAwesome.ttf")
cmap = f.getBestCmap()
for cp in (0xF096, 0xF046, 0xF10C, 0xF192):
    print(hex(cp), cmap.get(cp))
```

没有 fontTools 就 `pip install fonttools`；也可以 `grep` 库里引用过该码位的官方示例
（`tools/GUI/fontAwesome.aardio` 有整套对照表）。

### 5.4 ★`import fonts.fontAwesome` 会动别人家的窗口

**症状**：程序一启动，用户故意拖到屏幕外（比如右侧 3/4 在屏幕外）的**终端窗口**
（mintty、某些 console 类）被强行挪回屏幕内、紧贴边缘，而且尺寸也变了（几百像素
的位移 + 1~3 像素的尺寸变化）。记事本之类的普通窗口不受影响 —— 这点最容易让人
误判成"和我的程序无关"。

**根因**：`lib/fonts/_.aardio` 的 `addFamily` 在注册字体后固定执行

```aardio
::Gdi32.AddFontResourceEx(fontPath, 0x10/*_FR_PRIVATE*/, 0);
::PostMessage(0xFFFF/*_HWND_BROADCAST*/, 0x1D/*_WM_FONTCHANGE*/, 0, 0);   //★
```

字体是 `FR_PRIVATE`（**只对本进程可见**，别人根本拿不到），所以第二条广播纯属多余；
但它确实会送达全系统每个顶层窗口，等于通知所有程序"字体列表变了"。终端类程序收到
后会重新枚举字体、按新的字符单元重算窗口尺寸，再把自己贴回工作区。

**修法**：自己注册，只加载、不广播。三件事缺一不可：

```aardio
import gdi;                    //::Gdi32 由它声明（lib/gdi/_.aardio:190）
import gdip;
import gdip.privateFontCollection;
import fonts;                  //复用 fonts._privateGdipFamilies

var path = io.appData("aardio/std/FontAwesome4.7.ttf", $"~/lib/fonts/.res/FontAwesome.ttf");
if(path){
	::Gdi32.AddFontResourceEx(path, 0x10/*_FR_PRIVATE*/, 0);                  //① GDI 侧
	var fam = gdip.privateFontCollection.createFamily(path, "FontAwesome");   //② GDI+ 侧
	if(fam) fonts[["_privateGdipFamilies"]][ fam.getName() ] = fam;           //③ 塞回缓存表
}
```

- ① 给 GDI（`static`/`LOGFONT` 那类）用；
- ② **`plus` 控件是用 GDI+ 画的**，必须单独建私有字体集合；
- ③ `gdip.family(name)` 解析字体名时会**先查** `fonts._privateGdipFamilies`
  （`lib/gdip/family.aardio:18-22`），不塞进去 `plus` 就找不到 FontAwesome，
  图标会静默变成空白 —— 少了这一步，①② 都白做。

**验证方法**（别只看自己窗口）：把任一窗口 `SetWindowPos` 到屏幕外、记下 rect，
启动程序后再读一次；再截图确认按钮图标、复选框的未选中/选中两种字形都在。

```python
u.SetWindowPos(target, 0, sw - 180, 260, 900, 560, 0x0004 | 0x0010)  # 3/4 在屏幕外
app = subprocess.Popen([exe]); time.sleep(6)
print(before, after)     # 修复后应完全相同
```

**推论**：凡是要交付给别人、又用到 `fonts.*` 嵌入字体的 aardio 程序，都该按这个写法。
同类风险还有 `HWND_BROADCAST` 上的其它消息（`WM_SETTINGCHANGE`、
`WM_DISPLAYCHANGE`）—— 给自己的库批量改系统状态之前，先想清楚别人会怎么反应。

---

## 6. ★字体：`win.form` 的 `font` 不继承给子控件

### 6.1 根因

```aardio
var winform = win.form(...; font=LOGFONT(h=-13;name='Microsoft YaHei UI'))
```

这个 `font` **只作用于窗口自身**，`winform.add(...)` 加进去的控件**不会继承**。
没写 `font=` 的控件拿到的是系统默认 GUI 字体 **Segoe UI (h=-12)**。

Segoe UI **不含中文**，中文要走字体回退，字形更松散、笔画更淡、字宽也不一样 ——
肉眼看到的就是「这块字发虚 / 模糊」，而且**只有漏写 font 的那几个控件模糊**，
于是极容易被误判成「卡片背景叠加」「ClearType 失效」「GPU 渲染问题」。

实测（WebClone，48 个子窗口逐个 `WM_GETFONT` + `GetObject` 读字体名）：

```
左列  ① 要克隆的网址 / 一行一个网址… / 共 1 个网址…   Microsoft YaHei UI  ✓
右列  ② 克隆选项 / 代理（留空…）                      Microsoft YaHei UI  ✓
右列  保存到 / 深度 / 并发 / 超时 / 重试 / 页数上限      Segoe UI  ✗
右列  0 / 0 ，底部 就绪                                Segoe UI  ✗
```

### 6.2 排查脚本（30 行，比盯着截图猜快得多）

```python
import ctypes
from ctypes import wintypes
u = ctypes.windll.user32; g = ctypes.windll.gdi32
CB = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

class LOGFONT(ctypes.Structure):
    _fields_ = [("lfHeight", ctypes.c_long), ("lfWidth", ctypes.c_long),
                ("lfEscapement", ctypes.c_long), ("lfOrientation", ctypes.c_long),
                ("lfWeight", ctypes.c_long), ("lfItalic", ctypes.c_byte),
                ("lfUnderline", ctypes.c_byte), ("lfStrikeOut", ctypes.c_byte),
                ("lfCharSet", ctypes.c_byte), ("lfOutPrecision", ctypes.c_byte),
                ("lfClipPrecision", ctypes.c_byte), ("lfQuality", ctypes.c_byte),
                ("lfPitchAndFamily", ctypes.c_byte), ("lfFaceName", ctypes.c_wchar * 32)]

def report(win):
    def cb(h, l):
        lf = LOGFONT()
        hf = u.SendMessageW(h, 0x0031, 0, 0)          # WM_GETFONT
        if hf and g.GetObjectW(hf, ctypes.sizeof(lf), ctypes.byref(lf)):
            n = u.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
            print(f"{lf.lfFaceName:22} h={lf.lfHeight:4}  {b.value[:24]}")
        return True
    u.EnumChildWindows(win, CB(cb), 0)
```

**判据：`lfFaceName` 必须是 `Microsoft YaHei UI`。出现 `Segoe UI` 就是漏了 `font=`。**

### 6.3 修法

给**每一个** `static / edit / richedit / progress / plus` 都显式写：

```aardio
font=LOGFONT(h=-13;name='Microsoft YaHei UI')     //正文/输入框
font=LOGFONT(h=-12;name='Microsoft YaHei UI')     //提示、按钮
font=LOGFONT(h=-15;name='Microsoft YaHei UI';weight=600)   //卡片标题
```

批量补的话用脚本，但**注意两点**（本次踩过）：

1. 用 `open(p,'rb')` 读字节再替换，**不要**用文本模式读写 —— Python 的 universal newlines
   会把 CRLF 全折成 LF，`git diff` 立刻变成整文件重写；
2. `.gitattributes` 里 `* -text` 的工程（禁止换行转换），改完必须验一次
   `python -c "d=open(f,'rb').read(); print(d.count(b'\r\n'), d.count(b'\n')-d.count(b'\r\n'))"`。

副作用：字号统一后输入框里的字变大（-12 → -13），能显示的字符数少两三个。这是统一的对价。

---

## 7. ★布局：不要指望小数 `anchors`，用 `preadjust` 手工重排

这是整套美化里唯一会让你返工半天的地方，单独说清楚。

### 7.1 两个独立问题

| 现象 | 根因 | 修法 |
| --- | --- | --- |
| 最大化后**成组控件被拉开**、边距变宽 | 小数 `anchors` 是「父尺寸百分比」，位置放大而宽度不变 | 手工重排（§7.4） |
| 最大化→还原后**文字/控件重影** | 布局代码跑在 `adjust`（=`onSize`）里，**晚于**内置 `redraw()` | 改挂 `preadjust`（§7.5） |

### 7.2 `_WM_SIZE` 的精确时序（`lib/win/ui/_.aardio`）

```
:664   this.enumControl(adjustCtrl)      ← 内置anchors重排（只处理 _ctrlAutoResize 里的）
:697   if(this.preadjust) this.preadjust(W, H, wParam)     ★你的布局放这里
:704   if(!WS_CHILD) this.redraw()        ← 整窗重绘（SWP_NOREDRAW 之后靠它刷新）
:713   if(this._adjust) this._adjust(W, H, wParam)         ← onSize / adjust 在这里才触发
```

关键事实：**`onSize` 是 `adjust` 的别名**（`lib/win/ui/ctrl/metaProperty/_.aardio:1422`：
`onSize = adjust;`），而 `adjust` 的触发点在 `:713`，**在 `redraw()`（:704）之后**。
`SetWindowPos` 带 `SWP_NOREDRAW` 时，控件被移到新位置、旧位置没人重画 → 残影。

`preadjust` 在 `:697`，正好在 redraw 之前，且 `shadow / simpleWindow / minmax` 都没占用它
（三者都不定义 `preadjust`），所以是安全的落点。

### 7.3 为什么小数 `anchors` 会「散架」

源码（`_.aardio:575-600`）：

```aardio
if( ctrl[["dl"]] ){
	if( ctrl[["dl"]] < 1 )  l = parent.left + parent.width() * ctrl[["dl"]];   //比例
	else                    l = defCtrl.left * dpiScaleX;                       //像素固定
}
else l = defCtrl.left * scaleX;      //★没写 = 位置等比放大
// right 同理：r = parent.right - parent.width() * dr      ← dr 是"右边距占比"，不是 x 坐标
```

于是「设计 32px 左边距 + 8px 组内间距」的一排按钮，在 1920 宽下变成：

| 按钮 | 设计 x | 最大化后实测 x | 问题 |
| --- | --- | --- | --- |
| 用记事本打开 | 32 | 57~61 | 边距翻倍 |
| 重新载入 | 160 | 307 | 与上一个间隔 246px（设计 8px） |
| 清空列表 | 278 | 537 | 同上 |

宽度不变、位置按比例走 → **一组本该紧贴的按钮被均匀拉散**，视觉上就是「布局碎了」。
另外同一份比例配置在多次 resize 后还会差几像素（实测 61 vs 57、534 vs 537），
说明它**不是像素精确**的布局工具。

**结论**：
- `anchors={left=1;top=1}`（像素固定）、`{right=1}`/`{bottom=1}`（贴边距离固定）→ 可靠，适合
  「钉死的小控件」和「贴四边伸缩的日志框」；
- **小数只适合表达「一条分界线」**（两列分栏的中间线），**绝不要用它摆一组控件**；
- 只要界面有「卡片 + 成组按钮 + 数字行」，就直接上 §7.4 的手工重排。

### 7.4 手工重排骨架（可直接抄）

先**把 DSG 里所有 `anchors` 删掉**（不写 anchors 的控件不进 `_ctrlAutoResize`，内置重排直接跳过），
然后用**设计坐标**当基准，按当前客户区一次性算位置：

```aardio
var placeAt = function(ctrl, x, y, w, h){
	ctrl.setPos(math.floor(x), math.floor(y), math.floor(w), math.floor(h));
}

winform.preadjust = function(cx, cy, wParam){
	if(!cx || !cy) return;                  //show() 之前的 0 尺寸消息忽略

	var W = cx; if(W < 1000) W = 1000;      //小于设计尺寸就按设计排（配合 minmax 兜底）
	var H = cy; if(H < 760)  H = 760;

	var PAD  = 16;                          //卡片到窗口边
	var GAP  = 20;                          //两列之间
	var colW = 472 + math.floor((W - 1000) / 2);   //左列宽：设计 472，多出来的两列各半
	var x1   = PAD;
	var x2   = x1 + colW + GAP;
	var w2   = W - PAD - x2;
	var c1   = x1 + 16;                     //左列内容左边
	var c1r  = x1 + colW - 16;              //左列内容右边
	var c2   = x2 + 16;
	var c2r  = x2 + w2 - 16;
	var cw2  = c2r - c2;
	var yFoot = H - 48;

	//—— 底板 / 卡片 / 分隔线 ——
	placeAt(winform.bgBody,   0, 48, W, H - 48);
	placeAt(winform.cardLeft, x1, 60, colW, 358);
	placeAt(winform.cardRight,x2, 60, w2, 358);
	placeAt(winform.cardLog,  x1, 430, W - PAD * 2, yFoot - 430);

	//—— 左列：吃中间宽度的控件 ——
	placeAt(winform.lblTitle, c1 + 12, 74, 256, 22);
	placeAt(winform.edtMain,  c1,     120, c1r - c1, 206);

	//—— 右列：贴右的控件（从 c2r 往回减） ——
	placeAt(winform.btnBrowse, c2r - 62, 132, 62, 24);
	placeAt(winform.edtPath,   c2 + 60, 132, c2r - 68 - (c2 + 60), 24);   //吃掉中间

	//—— 一行 5 组（标签+输入框）在内容宽里均匀铺开 ——
	var digitGap = (cw2 - 412) / 4;         //412 = 5 组固有宽之和，设计态间距正好 8px
	var dx = c2;
	placeAt(winform.lblA, dx,      166, 28, 22);
	placeAt(winform.edtA, dx + 30, 164, 44, 24);
	dx = dx + 74 + digitGap;
	/* … 依次 5 组 … */

	//—— 按钮行：主按钮靠左，其余从右往左排 ——
	placeAt(winform.btnStart, c2,           378, 160, 32);
	placeAt(winform.btnStop,  c2r - 276,    378,  76, 32);
	placeAt(winform.btnOpen,  c2r - 192,    378,  96, 32);
	placeAt(winform.btnLog,   c2r - 88,     378,  88, 32);

	//—— 日志：四边留白，随窗口伸缩 ——
	placeAt(winform.logBox, PAD * 2, 472, W - PAD * 4, H - 60 - 472);

	//—— 底部条 ——
	placeAt(winform.lblStatus, 240, H - 36, W - 24 - 240, 24);
}
winform.preadjust(winform.width, winform.height);   //★show() 前先排一次，否则首帧是 DSG 原点
winform.minmax(1000, 760);
winform.show();
```

三类算子（记住这三条，任何界面都能拼出来）：

| 意图 | 写法 |
| --- | --- |
| 贴左（宽度固定） | `x = c2; w = 固定值` |
| 贴右（宽度固定） | `x = c2r - w`，**先算 w 再回推 x** |
| 吃掉中间 | `x = 左边界 + 前置宽; w = 右边界 - 后置宽 - x` |
| 均匀铺开 N 组 | `gap = (内容宽 - Σ组宽) / (N-1)`，再累加 |

`winform.width` / `winform.height` 在 `show()` 之前是 DSG 里的值（1000/760），
所以**首帧手工调用一次** `preadjust` 就能得到正确布局；否则会看到 DSG 原点一闪。

### 7.5 为什么必须是 `preadjust`

| 落点 | 触发时机 | 结果 |
| --- | --- | --- |
| `winform.onSize` / `winform.adjust` | `:713`，**redraw 之后** | 控件移走、旧位置不重绘 → **重影**（实测还原后整块字叠影） |
| `winform.preadjust` | `:697`，**redraw 之前** | 重排完由内置 `redraw()` 统一刷新 → 干净 |
| `winform.setInterval` 里排 | 不定时 | 抖动、闪屏，且与消息无关，不要 |

另外 **`winform.adjust` 已经被 simpleWindow 占用**（`:110` 用来切换最大化/还原图标），
虽然重复赋值是「追加」而不是覆盖，但混在一起排查会非常痛苦 —— 布局固定放 `preadjust`。

### 7.6 上界/下界

- `minmax(设计宽, 设计高)` 钉下限（注意含标题栏 48px）；
- 重排函数里再兜一层 `if(W < 1000) W = 1000`，防止某些机器 `WM_SIZE` 送来的是外框尺寸；
- 上限不用管，所有「吃中间」的控件都会自然撑开。

### 7.7 ★缩放/最大化的卡顿：换掉直绘控件的 `setPos`

美化之后最常见的新问题：拖边框改尺寸、点最大化，窗口**停住半秒到一秒**才动。
实测数据（1000×760 窗口、8 个 `bkplus` 卡片、40 多个普通控件）：

| 做法 | 改尺寸 | 最大化 | 还原 |
| --- | --- | --- | --- |
| 什么都不做 | 726ms | 995ms | 958ms |
| 布局末尾统一刷新 + `WM_SETREDRAW` 冻结 | 697ms | — | — |
| **再替换直绘控件的 `setPos`** | **103ms** | **129ms** | **124ms** |

#### 根因

`bkplus` 是直绘控件（**没有窗口句柄**，`ctrl.hwnd` 为 null），它的 `setPos` 实现是：

```
show(false) → 改矩形 → show(true)
```

这两步最终都走 `redrawBackground()` = `background.update()` + `UpdateWindow()`，
也就是**每移动一次触两次整窗同步重绘**。8 片卡片 = 16 次整窗重绘，这才是开销来源。

更要命的是：这 16 次里有 8 次**不在你的代码里**。`lib/win/ui/_.aardio` 的 `WM_SIZE`
处理会先遍历 `_onlyDirectDrawBackground`，对每个直绘控件调一遍原生 `setPos`（`:650`），
然后才轮到 `preadjust`（`:697`）。**所以只优化自己的布局循环是没用的**（上表第二行
就是证据：改了自己的代码，726 → 697，等于没动）。

#### 改法

在 `preadjust` 之前，把直绘控件的 `setPos` 整体换成一个「只改矩形」的闭包：

```aardio
//形参必须是 ctrl，不能用 this —— 覆盖之后 this 不再绑定到这个控件实例
var fastSetPosOf = function(ctrl){
	return function(x, y, cx, cy){
		if(cx !== null && cy !== null){
			ctrl.$rect.setPos(x, y, cx, cy);
			ctrl.saveScale();          //★漏了这句，多轮缩放后 $rect 与内部比例会失配
		}
	};
}
var bkList = { winform.bgBody; winform.lineFooter; winform.cardSites; winform.cardOpts;
	winform.cardLog; winform.barSites; winform.barOpts; winform.barLog };
for(i = 1; #bkList; 1){ bkList[i].setPos = fastSetPosOf(bkList[i]); }
```

然后**在布局末尾补一次统一刷新**（否则卡片停在旧背景上）：

```aardio
::SendMessageInt(winform.hwnd, 0x000B, 1, 0);   //WM_SETREDRAW = true
winform.redrawBackground();
```

#### 附带一条：`WM_SETREDRAW` 冻结是防闪，不是提速

布局的起手 `::SendMessageInt(winform.hwnd, 0x000B, 0, 0)` + 收尾置 1，实测对总耗时
几乎没有贡献（726 → 697），它的价值是把「40 多个控件逐个移动」的中间态藏起来，
避免肉眼看到一闪。**为了提速而加它是白费力气**；为了观感可以留。

注意 `redraw()` / `UpdateWindow()` 这类同步绘制**不受 `WM_SETREDRAW` 约束**，所以
冻结期间 `bkplus` 的原生 `setPos` 照样重绘 —— 这解释了为什么上表第二行没效果。

#### 计时方法（别用内部埋点判胜负）

内部埋点（`time.performance.tick()`）只能量到 `preadjust` 自己的时间，量不到内置
`WM_SIZE` 里那段遍历 —— 会得出「已经优化到 88ms」的错误结论，而外部视角仍是 700ms。
**判据必须用外部墙钟**：

```python
t = time.perf_counter()
u.SetWindowPos(win, 0, 0, 0, w, h, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
print((time.perf_counter() - t) * 1000)      # 跨线程 SetWindowPos 是同步的
```

最大化/还原用 `SendMessageW(win, 0x0112, SC_MAX|SC_REST, 0)`（`PostMessage` 是异步的，
量不到）。多跑 12 轮看**是否逐次恶化**：没优化时是 482 → 883 递增，优化后稳定在 103 左右。

#### 别把「字体平滑差异」误判成重影

优化后截图对比会发现「最大化→还原」前后有 2% 左右的像素差异，很像是重影。判定方法：

1. **控制实验**：同一静止窗口连拍两张，差异必须是 0（否则是截图噪音）；
2. 像素差异为 0 之后，再拿**未优化的基线版本**跑同一脚本，比较差异像素数。

本项目实测两者都是 **17138 像素（2.25%）**，完全相同 —— 说明是 ClearType 亚像素
渲染在还原后开关状态不同导致的字体平滑差异，与布局无关。**先把基线数字拿到手，
再去怀疑自己的改动**。

---

## 8. 日志与状态栏配色（COLORREF）

```aardio
//kind -> COLORREF（BGR！R 和 B 是反的）
var colorOf = function(kind){
	if(kind == "ok")   return 0x00327D2E;   //绿 RGB(46,125,50)
	if(kind == "err")  return 0x003131D6;   //红 RGB(214,49,49)
	if(kind == "head") return 0x00DF6C2D;   //蓝 RGB(45,108,223)
	if(kind == "info") return 0x0088766B;   //灰 RGB(107,118,136)
	return 0x00303030;
}
winform.logBox.appendText({textColor = colorOf(kind)}, s, '\r\n');
```

状态栏同理，用 setter 一处改色：

```aardio
var C_RUN = 0x00DF6C2D, C_OK = 0x00327D2E, C_IDLE = 0x0088766B, C_BAD = 0x003131D6;
var setStatus = function(text, color){
	winform.lblStatus.text = tostring(text);
	if(color) winform.lblStatus.color = color;
	winform.lblStatus.redraw();     //★必须：改 color 不会自动重绘
}
```

**`static` 改 `color` 不保证触发重绘**（实测：在 `setInterval` 回调里改色就没生效，
文字已经是「全部完成」、颜色还停在上一次的蓝）。表现很迷惑 —— 看起来像分支写错、
状态没走到。加一句 `redraw()` 就稳定了，代价可以忽略。

`lblStatus` 的 `bgcolor` 要跟底部条一致（本项目是 `0xF5F7FA`），否则是一块灰底。

---

## 9. 验证：五件事都要做

美化的问题**几乎都无法靠眼睛发现**（发虚、1px 残影、贴边差 2px、卡顿几百毫秒）。固定跑这五项：

1. **截图（常态 + 最大化 + 连续 3 轮最大化/还原）**
   用 `PrintWindow(hwnd, hdc, PW_RENDERFULLCONTENT=2)` 抓，而不是屏幕截图 ——
   屏幕截图会被桌面挂件/其它窗口遮挡，且 IDE 常常压在上面。
   脚本见 `assets/styled-gui-skeleton/tools/verify_layout.py`。
2. **字体枚举**（§6.2）：所有子窗口 `WM_GETFONT` 必须是雅黑。**这一条最容易漏，也最能解释「模糊」。**
3. **坐标核对**：`EnumChildWindows` 抓每个控件在客户区里的矩形，常态与最大化各抓一遍，
   与设计基准逐项比。宁可写脚本，不要目测。
4. **功能回归**：美化只改外观，行为不能变。点击类测试记住 **plus 不吃 `BM_CLICK`**，
   要走真实鼠标消息；否则会把「控件正常」误判为「交互坏了」。
5. **耗时**（`verify_layout.py perf 12`）：用外部墙钟量「连续 12 次改尺寸 + 最大化 + 还原」。
   改尺寸若稳定在 100ms 上下为正常；出现 400~900ms 或**逐次恶化**，说明直绘控件没走
   快速路径，见 §7.7。**不要用内部埋点判胜负** —— 量不到内置 `WM_SIZE` 那段。

像素级比对的小技巧（判断残影）：

```python
from PIL import Image
a = Image.open("first.png").convert("RGB"); b = Image.open("after_3_rounds.png").convert("RGB")
pa, pb = a.load(), b.load()
diff = sum(1 for y in range(a.size[1]) for x in range(a.size[0]) if pa[x, y] != pb[x, y])
print("差异像素", diff, "/", a.size[0] * a.size[1])
```

**判据**（`assets/styled-gui-skeleton` 的实测基线）：连续 3 轮最大化/还原后，
差异像素 **1628 / 761761（0.214%）且三轮完全相同** —— 差异集中在日志框文字，
是 richedit 重排导致的整体 1px 偏移，属正常。
**残影的特征是「某块矩形区域几千像素差异，且逐轮增长」**；只看总量不看分布会误判。

同时判断「发虚」不要数笔画占比（会被字数干扰），要**取同字数、同字号的文本对比**
（如「② 克隆选项」vs「③ 运行日志」），或直接上 §6.2 的字体枚举 —— 后者是确定性证据。

---

## 10. 落地检查清单

写完后逐条打勾，任何一条不打勾都会在别人机器上暴露：

- [ ] `border="none"`；`import win.ui.simpleWindow` + `import win.ui.minmax`
- [ ] 所有业务控件 `top >= 48`（含 DSG 里的初始值）
- [ ] 窗口 `bgcolor` 已按 COLORREF 反写并用 `getpixel` 采过点（§2.1）
- [ ] `shell.skin()` 显式调用，关闭按钮红底，**`titlebar.argbColor` 写在最后**
- [ ] 窗口 `bgcolor` = 标题栏底色；`bkplus` 底板从 `top=48` 铺到底
- [ ] 所有 `button/checkbox/radiobutton` 已换 `plus` 且带 `notify=1`
- [ ] 复选框/单选有 `checked={iconText=...}`，`iconText` 用的是空心字形
- [ ] 每个 `static/edit/richedit/progress/plus` 都有 `font=LOGFONT(...Microsoft YaHei UI)`
- [ ] `static` 的 `bgcolor` = 所在卡片色
- [ ] 状态栏/日志的 setter 在改 `color` 后补了 `redraw()`
- [ ] DSG 里没有 `anchors`；布局在 `winform.preadjust` 里，首帧手动调一次
- [ ] 直绘（`bkplus`）控件的 `setPos` 已换成只改 `$rect`+`saveScale()`，末尾统一刷新（§7.7）
- [ ] `winform.minmax(设计宽, 设计高)`（高度含 48）
- [ ] 字体枚举 100% 雅黑；**连续 3 轮最大化/还原**无残影；两种尺寸坐标与设计一致
- [ ] `verify_layout.py perf` 显示改尺寸 ≤150ms、最大化 ≤200ms，且不逐次恶化
- [ ] 发布 exe 后**单独复制到空目录**跑一遍（确认字体/图标不依赖 IDE 环境）
