# Win32 / COM 互操作

aardio 的价值在于**不用 C 编译器就能直连 Win32**，代价是结构体布局和签名全靠自己写对。
本文件是「写得对 + 错得早知道」的模板集。

---

## 1. 载入 DLL 与声明函数

```aardio
//模块加载时取一次（放文件级），不要在每次调用里 loadDll
var d3d11Dll = ..raw.loadDll("d3d11.dll");
var dxgiDll  = ..raw.loadDll("dxgi.dll");

var apiCreateFactory1 = dxgiDll.api("CreateDXGIFactory1", "int(struct iid,ptr &ppFactory)");
var apiCreateDevice  = d3d11Dll.api("D3D11CreateDevice"
	, "int(pointer pAdapter,INT DriverType,pointer Software,INT Flags,pointer pFeatureLevels,INT FeatureLevels,INT SDKVersion,ptr &ppDevice,INT &pFeatureLevel,ptr &ppContext)");
```

签名规则：

| SDK 类型 | aardio 写法 | 尺寸 |
| --- | --- | --- |
| `HRESULT` / `BOOL` / `UINT` / `DWORD` | `INT` | 4 |
| `HWND` / `HANDLE` / 任意指针 | `pointer` 或 `ptr` | 4（32 位宿主） |
| 出参 `T*` | `ptr &name` / `INT &name` | 4 |
| 结构体传值 | `struct` | sizeof |
| 结构体出参 `T*` | `struct &name` | 4 |
| 结构体**数组**传值 | `struct` | sizeof |
| `LPCWSTR` | `wstring` / 直接传 aardio 字符串 | — |
| `void` 返回值 | `void(...)` | — |

`api()` 返回的是一个可直接调用的函数对象，**调用时按声明顺序接收所有出参**。

## 2. 最高频 bug：出参错位

```aardio
//声明：int D3D11CreateDevice(..., ID3D11Device **ppDevice, ..., ID3D11DeviceContext **ppContext)
var hr, device, featureLevel, context = apiCreateDevice(...);
```

真实签名是 `ppDevice, pFeatureLevel, ppContext` —— 中间还夹着一个 `FeatureLevel`。
一旦顺序写错，`context` 变量拿到的其实是别的指针，表现为**调用成功但后面必崩**。

排错手法：出参不确定时，用 `ptr` 接收并打印地址，逐个对照：

```aardio
var hr, a, b, c = api(...);
..string.format("%08X  %08X %08X %08X", hr >>> 0, a, b, c);
```

找不到的槽位用 `_` 占位，可读性最好：

```aardio
var hr, _, texturePtr = device.CreateTexture2D(desc, null, null);
```

## 3. 结构体声明

```aardio
namespace dxgi;

DXGI_OUTDUPL_DESC = class{
	struct ModeDesc = {          //← 嵌套必须写内联匿名 struct
		INT Width;
		INT Height;
		struct RefreshRate = { INT Numerator; INT Denominator; }
		INT Format;
		INT ScanlineOrdering;
		INT Scaling;
	}
	INT Rotation;
	INT DesktopImageInSystemMemory;
}

DXGI_OUTPUT_DESC = class{
	WORD DeviceName[32];         //定长数组这样写
	struct DesktopCoordinates = { INT left; INT top; INT right; INT bottom; }
	INT AttachedToDesktop;       //BOOL 用 INT，不要用 bool
	INT Rotation;
	pointer Monitor;             //32 位宿主 = 4 字节
}
```

三条铁律：

1. **`BOOL` / `BOOLEAN` 一律 `INT`**。用 aardio 的 `bool` 会短一截（或长度不同），后续所有字段错位。
2. **嵌套结构体不能引用别的 class**。`struct ModeDesc = DXGI_MODE_DESC()` 会失败——
   同文件里 class 的成员体要等文件加载到末尾才登记。必须写内联匿名 `struct X = { ... }`。
3. **不要用与内置类型同名的标识符**（`POINT`/`RECT`/`SIZE`/`STRING`...），会报
   `Can't modify the constant : 'POINT'`。加前缀：`dxPoint`、`dxRect`。

## 4. 结构体尺寸自检（必做）

结构体写错的后果是「API 返回成功但数据是垃圾」，极难定位。用期望值表把错误提前到加载期：

```aardio
class types{
	ctor(){ this.names = "结构体声明"; }
}

//x86 尺寸期望值（aardio 是 32 位宿主）
types.expected = {
	{"dxPoint";8};
	{"dxRect";16};
	{"DXGI_OUTDUPL_DESC";36};
	{"DXGI_OUTPUT_DESC";92};      //← 64 位是 96，这里是 92
	{"DXGI_ADAPTER_DESC1";304};
	{"DXGI_OUTDUPL_FRAME_INFO";48};
	{"D3D11_TEXTURE2D_DESC";44};
	{"D3D11_MAPPED_SUBRESOURCE";12};
	{"D3D11_BOX";24};
};

types.check = function(){
	var bad = {};
	for(i=1;#types.expected;1){
		var name = types.expected[i][1];
		var want = types.expected[i][2];
		var real = ..raw.sizeof(..dxgi[name]());
		if(real != want) ..table.push(bad, name ++ ": " ++ real ++ " != " ++ want);
	}
	return bad;
}
```

启动时调一次，把 `#bad` 写进日志；新增结构体时同时补一行期望值。

常用 x86 尺寸参考：`GUID` 16、`LUID` 8、`POINT` 8、`RECT` 16、`SIZE` 8、
`DXGI_MODE_DESC` 28、`DXGI_OUTPUT_DESC` 92、`DXGI_ADAPTER_DESC1` 304、
`DXGI_OUTDUPL_FRAME_INFO` 48、`D3D11_TEXTURE2D_DESC` 44、`D3D11_BOX` 24。

## 5. COM 接口：vtable 按槽位声明

```aardio
ID3D11DeviceContext = class{
	ptr QueryInterface = "int(struct iid,ptr &ppv)";   // 0
	ptr AddRef = "int()";                              // 1
	ptr Release = "int()";                             // 2
	ptr GetDevice = "void(ptr &ppDevice)";             // 3
	ptr v04 = "int()";                                 // 用不到的槽位写占位
	...
	ptr Map = "int(pointer pResource,INT Subresource,INT MapType,INT Flags,struct &pMappedResource)"; // 14
	ptr Unmap = "void(pointer pResource,INT Subresource)";                                            // 15
	...
	ptr CopySubresourceRegion = "void(pointer pDst,INT DstSub,INT DstX,INT DstY,INT DstZ,pointer pSrc,INT SrcSub,struct pSrcBox)"; // 46
	ptr CopyResource = "void(pointer pDst,pointer pSrc)";  // 47
}
```

- **槽位下标就是偏移**，注释里标出下标（`// 14`），以后加方法一眼能对；
- 用不到的槽位写 `ptr vNN = "int()";` 占位，不要跳号，也不要编造完整签名；
- 拿到的裸指针用 `raw.interface` 变成对象：

```aardio
var factory = ..raw.interface(factoryPtr, IDXGIFactory);
var adapter = ..raw.interface(adapterPtr, IDXGIAdapter1);
```

- GUID 从字符串转：

```aardio
import win.guid;
var iid = ..win.guid("{770AAE78-F26F-4DBA-A829-253C83D1B387}");
var hr, ptr = apiCreateFactory1(iid, null);
```

- **释放顺序**：子对象先于父对象（`dupl → output → adapter → context → device → factory`），
  每个 `Release()` 后把字段置 null，避免重复释放：

```aardio
_close = function(me){
	if(me.$dupl){ me.$dupl.Release(); me.$dupl = null; }
	if(me.$factory){ me.$factory.Release(); me.$factory = null; }
}
```

## 6. 字节缓冲区操作

```aardio
var buf = ..raw.buffer(width * height * 4);              //分配
var p = ..raw.toPointer(buf, (y * width + x) * 4);      //缓冲区 + 偏移 -> 指针（可交给 gdip）
..raw.copy2(dst, dstOffset, src, srcOffset, len);       //局部拷贝（按行拷最常用）
var bytes = ..raw.tostring(buf);                        //缓冲区 -> 字符串
var view = ..raw.convert(buf, T(), offset);             //把缓冲区某处当结构体读写
```

`raw.convert` 的视图**会穿透写回原缓冲区**，适合原地改结构体字段。
逐行拷贝大图时不要用 `raw.tostring` 再切片，`raw.copy2` 按行更省内存。

## 7. HRESULT 判断与打印

```aardio
var hr, ptr = api(...);
if(hr < 0 or !ptr){                                  //失败
	..error("失败：0x" ++ ..string.format("%08X", hr >>> 0), 2);
}
```

`SUCCEEDED` 等价于 `hr >= 0`；失败时先把 `hr` 转无符号再格式化，才能看到 `0x887A0027` 这种标准码。
常见 DXGI 码：`0x887A0027 WAIT_TIMEOUT`（无新帧）、`0x887A0026 ACCESS_LOST`（会话失效，需重建）、
`0x887A0028 SESSION_DISCONNECTED`、`0x887A0022 NOT_CURRENTLY_AVAILABLE`。

## 8. GDI+ 编码图片（JPEG/PNG）

```aardio
import gdip;

//从 BGR(A) 像素直接构造位图并编码，不需要先建 HBITMAP
var bmp = ..gdip.bitmap(w, h, 0x22009 /*_GdipPixelFormat32bppRGB*/, ptr, stride);
var buf = bmp.saveToBuffer("*.jpg", 75);
bmp.delete();
var jpeg = ..raw.tostring(buf);
```

- `stride` 通常是 `w * 4`；指针指向该矩形左上角像素；
- 格式串用 `"*.jpg"` / `"*.png"`，第二参数是质量；
- `bmp.delete()` 必须调用，否则 GDI+ 句柄泄漏（长时间推流会耗尽）。

## 9. 抓屏 / DXGI 的关键常量与顺序

```aardio
DXGI_FORMAT_B8G8R8A8_UNORM = 87;
D3D11_SDK_VERSION = 7;
D3D11_CREATE_DEVICE_BGRA_SUPPORT = 0x20;
D3D11_USAGE_STAGING = 3;
D3D11_CPU_ACCESS_READ = 0x20000;
D3D11_MAP_READ = 1;
D3D_DRIVER_TYPE_UNKNOWN = 0;   //已指定 adapter 时必须用 UNKNOWN，不能用 HARDWARE
```

顺序：`CreateDXGIFactory1` → `EnumAdapters1` → `EnumOutputs` → `CreateD3D11Device(adapter)` →
`output.QueryInterface(IID_IDXGIOutput1)` → `DuplicateOutput(device, &dupl)` → 建 STAGING 纹理。

要点：
- STAGING 纹理与桌面纹理**同尺寸同格式**，`BindFlags = 0`、`CPUAccessFlags = READ`、`MiscFlags = 0`；
- 抓到帧后先 `CopyResource`（整屏）或 `CopySubresourceRegion`（脏矩形）到 STAGING，再 `Map/Unmap` 读；
- `Map` 的出参是结构体，必须给 `struct &` 且先实例化；
- 释放帧必须调 `ReleaseFrame()`，否则下次 `AcquireNextFrame` 一直超时。

## 10. 排查顺序（照这个顺序查，别跳）

1. `raw.sizeof` 对不对 → 自检表；
2. 每条 `api()` 调用的**出参个数与顺序**是否与 SDK 声明一致；
3. `raw.interface` 用的接口 class 槽位下标是否正确；
4. HRESULT 是否 < 0，打印十六进制码查含义；
5. 指针是否为 null（很多接口失败仍返回 S_OK 但指针为空）；
6. 释放顺序是否「子先父后」。
