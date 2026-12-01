# 跨语言二进制线格式（aardio 一端，别的一端是 Python / Go / 浏览器）

适用场景：aardio 生成的字节流要被**不是自己写的前端**消费（现成的网页模板、别的语言的接收端），
或者反过来要消费别人的流。核心难点不是「怎么打包」，而是**怎么证明两边逐字节一致**。

---

## 1. 先抄格式，别自己设计

已经有人用的格式（尤其是网页端已经在解的那个）就是契约。**先读接收端的解析代码**，
把字段顺序、字节序、长度语义、布局（交错还是分段）一条条抄下来，再写发送端。

典型的分歧点（每一条都能让画面完全出不来，且**不报错**）：

| 分歧点 | 表现 |
| --- | --- |
| 魔数不同（`'S','S'` vs `'D','X','R','1'`） | 接收端一个包都认不出，全部当噪声跳过 |
| 有没有「连接握手包」 | 接收端把 28 字节握手当成包头解，从此永久错位 |
| 头长不同（12 vs 40） | 同上 |
| 长度字段语义（含头 vs 只含载荷） | 读多/读少几十字节，下一包必错位 |
| 单个 kind 字节 vs 位域 flags | kind 判断全错，关键帧当补丁画 |
| 记录头长（12 vs 20） | 每条记录的字段全错位 |
| **载荷布局：记录与 JPEG 交错 vs 头集中/数据集中** | 切出来的 JPEG 全是碎片，`FFD8/FFD9` 校验全不过 |

**先做一次「用真实字节验证接收端」的诊断**，再决定改谁。诊断方法见第 5 节，
结论通常是：**改发送端去兼容现成前端**（前端生态更大、更难改）。

---

## 2. 12 字节紧凑头：怎么在 aardio 里写出来

需求示例（SS 格式）：

```
packet := 'S' 'S' | kind(u8) | flags(u8) | w(u16) | h(u16) | payloadLen(u32)
record := x(u16) | y(u16) | w(u16) | h(u16) | jpegLen(u32) | jpeg 字节
```

**坑：aardio 的 `raw` 结构体按 4 字节对齐**，直接写

```aardio
class patchHead{
	BYTE magic0; BYTE magic1; BYTE kind; BYTE flags;   // 想凑 12 字节
	WORD width; WORD height; INT payloadLen;
}
```

会被撑成 20 字节（每个 `WORD`/`BYTE` 段落各自对齐），线上一读就整体错位。

**可行写法：把头部字段全部摆成 `WORD` 对，最后一个 `INT` 收尾**，让 2+2+2+2+4 正好 12：

```aardio
class patchHead{
	WORD magic;       // 'S','S' 按小端即 0x5353
	WORD kindFlags;   // 低字节 kind，高字节 flags
	WORD width;
	WORD height;
	INT payloadLen;
}
class patchRecord{ WORD x; WORD y; WORD w; WORD h; INT jpegLen; }
```

写入时用移位把两个字节塞进一个 `WORD`：

```aardio
head.kindFlags = kind + flags * 256;      // kind 在低字节
```

## 3. 必须写字节级自检，而不是「看起来对」

线格式正确性只能靠**断言字节序列**证明。`selfTest()` 返回不合项列表（空表=通过），
由 `test/import_all.aardio` 一类冒烟脚本调用，任何改动后立刻能发现回归：

```aardio
frameStream.selfTest = function(){
	var bad = {};

	// ① 尺寸
	var hs = ..raw.sizeof(patchHead());
	if(hs != 12) ..table.push(bad, "patchHead 尺寸 " ++ hs ++ " != 12");

	// ② 包头逐字节：'S','S',kind,flags,w,h,len
	var head = patchHead();
	head.magic = 0x5353; head.kindFlags = 0 + 2 * 256;
	head.width = 1920; head.height = 1080; head.payloadLen = 0x11223344;
	//string.hex 每字节前都带空格，先 trim 再比
	var got = ..string.trim(..string.hex(..raw.tostring(head), " "));
	if(got != "53 53 00 02 80 07 38 04 44 33 22 11"){
		..table.push(bad, "包头字节 " ++ got);
	}

	// ③ 整包布局：头部 + 记录头 + payload 是否首尾相接
	var wire = frameStream.pack({ width=100;height=50;keyframe=false;flags=0;
		rects = { { x=3;y=4;w=5;h=6;jpeg="ABCD" } }; });
	if(#wire != 12 + 12 + 4) ..table.push(bad, "整包长度 " ++ #wire);
	if(..string.right(wire, 4) != "ABCD") ..table.push(bad, "payload 没紧跟记录头");

	return bad;
}
```

要点：

* **关键帧和补丁各断言一次**。只测补丁会漏掉「kind=0 被三元吃掉」这类 bug（见坑位清单）。
* 空载荷（心跳）也要断言：`payloadLen` 必须为 0，长度等于包头长。
* 写 `string.hex` 比对时注意首字节前也有分隔符 → `string.trim`。
* 读单字节用 `string.byte(..string.sub(s,i,i),1)`，**不要** `string.byte(s,i)`（见 `language-pitfalls.md` §19）。

---

## 4. 把「预留位」变成自己的扩展位

规范里常见「reserved / padding 字节、接收端忽略」。这类字节是**免费的扩展位**：
接收端不会因为它的值而改变解析，于是可以塞自己的语义：

```aardio
// SS 规范第 4 字节是 reserved，接收端一律忽略
FS_FLAG_HEARTBEAT = 1;   // payloadLen=0 的空包，保活
FS_FLAG_REOPEN    = 2;   // 采集会话刚重建，旧画面不可信
FS_FLAG_CONFIG    = 4;   // 画布尺寸/ROI/缩放变了，客户端应重建画布
```

好处：**同一个字节流，现成前端能看（忽略 flags），自家页面还能享受额外语义**（发现尺寸变化自动重建画布）。
约束：`kind` 这类**有语义的字段绝不能借来放 flags**，否则接收端判断分支就错了。

---

## 5. 四层验证（从便宜到贵，尽量在前面几层就定位）

| 层 | 手段 | 能发现什么 | 不能发现什么 |
| --- | --- | --- | --- |
| ① 单元 | `selfTest()` 字节断言 | 字段顺序、对齐、布局错误 | 与接收端的语义分歧 |
| ② 活流 | Python 独立探针（自己写解析，不看自家网页） | 包头/长度/切片 `FFD8…FFD9`、尺寸变化是否伴随关键帧 | 接收端的额外假设 |
| ③ 离线复检 | 抓一段真实字节流，喂给**接收端解析逻辑的忠实副本**，统计 `accepted / jpegBad / desyncSkips / keyCoverage` | 接收端到底能不能解出来（不依赖浏览器） | 渲染细节 |
| ④ 真页面 | headless 浏览器 + CDP 加载**真实的接收端页面**，读它自己的计数器 + 截图 | 端到端是否真的画出画面 | — |

③ 的做法（`tools/replay_patch.js` 思路）：把接收端的 `pumpPatch / enqueuePacket` 逐行照抄成
Node/Python 脚本，输入是一个 `.bin` 抓包。一次运行就能输出：

```json
{"bytes":1984699,"desyncSkips":0,"candidates":100,"accepted":100,"packets":100,
 "keyframes":5,"records":172,"jpegOk":172,"jpegBad":0,"keyCoverage":1}
```

**`desyncSkips` 就是「逐字节找魔数跳过了多少字节」**：

* 诊断期（格式不兼容）：`desyncSkips=1534047`、`accepted=0`、`packets=0` → 一个包都没认出来；
* 修好后：`desyncSkips=0`、`accepted=100` → 完全对齐。

④ 的做法（`tools/cdp_remote_pad.py`）：headless Edge 起 `--remote-debugging-port`，
CDP 连上后 `Page.navigate` → 用 `Runtime.evaluate` 写 `localStorage` 配置 → `location.reload()`
→ 等真实秒数 → `Runtime.evaluate` 读页面自己的状态对象 → `Page.captureScreenshot`。

**跨源必须放开浏览器侧限制**：接收端页面用 `fetch` 读响应体，服务端没给 CORS 头时
`fetch` 会直接 reject。验证协议时加 `--disable-web-security --user-data-dir=<临时目录>` 即可
（线上由反向代理收口，别为验证去改服务端）。

读状态的表达式要挑接收端**自己维护的计数**，比自己算像素更可靠：

```js
var s = window.RemotePad && window.RemotePad.stream;
var c = document.getElementById('streamCanvas');
JSON.stringify({ mode: s.mode, recv: s.recv, keyframes: s.keyframes,
                 resyncs: s.resyncs, canvasW: c.width, canvasH: c.height });
// 再补一个画布稀疏采样：非黑像素数 / 平均亮度，确认真的画上了东西
```

判定标准：`mode` 是期望模式、`recv>0`、`canvasW/H` 与服务端一致、`resyncs=0`、
画布非黑像素接近 100%。

---

## 6. 案例：DXR1 → SS（aardio 改发送端，去兼容现成的 remote-pad 页面）

**症状**：网页上不显示画面，但 F12 能看到流量在跑（说明传输正常，格式不对）。

**诊断**：把 1.53MB 真实抓包喂给接收端解析逻辑的副本 →

```
candidates=6, accepted=0, packets=0, records=0, desyncSkips=1534047
```

零可绘制帧。同时发现协议字段本身只占流量的 **0.597%**（9160 / 1534030 字节），
所以「格式开销」不是性能问题，真正差距在四道性能闸门（帧率上限 / 下采样 / 脏矩形合并 / 周期关键帧）。

**结论**：改 aardio 发送端，线格式整体换成 SS（只保留一种格式，删掉自有格式）。

**改动要点**：

1. `pack()` 改成 12 字节头 + 交错「12 字节记录 + JPEG」；
2. 删掉连接握手包，**首包直接是关键帧**（新客户端先整屏铺满再收增量）；
3. `flags` 复用 reserved 字节，承载心跳/REOPEN/CONFIG；
4. 补四道闸门，参数放在跨线程总线上做热更新；
5. 自检里**同时断言关键帧与补丁**的包头字节。

**验证结果**：离线复检 `accepted=100 / jpegBad=0 / keyCoverage=100%`；
真实页面 `mode=patch、recv=95、keyframes=3、resyncs=0`、画布非黑像素 100%、角标「画面已连接」。

**迁移时最容易漏的三处**：

* 关键帧常量 `0` 被三元吃掉（`true ? 0 : 1` == `1`）→ 每张关键帧都标成补丁；
* `bus.get(k) : 默认值` 把用户传的 `0` 换成默认值 → 热更新「关掉某个特性」失效；
* 总线上的画布尺寸只在一条出图路径里更新 → ROI/下采样后客户端拿到的尺寸是旧的。
  **尺寸这类「两条路径都要写」的状态，统一放在发布处更新，不要放在某个分支里。**
