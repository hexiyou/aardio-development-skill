# WASAPI 音频采集与音频流（实战拆解）

本文件对应一个已经跑通的完整实现（`aardio-DXGI-Sample/lib/wasapi/`，18 项看门测试全 PASS）。
涉及的系统接口都验证过，下面的「实测」都不是推测。

---

## 1. 一句话结论（先看这个，能省半天）

* **共享模式下不用自己写重采样/格式转换**：向引擎 `Initialize` 请求 16bit / 48k / 2ch，
  它会替你把 float32 混音数据转成 int16。实测 `hr=0x00000000` 直接成功。
* **回环不能用事件回调**，统一轮询 `GetNextPacketSize`。
* **`thread.delay(4)` 实际睡 15.6ms**（Windows 默认定时器精度），轮询式消费会丢包，
  必须在启动时 `timeBeginPeriod(1)`。
* **设备名读注册表**，别指望 `IMMDevice::OpenPropertyStore`（本机 QI `IPropertyStore` 返回 `E_NOINTERFACE`）。

---

## 2. 接口声明（`com.interface` 的写法约束）

```aardio
import com.interface;
namespace wasapi;

IMMDeviceEnumerator = class{
	ctor(){ this = ..com.interface.IUnknown(); };      //必须继承 IUnknown
	ptr EnumAudioEndpoints = "int(INT dataFlow,INT stateMask,ptr ppDevices)";
	ptr GetDefaultAudioEndpoint = "int(INT dataFlow,INT role,ptr ppDevice)";
	ptr GetDevice = "int(ustring id,ptr ppDevice)";
	ptr RegisterEndpointNotificationCallback = "int(ptr client)";
	ptr UnregisterEndpointNotificationCallback = "int(ptr client)";
}
IMMDeviceEnumerator.IID = "{A95664D2-9614-4F35-A746-DE8DB63617E6}";
```

四条硬约束：

1. **方法顺序 = vtable 顺序**，一个都不能多、不能少、不能换位。写错的后果不是报错，而是调用跳到别的函数上：
   轻则 HRESULT 莫名其妙，重则直接崩进程且没有堆栈。
2. **出参一律写显式 `ptr`，不要用 `ptr &x` 自动出参**。`IMMDeviceCollection::GetCount`（`int(INT &count)`）
   这种「只有出参没有入参」的形状会**无声卡死**：不报错不崩溃、日志停在上一行。
   调用方自己开 buffer 接结果。
3. `IAudioClient::Initialize` 的 `hnsBufferDuration` / `hnsPeriodicity` 是 `REFERENCE_TIME`（int64）。
   aardio 接口声明里没有整型可用，声明成 `double`（同为 8 字节），**调用只能传 0**
   —— 0.0 的位模式与 int64 的 0 完全相同。共享模式下传 0 就是「让引擎自己选缓冲区大小」。
4. 文件里必须存在一个**与文件名同名的 class**，否则 `import wasapi.types` 报 `namespace not found!`。

常量的值照抄 SDK：`AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000`、`WAVEFORMATEXTENSIBLE` 的 `wFormatTag = 0xFFFE`、
`KSDATAFORMAT_SUBTYPE_PCM = {00000001-0000-0010-8000-00AA00389B71}`、`KSDATAFORMAT_SUBTYPE_IEEE_FLOAT` 末位是 `03`。

---

## 3. 完整采集链路

```
CoInitializeEx(null, COINIT_MULTITHREADED)
  → CoCreateInstance(IMMDeviceEnumerator, BCDE0395-E52F-467C-8E3D-C4579291692E)
  → GetDefaultAudioEndpoint(eRender, eConsole)        ← 回环采「播放设备」；麦克风用 eCapture
  → IMMDevice::Activate(IID_IAudioClient)
  → GetMixFormat()                                    ← 先看混音格式，也是兜底格式
  → Initialize(SHARED, flags, 0, 0, fmt, null)
  → GetService(IID_IAudioCaptureClient)
  → Start()
  → 轮询：GetNextPacketSize → GetBuffer → ReleaseBuffer
```

`dataFlow` 的选择有个致命坑，见 §7 的三元退化。

`Initialize` 的兜底策略：先按「我们要的格式」请求（裸 `WAVEFORMATEX`）；
失败则退回设备混音格式，用 `WAVEFORMATEXTENSIBLE` 构造（24 位浮点/多声道在共享模式下几乎必须用它，
裸 `WAVEFORMATEX` + `tag=3` 会被拒，实测返回 `AUDCLNT_E_UNSUPPORTED_FORMAT`）。

单包读取：

```aardio
var hr = cc.GetNextPacketSize(this.$bNum);      //$bNum 是 raw.buffer(4)
if(hr < 0) error("GetNextPacketSize 失败");
var n = _getInt(this.$bNum);
if(!n or n <= 0) return null;                   //还没数据

hr = cc.GetBuffer(this.$bData, this.$bFrames, this.$bFlags, null, null);
var frames = _getInt(this.$bFrames);
var flags  = _getInt(this.$bFlags);
var pData  = _getPtr(this.$bData);

var pcm = null;
if(pData and frames > 0) pcm = ..raw.tostring(pData, 1, frames * this.format.blockAlign);
cc.ReleaseBuffer(frames);      //无论有没有数据都必须还，否则引擎缓冲会被占死
```

`flags`：`0x1 = DATA_DISCONTINUITY`（上一包之后有缺口）、`0x2 = SILENT`（`pData` 为空，整段静音）。

---

## 4. 设备枚举与设备名

* 枚举：`EnumAudioEndpoints(flow, WA_STATE_ACTIVE=1, ppColl)` → `GetCount` → `Item(i, ppDev)` → `GetId`。
* **名字**：本机实测 `OpenPropertyStore` 返回 S_OK，但对结果 QI `IPropertyStore` 得到
  `0x80004002 E_NOINTERFACE`（原生 QueryInterface 复核过；QI `IUnknown` 却正常）。所以改读注册表：

```
HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\<端点GUID>\Properties
    {a45c254e-df1c-4efd-8020-67d146a850e0},14   → PKEY_Device_FriendlyName（用户改过名才有）
    {a45c254e-df1c-4efd-8020-67d146a850e0},2    → PKEY_Device_DeviceDesc（一般都有）
```

三个要点：

1. **端点 ID 与注册表键不是一回事**：ID 形如 `{0.0.1.00000000}.{230b6f92-…}`，
   注册表只用最后那段 GUID，按 `"."` 切开取最后一段。
2. **必须用 `win.reg.queryWow64`**：宿主是 32 位进程，直接读 `HKLM\SOFTWARE` 会被重定向到
   `Wow6432Node`，而 `MMDevices` 只存在于 64 位视图里。
3. 值是 `REG_SZ` 字符串，不是二进制 —— 别去解 PROPVARIANT。

---

## 5. 音频线格式：24 字节自解释包头

```
packet := 'A''W' | ver(u8) | kind(u8) | flags(u16)
        | channels(u16) | bits(u16) | frameCount(u16)
        | sampleRate(u32) | seq(u32) | payloadLen(u32)
        + 交错 PCM（L R L R …，小端）
```

* `kind`：`0` 数据 / `1` 静音（无载荷，按 `frameCount` 补）/ `2` 心跳（无时间含义）
* `flags`：bit0 格式基准包、bit1 数据不连续
* `payloadLen == frameCount × channels × (bits/8)`，只算 PCM

**为什么每包都带格式**：6 个字节、50 包/秒只要 300 字节/秒，换来「客户端随时接入 /
服务端中途换设备或换位深都不用重连」。这是音频相对视频最大的优势，别为了省 6 字节去做握手。

**为什么静音也发包**：时间轴必须连续。客户端收到静音包只把播放指针往前推
`frameCount / sampleRate` 秒，既不用造一块真实的零，也不会让缓冲出现空洞。

结构体写法（保持 24 字节，别让对齐撑开）：

```aardio
class audioHead{
	WORD magic; BYTE ver; BYTE kind; WORD flags;
	WORD channels; WORD bits; WORD frameCount;
	INT sampleRate; INT seq; INT payloadLen;
}
```

自检必须断言字节序列，而不只是 `sizeof`：

```
41 57 01 01 03 00 02 00 10 00 50 04 80 BB 00 00 44 33 22 11 00 00 00 00
```

外加一条防回归断言：**数据包的 kind 字节必须是 `00`**（防止三元退化把它写成 1/2）。

---

## 6. 采集线程：组包 / 静音 / 心跳 / 重建

```
每轮：
  cfg = readOptions(bus)                       //参数从总线读 → 天然热更新
  设备/采样率/位深/声道 变了 → 关会话重建        //新格式由包头自然带出去
  item = cap.read()
    item.pcm    → 攒进 pending，够了 targetFrames(= sampleRate*chunkMs/1000) 就发一包
    item.silent → 先把攒的发掉，再补一个无载荷静音包
  长时间没数据   → 发心跳包（heartbeatMs）
  每秒 → 刷新统计（包数/帧数/字节/kbps）
```

要点：

* **整轮 try/catch**，异常写进总线并 `reopens+1`、「关会话、下一轮重建」。
  否则就是「线程悄悄死掉、界面还显示在跑」，极难查。
* 参数变了不要重建整个线程，只重建**采集会话**；`chunkMs` / `heartbeatMs` 连会话都不用重建。
* 收尾顺序：先 `bus.set("running", false)`，再 `cap.close()`。

---

## 7. 两个必踩的坑

### 7.1 三元退化选错端点（`WA_FLOW_RENDER = 0`）

```aardio
var flow = (loopback) ? WA_FLOW_RENDER : WA_FLOW_CAPTURE;   //✗ 永远得到 WA_FLOW_CAPTURE
```

`WA_FLOW_RENDER` 是 0，而 aardio 的 `a ? b : c` 在真分支为假值时会退化成 `c`。
后果：以为在采系统声音，其实开的是麦克风，`Initialize` 还报 `AUDCLNT_E_UNSUPPORTED_FORMAT`，极难定位。

```aardio
var flow = WA_FLOW_CAPTURE;
if(loopback) flow = WA_FLOW_RENDER;        //✓
```

同类：`deviceIndex = 0` 不能用 `if(opt.deviceIndex and …)` 判断（0 是假值），要显式 `>= 0`。

### 7.2 定时器精度导致丢包

总线里只留「最新一包」，采集端每 `chunkMs`（默认 20ms）换一包。
HTTP 侧 `thread.delay(4)` 在默认精度下实际睡 15.6ms，睡过头就跨过一个包。

```
修前：2 秒丢 9 包（时间轴覆盖率 0.88）
timeBeginPeriod(1) 之后：丢 0 包（0.98~1.00）
```

```aardio
var winmm = ..raw.loadDll("winmm.dll");
winmm.api("timeBeginPeriod", "int(INT ms)")(1);   //进程级、幂等
```

---

## 8. 前端：Web Audio + 抖动缓冲

`AudioContext` + `createBufferSource` 直接播 PCM，**前端零解码**（不用 MSE、不用 MP3/AAC）：

```js
var ab = actx.createBuffer(channels, frames, rate);      // rate 用包头里的采样率
// int16: i16[k] / 32768 写进每个声道；float32: 直接 copyToChannel 语义
src.start(playTime);                                     // 排在时间轴上，不是立即播
playTime += ab.duration;
```

* 第一包不算欠流：`playTime = now + 0.2`（200ms 抖动缓冲）。
* `playTime < now` → 断过声，重置缓冲，`:欠流 +1`。
* `playTime - now > 0.6s` → 播放跟不上（标签页被挂起），跳一段追上，别让延迟滚雪球。
* 静音包：`playTime += frameCount / rate`，不建 buffer。
* 格式变化（包头 `sampleRate/channels/bits` 变了）：重置时间轴再继续。
* 连接初期（前 1 秒）允许丢 1 个包：总线只留最新一包，接入瞬间被覆盖是正常的。

## 9. 音画同步（两路合流）

**音频当主时钟**：音频包排进 `AudioContext` 后，它的排队延迟就是 `playTime - currentTime`。
视频包按**同一个延迟**上屏：

```js
showAt = arrival + (playTime - actx.currentTime) * 1000;
```

* **不要在视频侧再加固定余量**：加 120ms 后实测偏移就是 +116ms，白白毁掉同步。
* 实测偏移 = `视频实际延迟（到达到真正画出来，含解码）− 音频当前排队延迟`。
  这是两条管线排队时间之差，可以量化、可以断言（阈值 ±50ms，实测 +7ms）。
* 视频侧用 promise 链 `vchain = vchain.then(waitUntil(showAt)).then(paint)` 保证绘制顺序；
  超过 120ms 还没上屏的增量帧直接丢（关键帧除外）。

---

## 10. 怎么验证（照这个顺序做，别只截图）

1. **结构体自检**：`raw.sizeof` + 逐字节断言（`WAVEFORMATEX` 前 18 字节、`WAVEFORMATEXTENSIBLE` 的 cbSize 偏移）。
2. **线格式自检**：包头 24 字节逐字节比对 + 数据包 `kind` 必须为 0。
3. **默认采集链路（不过库）**：直接写一段探针，从 `CoInitializeEx` 一路到「读 2 秒」，
   打印 `hr`、包数、帧数、字节数——先把「能不能采到」和「库写得对不对」分开。
4. **看门测试**（无界面）：设备枚举 → 起线程 → 首包 → 2 秒统计 → 包长/位深热更新 → stop 后 `running=false`。
   另外加一条**解耦断言**：只 `import wasapi` 时 `dxgi` 必须为 `null`。
5. **Python 探针**：按线格式校验活流（包头自洽、seq 连续、时间轴覆盖率），而不只是「收到字节」。
6. **真实浏览器（CDP）**：headless Edge 打开页面 → 用 `Runtime.evaluate` 点「连接」→ 读页面自己的统计
   （包率 / 码率 / 缓冲 / 欠流 / 丢包）→ 再 `getImageData` 采样画布非黑像素 → 截图。

第 6 步注意：headless 的音频时钟不是严格实时的（没有真实声卡），缓冲会缓慢下滑、偶发一次补流，
所以阈值要放宽到「缓冲 50~500ms、欠流 ≤ 2」，不要拿真机的 0 去卡它。

---

## 11. 环境坑（Windows + Git Bash）

* **Git Bash 会把以 `/` 开头的参数改写成 Windows 路径**：`python test/audio_probe.py 8090 /audio/stream`
  里的 `/audio/stream` 会变成 `C:/Program Files/Git/audio/stream`，拼出的 URL 成为
  `127.0.0.1:8090C:/…`，最后是**系统代理**回你一个 `502 Bad Gateway: upstream connect failed`。
  传整条 URL，或加 `MSYS_NO_PATHCONV=1`。看到 502 先怀疑这个，别去查服务端。
* 起服务和验证必须在**同一次 shell 调用**里完成：调用结束会回收 aardio 进程。
