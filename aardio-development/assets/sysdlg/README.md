# sysdlg —— Vista+ 新版系统文件对话框（打开 / 保存 / 选文件夹）

aardio 标准库只给了**文件夹**的新版封装（`fsys.dlg.dir` / `dirs`，内部 `IFileOpenDialog` +
`FOS_PICKFOLDERS`）；**打开/保存文件仍是 XP 时代的 `OPENFILENAME`**（`fsys.dlg.open` /
`saveOp`）—— 小窗口、不能缩放、**不能输入路径定位**。这个文件补齐后两个。

## 用法

把这个文件放进工程 `lib/sysdlg/dlg.aardio`，先写索引 `lib/sysdlg/_.aardio`：

```aardio
//lib/sysdlg/_.aardio
import sysdlg.dlg;
namespace sysdlg;
```

然后：

```aardio
import sysdlg;

var f = sysdlg.dlg.open("文本文件|*.txt|所有文件|*.*","选择清单",null,winform.hwnd);
if(f){ ... }

var out = sysdlg.dlg.save("文本文件|*.txt","导出日志",null,winform.hwnd,"日志.txt","txt");

var dirs = sysdlg.dlg.dir(null,winform.hwnd,"选择文件夹","导入",true);  //true=多选，返回数组
```

签名：

| 函数 | 参数 |
| --- | --- |
| `open(filter,title,initialDir,hwndOwner,defFile)` | 返回路径；取消返回 `null` |
| `save(filter,title,initialDir,hwndOwner,defFile,defExt)` | 同上；覆盖时确认 |
| `dir(initialDir,hwndOwner,title,okLabel,multiSel)` | `multiSel=true` 返回字符串数组，否则单串 |

`filter` 写法与 `fsys.dlg` 一致：`"描述\|*.ext\|描述2\|*.ext2"`。
`hwndOwner` 既接受 `winform` 对象也接受裸句柄。

## 三个必须记住的点

1. **`clientGuid` 是"记住窗口大小"的开关**。`IFileDialog` 按 GUID 记住上次位置尺寸；
   不传就每次都弹系统默认的小方块（用户会以为"改不成大对话框"）。文件里预置了三个不同 GUID，
   分别给打开/保存/选文件夹用，按需换成自己生成的。
2. **文件类型数组必须 `{struct array[] = specs}`**（元素 `{ustring name; ustring spec}`）。
   写成 `{struct arr = specs}` 会在 raw 回调里炸 `RAW CALLBACK ERROR`；库里自带的
   `setFileTypes` 还有个 `filerSpec` 笔误，所以直接调底层 `$SetFileTypes`。
3. **别想用 `PrintWindow` 截图验证**：对话框内容是 DirectUIHWND 自绘，抓出来是纯白。
   断言尺寸（约 960×540）+ 存在 `ToolbarWindow32`（文本含"地址:"）+ 底部 `Edit` 即可。

## 已验证

来自 `aardio-MultiRename` 工程实测（Win11）：三处对话框均为 960×540、带地址栏、
可输入路径定位、各自记住尺寸；「选文件夹」支持多选并按数组返回、重复项由调用方去重。
