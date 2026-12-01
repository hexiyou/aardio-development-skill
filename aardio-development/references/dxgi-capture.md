# DXGI Desktop Duplication 实战拆解

本案例的完整实现放在 `aardio-DXGI-Sample`（`lib/dxgi/` 六个文件约 1400 行）。
这里记录**设计决策与踩过的坑**，照这个骨架做屏幕采集类项目可以少走两天弯路。

---

## 1. 管线与调用顺序

```
CreateDXGIFactory1
  → EnumAdapters1(i) → GetDesc1            //挑显卡
  → EnumOutputs(j) → GetDesc → AttachedToDesktop   //挑显示器
  → D3D11CreateDevice(adapter, DRIVER_TYPE_UNKNOWN, BGRA_SUPPORT)
  → output.QueryInterface(IID_IDXGIOutput1)
  → output1.DuplicateOutput(device)         //拿到 IDXGIOutputDuplication
  → 建一张同尺寸 STAGING 纹理（CPU_ACCESS_READ）
  → 循环: AcquireNextFrame → 拷纹理 → GetFrameDirtyRects → ReleaseFrame
```

必须用 `D3D_DRIVER_TYPE_UNKNOWN`（0），不能 `HARDWARE`——指定了 adapter 时用 HARDWARE 会返回
`DXGI_ERROR_INVALID_CALL`。设备创建 flags 至少要带 `D3D11_CREATE_DEVICE_BGRA_SUPPORT`。

## 2. 脏矩形：只用原生 API，不要自己逐像素比

```aardio
var info = DXGI_OUTDUPL_FRAME_INFO();
var hr, texturePtr = dupl.AcquireNextFrame(timeoutMs, info);
// hr == 0x887A0027 (WAIT_TIMEOUT) 表示这段时间画面没变，正常返回 null

var dirty = dupl.GetFrameDirtyRects(...);   //画面变化区
var moved = dupl.GetFrameMoveRects(...);    //窗口整体移动区
```

三条经验：

1. **两类矩形都要当脏区**：`move rects` 只告诉你"内容从 A 搬到 B"，A 和 B 两端都要重画，
   否则拖动窗口会留残影；
2. **只拷外接矩形**：把本帧所有脏矩形合成一个 bounding box，一次 `CopySubresourceRegion` +
   一次 `Map`，比逐矩形拷快得多（Map 是最贵的操作）；
3. **第一帧强制整屏**：接收端没有历史画面，给增量等于给空白。

## 3. 鼠标指针是独立通道

Desktop Duplication **不会**把光标画进桌面纹理。要显示鼠标必须：

```aardio
var shapePtr = dupl.GetFramePointerShape(...);   //位图数据 + DXGI_OUTDUPL_POINTER_SHAPE_INFO
var pos = info.PointerPosition;                   //可见性 + 热点坐标
```

三种格式都要处理：`MONOCHROME(1)` / `COLOR(2)` / `MASKED_COLOR(4)`。
单色光标的高度是「AND 掩码 + XOR 掩码」两倍，绘制时只取一半。

两个关键细节：

- **合成到临时缓冲区**再编码，不要写进桌面缓冲（否则下一帧的脏矩形会把光标当成画面变化，越滚越大）；
- **光标移走后要重画旧位置**，否则屏幕上会留下"鬼影"。做法是把上一帧的 `cursorRect` 也加入本帧重绘列表。

## 4. `DESKTOP_LOST`：一定会遇到，必须能自愈

以下操作都会让 `AcquireNextFrame` 返回 `0x887A0026 DXGI_ERROR_ACCESS_LOST`：
切换用户、UAC 提权、锁屏/解锁、改分辨率、切换独显/核显、远程桌面连接。

处理方式：**不让线程退出，而是重建会话**。

```aardio
try{
	frame = cap.grab(200);
}
catch(e){
	if(tostring(e) == "DESKTOP_LOST"){
		cap.close();
		..sleep(800);            //给系统一点时间
		cap.open();              //重建，失败就下一轮再试
		bus.set("reopens", reopens + 1);
		//通知客户端：旧画面不可信
		bus.set("reopenFlag", true);
	}
}
```

重建后要发一个「会话已重建」标志，让接收端清空画布再收新帧。

## 5. 编码策略

- 每块脏矩形**单独编码成 JPEG**，接收端按坐标贴图 —— 比整屏编码省 90% 流量；
- 静止画面零流量，靠**每秒一个心跳包**保活（客户端据此判断连接是否还活着）；
- 脏矩形过多时**合并成一个外接矩形**（本案例阈值 24 个），避免"几百个小图"把编码开销炸掉；
- `gdip.bitmap` 用完必须 `delete()`，长时间推流否则 GDI+ 句柄泄漏。

实测（GTX 1660 / 1920×1080 / 32 位宿主）：单帧 `grab` 平均 11.6ms，
JPEG 质量 75 时全屏关键帧约 150~200KB，静止时每秒只有几十字节的心跳。

## 6. 线格式：有现成接收端就抄它，别自己设计

```
头 12B : 'S''S' | kind(u8) | flags(u8) | w(u16) | h(u16) | payloadLen(u32)
记录   : x,y,w,h(u16×4) + jpegLen(u32) + 紧跟它自己的 JPEG 字节（记录与 JPEG 交错）
kind   : 0 = 关键帧（先清画布），1 = 增量补丁
flags  : 规范里叫 reserved、接收端忽略 → 可复用成 心跳/REOPEN/CONFIG
```

**为什么不再用自研格式**：本工程原先的 `DXR1` 格式（4 字节魔数 + 28B 握手 + 40B 帧头 +
头集中/数据集中）在自家页面上跑得很好，但**现成的前端模板一个包都认不出来**：
用真实抓包喂接收端的解析逻辑，得到 `accepted=0 / packets=0 / desyncSkips=1534047`。
改发送端去兼容现成接收端，比让所有前端改一版便宜得多。

三条可迁移的经验：

1. **长度字段的语义要写进注释**（「只算载荷」还是「含头」），这是跨语言最常见的分歧点；
2. **记录与载荷交错更省事**：接收端按「读记录头 → 读 jpegLen 字节 → 下一条」顺序推进即可，
   不必维护「头部区/数据区」两套偏移；反过来如果你的接收端要求集中布局，那就集中，**以接收端为准**；
3. **每个包自带魔数 + 长度**：错位时能靠魔数重新对齐，不必断开重连。

新客户端连接流程：**首包直接给整屏关键帧**（不再有握手包），之后按序号接增量。
不再需要单独握手，是因为包头里已经带了画布尺寸。

更细的写法（结构体对齐撑大头部、字节级自检、reserved 复用、四层验证）见
`references/binary-protocol.md`。

## 6.1 四道性能闸门（缺一个就会「能看但不好用」）

纯脏矩形只能决定「发多少」，不能决定「多久发一次」「多大分辨率发」。要能实用，还需要：

| 闸门 | 参数 | 作用 |
| --- | --- | --- |
| 帧率上限 | `targetFps`（0=不节流） | 先睡够间隔再抓；睡的时候 DXGI 把变化累积在内部元数据里，内容不会丢 |
| 分辨率下采样 | `maxWidth`（0=不缩放） | GDI+ bicubic 缩放后再编码，4K 屏带得动 |
| 脏矩形合并上限 | `mergeLimit` | 去重 → 相邻合并 → 按中心归桶（O(n)，一次遍历），碎片数量封顶 |
| 周期关键帧 | `keyframeIntervalMs` | 兜住「一直没有大变化、但客户端早就漂了」 |

再加一条：**脏面积占比超过阈值（如 0.55）就改发关键帧**——整屏都在动时，
发几百个小切片反而比一张整屏 JPEG 更贵。

参数放跨线程总线上（`opt.*` 键），HTTP 线程改完下一轮采集就生效 = 热更新，不用重启不断流。

## 7. 这一层的坑清单

| 现象 | 原因 | 修法 |
| --- | --- | --- |
| 设备创建失败 | `DRIVER_TYPE` 用了 HARDWARE | 指定 adapter 时用 `UNKNOWN`(0) |
| `Map` 崩溃 / 数据错位 | `D3D11_MAPPED_SUBRESOURCE` 传成了指针 | 声明 `struct &`，先实例化再传 |
| 第二次抓帧一直超时 | 上一帧没 `ReleaseFrame()` | 每帧必须释放，异常路径也要释放 |
| 画面撕裂/残影 | move rects 只重画了目标区 | 源区也加入脏区 |
| 拖动窗口后残留 | 光标旧位置没重绘 | 把上一帧 cursorRect 加入本帧 |
| 内存持续增长 | GDI+ bitmap 未 delete | 每次都 `bmp.delete()` |
| 多显示器抓错屏 | 直接用了 `EnumOutputs(0)` | 按 `AttachedToDesktop` + 坐标排序后再选 |
| 提权后画面卡死 | 没处理 ACCESS_LOST | 重建会话并通知客户端 |
| 界面显示在跑、帧序号却不再增长 | 采集线程内某轮抛异常后**静默退出**，外面完全看不出来 | 主循环**整轮**包 `try/catch`：把 `error` / `lastErrorAt` / `lastErrorCount` 写进总线，外部一眼可见 |
| 客户端画布是黑的/拼不起来，服务端字节数正常 | 关键帧被标成了补丁（`true ? 0 : 1` == `1`，见 `language-pitfalls.md` §18） | 线格式常量 `0` 不要放进三元真分支；自检里**关键帧和补丁各断言一次** |
| ROI / 下采样之后客户端拿到的画布尺寸还是旧的 | 尺寸只在「抓帧」这条分支里写总线，「按需关键帧」那条路径没写 | 把尺寸更新**统一移到发布处**，让所有出图路径都经过它 |

## 8. 分层方式（值得照抄）

```
types.aardio            纯声明：结构体 + COM 接口 + 常量 + 尺寸自检
cursor.aardio           纯算法：指针位图合成，输入字节、输出像素
desktopDuplication.aardio  有状态：一个 Duplication 会话，grab() 返回一帧
frameStream.aardio      纯协议 + 总线：线格式打包、跨线程共享
captureLoop.aardio      线程：自动重建、心跳、快照请求
liveStream.aardio       对外：控制对象 + 把字节流写进任意 response（不碰 HTTP 库）
streamServer.aardio     可选范例：自己包一套 HTTP 服务端（不在 _.aardio 的 import 链里）
```

下层不 import 上层，`types/cursor/frameStream` 完全不依赖 GUI 和网络，
所以能单独拷走复用。这一层一层的划分，比"一个大文件写完"后期好改十倍。

注意 `liveStream` 与 `streamServer` 的分工：前者只认「一个能 write 的响应对象」，
宿主用 `simpleHttpServer`、自写 socket、WebSocket 都能接；后者才是"替你起服务端"的封装。
把 HTTP 关系统统塞进库里，是这类库最难迁到老项目的原因。
