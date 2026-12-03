# CLI GUI 套壳骨架

把任意命令行工具包装成图形界面的起点。**这份骨架是实际编译、运行、跑完一次批量流程验证过的**，
不是示意代码。

配套手册：`references/cli-wrapper-gui.md`（完整方法论 + 每个坑的成因与实测数据）。

---

## 30 秒上手

```bash
# 1. 复制到你的工程目录
cp -r assets/cli-gui-skeleton/ 我的工具/

# 2. 全文替换命名空间（把 demo 换成你的库名，比如 mytool）
#    Windows 上最简单：在 IDE 里「工程 → 批量替换」，范围选整个工程
#    涉及文件：lib/demo/*.aardio（含文件名和目录名）、main.aardio

# 3. 改 lib/<你的库名>/cli.aardio 里的四处（见下）

# 4. 跑自检
python <skill>/scripts/aardio_ide.py run default.aproj test/selftest.aardio
#    看 test/_selftest.log 最后一行是不是 ALL PASS

# 5. 跑界面
#    IDE 里打开 main.aardio 按 F5
```

---

## 必须改的四处（都在 `lib/<库名>/cli.aardio`）

| 位置 | 改成什么 | 不改会怎样 |
| --- | --- | --- |
| `var EXE_NAME = "mycli.exe"` | 你的可执行文件名 | 报"找不到 xxx.exe" |
| `buildArgs()` | 对照 `你的工具 --help` 逐行重写 | 参数错、或 CLI 报参数错误退出 |
| `tag()` | 按它的真实输出改关键词 | 日志颜色全错（不影响功能，但用户看不懂） |
| `run()` 里的退出码注释 | 0=成功？1=部分失败？2=参数错？ | 把失败当成功 |

### 编码（最容易忘）

`cli.aardio` 顶部的 `CLI_CODEPAGE` 必须和 CLI 的实际输出匹配，否则**中文全是乱码**：

| 值 | 用在 |
| --- | --- |
| `65001` | UTF-8：Node / Go / Rust / Python / 大多数现代 CLI |
| `936` | GBK：Windows 自带工具（cmd / dir）、部分老工具 |

用户可以在 `config.json` 里改 `"codepage": 936`，不必改代码。
骨架默认 65001；如果你接的是 Windows 自带工具，第一件事就是把它改成 936。

---

## 文件职责

```
main.aardio              界面 + 事件转发 + 跨线程回调订阅（不写业务）
lib/demo/_.aardio        库索引：import 五个子模块 + namespace demo;
lib/demo/util.aardio     路径 / 文件 / 文本 / 时间（无状态，可单独拷走）
lib/demo/config.aardio   选项默认值、范围、config.json 读写（宽容解析）
lib/demo/targets.aardio  批量目标 list.txt 读写与校验
lib/demo/cli.aardio      参数构造 + popen 运行 + 输出分级
lib/demo/runner.aardio   工作线程 + 跨线程攒批 + 批量调度
test/selftest.aardio     无界面自检（41 条断言，纯逻辑，不需要真 CLI）
```

**为什么 config 和 targets 要分开**：`config.json` 只由程序读写；`list.txt` 用户会用记事本改。
混在一起的话，用户改列表时把 JSON 改坏，程序启动就丢全部选项。

---

## 已经替你踩过的坑（都在代码注释里标了 ★）

| 坑 | 现象 | 骨架里的处理 |
| --- | --- | --- |
| 忘了订阅 `thread.command` | 日志只有开场白、进度不动、最后显示"未收到完成通知"（但日志文件是完整的） | `main.aardio` 里 `cmd.wcLog = wcLog` 三行 |
| 线程函数引用外部变量 | 收尾段报错 → `wcDone` 发不出去 → 按钮永久卡死 | 工具函数写进 `_worker` 体内 + 收尾独立 `try` + 界面 1 秒兜底定时器 |
| 逐行 `appendText` | 日志一多界面发涩（实测比攒批慢 21 倍） | 工作线程 100ms 攒批 + 界面按同色合并 |
| `p.read()` 留 `\r` | 日志行尾出现方块 | 每行 `stripEol` |
| 不读 stderr | 子进程被管道憋死，看起来像"卡死" | 循环里 `peekErr(0)` |
| `namespace demo.runner;` | `Attempt to call: table` | 只写父命名空间 `namespace demo;` |
| 双引号写 `"\r\n"` | 拿到 4 个字符，断言恒假 | 单引号 `'\r\n'` |
| 编码设错 | 中文变 `��ʼ����` | `CLI_CODEPAGE` + `config.json` 可改 |

---

## 验证顺序（别跳）

1. `test/selftest.aardio` → `ALL PASS`；
2. IDE 里 F5 起界面，确认布局没有控件重叠（**日志框横跨整宽，容易盖住左侧按钮**）；
   然后把窗口**最大化**再看一眼——骨架里 28 个控件都配好了 `anchors`（左列/右列按比例分栏、
   日志框四边撑满、底部按钮贴底），如果你的新控件漏了 `anchors`，最大化时它就会错位。
   原理与换算见 `references/gui-and-project.md` §1.1；
3. 放一个假 CLI 或临时把 `EXE_NAME` 指到 `cmd.exe`，点「开始批量处理」跑通一次完整流程：
   进度条动、日志有颜色、状态栏出结论、按钮恢复；
4. 换真 CLI 再跑一次，重点看中文有没有乱码、退出码判定对不对；
5. 发布成 exe，**拷到空目录单独跑一次**（路径写死的问题只有这时才暴露）。

第 3 步最容易被省，但它是唯一能同时验证线程、攒批、进度、完成通知的一步。
我第一次写这份骨架时就是漏了订阅，靠第 3 步发现的。
