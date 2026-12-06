# 美化界面骨架（Styled GUI Skeleton）

一个**已实测跑通**的 aardio 窗口样板：无边框自绘标题栏 + 白色圆角卡片 + plus 皮肤 +
FontAwesome 图标 + 手工自适应布局。设计与 `aardio-WebClone-GUI` 同源（1000×760，50 个控件），
把业务代码挖掉、只留外观与布局骨架。

方法说明见 `references/gui-styling.md`，本目录是它的可运行版本。

## 怎么用

复制整个目录到你自己的工程，改三处：

1. `default.aproj` 里的 `name` / `output` / `FileDescription`；
2. `main.aardio` 的 `/*DSG{{*/ ... /*}}*/` 块：换文字、删掉用不到的控件、加自己的控件；
3. `main.aardio` 的 `winform.preadjust`：按新的设计坐标重写 `placeAt(...)` 那一串。

**改 DSG 时不要写 `anchors`**，也不要往顶部 48px 里放控件（那是标题栏的地盘）。

## 三条必须保留的东西

| 保留 | 少了会怎样 |
| --- | --- |
| 每个控件上的 `font=LOGFONT(h=..;name='Microsoft YaHei UI')` | 漏写的控件回退到 Segoe UI，中文发虚（**最容易被误判成"渲染模糊"**） |
| `winform.preadjust = function(cx,cy,wParam){...}` + `show()` 前手动调一次 | 挂在 `onSize`/`adjust` 上会在整窗重绘之后才重排 → 最大化/还原后**重影** |
| `winform.minmax(1000, 760)`（含 48px 标题栏） | 窗口能被拖到比设计尺寸还小，右列固定宽度的输入框互相压住 |

## 验收（不要靠眼睛）

`tools/verify_layout.py` 把四件事做完（需要程序已在运行 + Pillow）：

```bat
python tools\verify_layout.py fonts            :: 枚举所有子窗口字体，非雅黑会列出来
python tools\verify_layout.py rects            :: 打印每个控件在客户区里的坐标
python tools\verify_layout.py shot out.png     :: PrintWindow 截图（不怕被别的窗口遮挡）
python tools\verify_layout.py shot m.png --max :: 最大化后截图
python tools\verify_layout.py rounds 3 r      :: 连续 3 轮最大化/还原，逐像素比对
```

本目录的实测结果（可作为"正常"的参照）：

```
fonts : 共 24 个有字体的控件，其中 0 个不是 Microsoft YaHei UI
rects : 客户区 1001x761，① 输入 at (44,74) 256x22，Edit (32,120) 440x206 …
rounds: 第 1/2/3 轮差异像素均为 1628 / 761761 (0.214%)，三轮恒定不增长
        差异集中在日志框文字（richedit 重排导致整体下移 1px），不是重影
        判据：残影是「某块矩形区域几千像素差异且逐轮增长」，这里不是
```

编译/发布：

```bat
python <skill>\scripts\aardio_ide.py run default.aproj main.aardio   :: IDE 里跑
python <skill>\scripts\aardio_ide.py cmd default.aproj publish       :: 出 dist\StyledGuiSkeleton.exe
```

## 结构

```
main.aardio       界面上半部分是 DSG 控件表，下半部分按「标题栏 → 皮肤 → 日志 → 示例业务 → 布局」分段
default.aproj     工程文件（tools 目录不打包）
tools/verify_layout.py   截图 / 字体枚举 / 坐标打印 / 多轮最大化比对
```

## 两个已踩过的坑（代码里有注释）

1. **`win.form` 的 `bgcolor` 是 COLORREF（BGR）**，写 `0x1E2A38` 画出来是 RGB(56,42,30)
   暖深灰；想要深蓝灰 #1E2A38 得写 `0x382A1E`。`bkplus.bgcolor` 反而会智能识别
   （6 位按 COLORREF 反转、8 位按 ARGB 原样用），两处不能照抄同一个数值。
2. **`plus` 不响应 `BM_CLICK`**：自动化点击要用 `PostMessage(WM_LBUTTONDOWN)` + `PostMessage(WM_LBUTTONUP)`，
   lParam 是控件客户区坐标；**别用 `SendMessage`**（回调里打开模态框时实测不触发），否则会误判成"交互坏了"。
