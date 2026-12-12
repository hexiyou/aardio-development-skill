# 多行多列列表 与 CSV 导入导出

「一张表 + 读进来 + 写出去」是 aardio 工具类程序最常搭的骨架（批量改名、对账、台账、素材整理）。
本篇两半：前半是 **listview 当表格用**的正确姿势，后半是 **CSV 编解码与导入语义**。
所有数字与结论都来自实测工程 `aardio-MultiRename`（8 列列表 + 192 条引擎自检 + 44 条真 exe/真盘 E2E）。

---

## 0. 先选控件

| 需求 | 用什么 | 说明 |
| --- | --- | --- |
| 多列、要勾选、要排序、单元格文本 | `cls="listview"` | 系统控件，列宽/行高/多选/滚动全归系统管，最省事 |
| 上面再加「单击单元格就地改字」 | `win.ui.grid(lv)` | 标准库补丁，往 lv 里塞一个浮层 `edit`；细节见 `gui-and-project.md` §11 |
| 单列日志、纯文本行 | `listbox` / `richedit` | 别拿它当表格（无列概念） |
| 合并单元格 / 每行高度不同 / 单元格内放控件 | 自绘或内嵌 WebView | listview 做不到，别硬凑 |

listview 的创建只要一行，**别漏 `checkbox` 与 `fullRow`**：

```aardio
lv={cls="listview";left=22;top=302;right=1178;bottom=590;
	bgcolor=0xFFFFFF;edge=0;fullRow=1;gridLines=1;checkbox=1;
	font=LOGFONT(h=-12;name='Microsoft YaHei UI';quality=3)};
```

- `checkbox=1`：每行左侧出现复选框（真正可点的那个小方框）；
- `fullRow=1`：整行高亮（否则只有第一列反色，看着像坏了）；
- `gridLines=1`：画网格线。三件套缺一个，用户都会觉得"这不是表格"。

---

## 1. 数据源与视图分离

**列表只是视图**：真实数据放 model（`$items` 数组），界面上永远通过
`model.rows(i)` / `model.item(i)` 现取。这样加字段、改算法、导出都不碰列表代码。

```aardio
var syncList = function(){
	syncing = true;                        //★ 重建期间挡掉 onCheckedChanged 回写
	winform.lv.setRedraw(false);           //★ 否则每 addItem 都会重画一次，行数一多就明显卡
	winform.lv.clear();
	for(i=1;model.count();1){
		winform.lv.addItem(model.rows(i)); //★ 一次加整行，比逐列 setItemText 快
		winform.lv.setChecked(i,model.item(i).checked);   //★ clear 之后勾选态要逐行恢复
	}
	winform.lv.setRedraw(true);
	winform.lv.redraw();
	syncing = false;
	layoutColumns();
	updateStatus();
}
```

四条硬约束：

1. **`clear()` 会把勾选态一起清掉**，重建后必须逐行 `setChecked(i, ...)` 补回来；
2. **`setRedraw(false/true)` 必须成对**，中间不要 `win.delay` 或弹框（会画成空白）；
3. **重建期间要挡事件**：`setChecked` 会发 `LVN_ITEMCHANGED`，回调里再回写 model 就是
   「边重建边改数据」；用一个 `syncing` 标志在回调首行 `if(syncing) return;`；
4. **行号一律 1 基**（`lv.addItem` 第 1 行是 1、`setItemText(值,行,列)` 行与列都是 1 基），
   只有直接发 `LVM_*` 原生消息时才是 0 基（`LVITEM.iItem`）。

**只改某几列文字时不要重建**（改规则就重算预览，这种是高频动作）：

```aardio
var updatePreviewCells = function(){
	var n = model.count();
	if(!n) return;
	winform.lv.setRedraw(false);
	for(i=1;n;1){
		var r = model.rows(i);
		winform.lv.setItemText(r[3],i,3);    //★ 签名是 (文本, 行, 列)
		winform.lv.setItemText(r[4],i,4);
	}
	winform.lv.setRedraw(true);
	winform.lv.redraw();
}
```

---

## 2. 列宽：永远自己算

`grid.setColumns(titles)` 只传标题时，列宽是**按标题字数比例估的近似值**，不是固定宽，
窗口变化也不跟随（`listview.aardio:909-960`）。第二参只有传**数字数组**才生效。
所以精确布局一律手算：

```aardio
layoutColumns = function(W){
	if(!W){ W = winform.getClientRect().right; }   //★ 不是 winform.width（那是含边框标题栏的外框）
	var fixedW = 235 + 56 + 250 + 92 + 74 + 158 + 54;
	var rest = W - 44 - fixedW;                     //44 = 左右边距
	if(rest < 120){ rest = 120; }                   //★ 给最后一列留下限，否则窄窗口被压成 0
	winform.lv.setColumnWidth(235,1);
	winform.lv.setColumnWidth(56,2);
	//……逐列显式设
	winform.lv.setColumnWidth(rest,8);              //剩余全给最后一列（路径这种长文本）
}
```

- **调用时机**：① `syncList()` 末尾；② 窗口 `preadjust(cx,cy)` 里传 `cx`。
  只在 `onSize` 里调会晚于重绘，出现「列宽已变、旧文字还在」的残影；
- 某一列要显示「`→ 2026-12-11 13:52:57`」这种带前缀的时间，宽度得按**最长可能文本**留，
  否则尾巴被截（本项目给 158px，@-12 字体实测刚好）；
- 不要在循环里反复 `setColumnWidth` 后又 `redraw()`，一次性设完再 `redraw()`。

---

## 3. 勾选列：用 `onCheckedChanged`，别自己解析 `LVN_ITEMCHANGED`

标准库已经把位运算封装好了（`ctrl/listview.aardio:1192`）：

```aardio
//checked = 现在是否勾选；item = 行号（1 基）
winform.lv.onCheckedChanged = function(checked,item){
	if(syncing) return;                 //★ 程序批量 setChecked 时不回写
	var it = model.item(item);
	if(!it) return;
	it.checked = checked;               //别写成 checked ? false : true（三元真分支落假值会退化）
	markDirty();
}
```

对应实现 `(newStateImage >> 12) != 1`，即 `LVIS_STATEIMAGEMASK` 第 12 位起不等于 1。
自己挂 `onItemChanged` 判 `(uChanged & 8) && (uNewState & 2) && !(uOldState & 2)` 也能跑，
但那是把标准库已经写好的东西再抄一遍，而且极易把 `uOldState` 漏掉——漏了就等于"选中/反选全当勾选变化"。

批量设置勾选（全选 / 反选 / 从模型回灌界面）：

```aardio
var applyChecks = function(){
	var n = model.count();
	syncing = true;
	winform.lv.setRedraw(false);
	for(i=1;n;1){ winform.lv.setChecked(i,model.item(i).checked); }
	winform.lv.setRedraw(true); winform.lv.redraw();
	syncing = false;
	updateStatus();
}
```

**「勾选」与「选中」是两套状态，别混**：

| | 谁在用 | 读写 API |
| --- | --- | --- |
| 勾选（checkbox） | 真正的执行开关（"处理这些行"） | `lv.getChecked(i)` / `lv.setChecked(i,v)` / `onCheckedChanged` |
| 选中（selected） | 菜单作用目标（"对选中的行做某事"） | `lv.selected`（读=表、写=传表则多选）/ `lv.selIndex` / `lv.setSelected(row)` |

做「全选/反选」这类菜单时，最好**顺手把 `lv.selected` 同步过去**，让"选中的行"
恰好等于"会被执行的行"，用户接着点「对选中项做 X」不用再框一遍：

```aardio
var selectCheckedRows = function(){
	var sel = {};
	for(i=1;model.count();1){ if(model.item(i).checked) ..table.push(sel,i); }
	winform.lv.selected = (#sel ? sel : null);   //★ 传 null 清空，传表=多选
}
```

---

## 4. 排序：模型侧排，排完重建

`win.ui.grid` 已经接管表头点击：点列头时它自己画箭头，然后回调 `onSortColumn(col,desc)`。
**返回 `true` 表示"我处理了"**，返回其它值它可能会再按自己的默认逻辑排一遍。

```aardio
grid.onSortColumn = function(col,desc){
	pushConfig();                 //排序前先把界面上的规则存回配置，否则重算用的是旧规则
	model.preview();
	model.sortBy(col,desc);       //★ 在模型里排
	syncList();                   //★ 排完必须重建列表，否则界面顺序和模型顺序不一致
	return true;
}
```

排序本身有两个坑：

1. **`table.sort` 不稳定**（相等元素相对顺序会变），而"按状态排"这类列大量重复值，
   一排序行就乱跳；且 aardio 的比较函数**只有一个参数**（`lambda(next) owner.k < next.k`），
   不能写 `function(a,b)`（见 `language-pitfalls.md`）。所以自己写**稳定归并排序**
   （下面两段里的 `myapp` 换成你自己的库名；`_mergeSort` / `_keyOf` 是命名空间级成员，
   同命名空间的其它函数要用 `..myapp._xxx` 调）：

```aardio
_mergeSort = function(arr, cmpf){          //cmpf(a,b) 返回 true 表示 a 应排在 b 前面
	if(#arr < 2) return arr;
	var mid = ..math.floor(#arr / 2);
	var left, right = {}, {};
	for(i=1;mid;1){ ..table.push(left,arr[i]); }
	for(i=mid + 1;#arr;1){ ..table.push(right,arr[i]); }
	left = ..myapp._mergeSort(left,cmpf);
	right = ..myapp._mergeSort(right,cmpf);
	var out = {}; var i, j = 1, 1;
	while(i <= #left && j <= #right){
		if(cmpf(left[i],right[j])){ ..table.push(out,left[i]); i = i + 1; }
		else{ ..table.push(out,right[j]); j = j + 1; }
	}
	while(i <= #left){ ..table.push(out,left[i]); i = i + 1; }
	while(j <= #right){ ..table.push(out,right[j]); j = j + 1; }
	return out;
}
```

2. **排序键必须归一化**，否则"按大小排"变成"按字符串排"：

```aardio
_keyOf = function(it, col){
	if(col == 1) return ..string.lower(it.name);          //文本：大小写不敏感
	if(col == 5){ return ..string.format("%012d",it.size); }  //★ 数值零填充成定长串
	if(col == 6) return ..myapp._timeCell(it);          //时间是 "YYYY-MM-DD HH:MM:SS"，字典序=时间序
	if(col == 7){ if(it.isDir) return "2文件夹"; return "1文件"; }  //★ 前缀数字控制"文件先于文件夹"
	return ..string.lower(it.dir);
}
```

- 排序键**不能返回 `null`**（`it.statusText : ""` 兜一下），否则比较函数里两边都可能为 null；
- 空值/异常值单独安排（比如"非法"排最后），别让它们随机插在中间。

---

## 5. 多选与右键菜单

listview 自带 `onRightClick`，**不用**自己挂 `WM_CONTEXTMENU`：

```aardio
var lvMenu = win.ui.popmenu(winform);
lvMenu.add("编辑新文件名",function(id){ /*…*/ });
lvMenu.addSeparator();                        //★ 分隔线用 addSeparator()，不是 add("-")
lvMenu.add("全选",function(id){ … });

winform.lv.onRightClick = function(item,subItem,nm){
	if(item){ winform.lv.setSelected(item); }  //★ 右键的那行不是当前行时，先把它设为当前
	lvMenu.popup();                            //菜单 id 由 add 自动分配，不用自己编号
}
```

- **先在右键处把该行设为选中**：否则用户右键第 5 行、当前焦点停在第 1 行，
  菜单里"编辑新文件名"改的是第 1 行——这类 bug 用户会描述成"点错行"；
- 菜单项要**按选中数量分支**：0 选中时给提示（"先选中要处理的行"）而不是静默什么都不做；
- 批量操作前**必须二次确认**，并且文案里写清受影响条数（`所选 %d 项中有 %d 项…`）；
- 右键时如果 `win.ui.grid` 正在原地编辑，先 `lv.setFocus()` 结束编辑，否则会弹出 EDIT 自己的
  「撤销/剪切/粘贴」菜单（见 `gui-and-project.md` §11 第 5、6 条）。

---

## 6. 跨进程读写列表（自动化 / 排障）

**这是最容易把被测程序搞崩的地方**，先记住结论再动手：

| 想做的事 | 能不能跨进程做 | 怎么做 |
| --- | --- | --- |
| 取行数 | ✅ 安全 | `SendMessage(LVM_GETITEMCOUNT)`，返回整数无指针 |
| 取某行某列文字 | ⚠️ 麻烦 | `LVM_GETITEMTEXT` 要跨进程缓冲区，别用；让程序自己导出状态更省事（见下） |
| 取行坐标 | ❌ 危险 | `LVM_GETITEMPOSITION` / `LVM_GETSUBITEMRECT` 带指针，**Windows 不会把缓冲区编到目标进程** → 目标进程 AV |
| 设置选中/勾选 | ❌ 危险 | `LVM_SETITEMSTATE` 带 `LVITEM*`，同样崩 |

崩起来的症状是目标进程直接消失（或界面卡死），事件日志里是
`Application Error` + `COMCTL32.dll` + `0xc0000005`：

```
python test/e2e_probe.py            # 探针照常跑完，然后用户的程序没了
Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Application Error'}
# 模块 COMCTL32.dll、偏移 0xb9955 → 就是这条
```

替代做法（本项目 E2E 跑了 44 条，零崩溃）：

- **坐标靠算**：表头子窗口 `SysHeader32` 高 **24**，行高 **20**（实测 @-12 字体 + 默认行距），
  第 n 行中心 y = 列表客户区顶 + 24 + 20×(n−1) + 10；x 用 `LVM_GETCOLUMNWIDTH` 累加（纯整数，安全）；
- **点击用真实鼠标**：`SetCursorPos` + `mouse_event`，别指望 `SendMessage(WM_LBUTTONDOWN)` 能触发编辑；
- **确需设选中**：`VirtualAllocEx` 在目标进程分配 + `WriteProcessMemory` 写 `LVITEM`，再把那个地址当
  `lParam` 发消息（`LVITEM.iItem` 是 **0 基**，行号是 1 基，别忘 `-1`）；
- **最省事的办法**：让程序自己开一个排障通道——主窗口收到一个私有消息（如 `WM_APP+1`）时，
  把「行数 / 每行文本 / 勾选态 / 统计 / 配置 / 日志尾部」整体写到 `test/_out/state.txt`。
  自动化只读这个文件，比跨进程抠控件稳一百倍，也不受 DPI/字体影响：

```aardio
//main.aardio：正常使用永不触发，只有自动化会投递
winform.wndproc__[0x8001/*_WM_APP+1*/] = function(hwnd,message,wParam,lParam){
	dumpState();     //写 #rows=N、每行 \t 分隔、#stats、#log…
	return 0;
}
```

> 手工核对时还有一条：`IsWindowVisible` 判不出 grid 的浮层编辑框是否"还握着鼠标捕获"，
> 提交编辑后要往列表空白处点一下再继续（`gui-and-project.md` §11）。

---

## 7. CSV：先判断标准库够不够

`import string.csv;` 之后 `string.csv` 是一个 class（**不 import 就是 `null`**，报
`{Attempt to}:call {Kind}:method(table) {Name}:'csv' {Type}:null`）。
实测（`aardio-MultiRename/test/probe_csv.aardio`，日志 `test/_out/probe_csv.log`）：

| 能力 | `string.csv().parse(str)` 实测 |
| --- | --- |
| 字段内换行 | ✅ 支持，`a,"x␍␊y",c` → 3 个字段，中间那个含真换行 |
| 空字段 | ✅ 保留，`a,,b,,` → **5** 个字段（`["a","","b","",""]`） |
| 引号转义 `""` | ✅ 正确，`a,"x""y",c` → `x"y` |
| Markdown 表格 | `parse(str,true)` 时会**自动**跳过分隔行 `|---|`、trim 单元格、解 HTML 实体（`&nbsp;` 等） |
| 逐行迭代 `each(path)` | ❌ **跨行字段会被拆断**：同一份 `a,"x␍␊y",c` 文件，`parse` 得 **2** 条记录，`each` 得 **3** 条 |

结论：**只是"把 CSV 读成二维表"，标准库默认模式就够了**（不要传 `hasHeader=true`，那会启用
Markdown 那套"智能"处理）。什么时候才值得自己写一层：

1. 需要**表头契约校验**（列数、每列表头文案都对得上才收，否则整包拒绝）；
2. 需要**分层错误**（"文件夹级"问题和"某一行有问题"要分别处理，前者拒绝整包、后者跳过该行）；
3. 需要**明确的诊断文本**（"文件末尾有未闭合的引号"比"解析失败"有用得多）；
4. 不想被实例上的隐式 `dataTable` 状态缠住（连续 `parse` 会互相覆盖）。

本项目 `lib/renamer/csvio.aardio`（167 行）就是这类实现，下面拆开讲。

顺带一条反直觉的**好消息**：**`string.split` 会保留空字段**（实测 `a,,b` → 3 项，中间是 `""`），
所以"没有引号"的 CSV 行可以直接 `string.split(line,",")`，走 C 层，几万行也不慢；
只有带引号的行才需要进状态机。

---

## 8. 编码器（RFC4180）

```aardio
_needQuote = function(f){        //只有这四种字符才需要引号
	if(!#f) return false;
	if(..string.indexOf(f,",")) return true;
	if(..string.indexOf(f,'"')) return true;
	if(..string.indexOf(f,'\r')) return true;
	if(..string.indexOf(f,'\n')) return true;
	return false;
}

_escape = function(f){
	if(!..csvkit.csvio._needQuote(f)) return f;
	var inner = ..csvkit.text.replaceLiteral(f,'"','""');   //内部引号翻倍
	return '"' ++ inner ++ '"';
}

encode = function(rows){         //二维数组 → 整份文本
	var lines = {};
	for(i=1;#rows;1){ ..table.push(lines,..csvkit.csvio.encodeRow(rows[i])); }
	return ..table.concat(lines,'\r\n') ++ '\r\n';           //★ 行尾 CRLF，末行也要
}
```

`replaceLiteral` 是自己封的字面量替换：**`string.replace` 的模式语法会吃掉 `.` `:` 等字符**
（实测 `string.replace("a.b",".","_")` 得到 `___`，3 次），要么加 `@` 前缀
（`string.replace(s,"@" ++ '"',...)`，`@` 是普通字符串替换），要么直接 `indexOf` + 拼接。

---

## 9. 解析器：性能技巧与边界

朴素实现是"逐字符扫描整份文本"，几万行时慢。本项目的做法是**先按行切，再判断这一行是否完整**：

```aardio
parse = function(text){
	var lines = ..string.split(text,'\n');       //★ 先切成行（C 层，快）
	var rows = {}; var pending = "";
	for(i=1;#lines;1){
		var line = lines[i];
		if(#line && ..string.right(line,1) == '\r'){ line = ..string.left(line,#line - 1); }
		var acc = pending ++ line;  pending = "";

		//★ 引号数为奇数 = 这一行引号还没闭合，字段里带换行，拼到下一行继续
		//单引号串里 @" 就是两个字符（@ 前缀 = 普通字符串替换，不加就按模式语法匹配）
		var _noQuote, qn = ..string.replace(acc,'@"',"");
		if(qn % 2 == 1){ pending = acc ++ '\n'; continue; }
		if(!#..string.trim(acc)) continue;        //空行跳过

		if(qn > 0){ ..table.push(rows,..csvkit.csvio._parseRecord(acc)); }  //含引号才进状态机
		else{ ..table.push(rows,..string.split(acc,",")); }                  //纯字段行走 C 层
	}
	if(#pending) return null, "文件末尾有未闭合的引号";
	if(!#rows) return null, "文件里没有数据行";
	return rows, "";
}
```

要点：

- **引号奇偶判定**是这套做法的核心：多数行（无引号）直接 `split`，只有跨行字段的行才拼；
- 拼行时 `pending = acc ++ '\n'`：原文件的 CRLF 在逐行阶段被剥掉了，字段内换行最终是 **LF**。
  如果需要字节级往返一致，就别剥 `\r`（但那样"行"概念会变复杂）；
- **未闭合引号必须报错**，不要"尽力而为"——否则整张表会错位到用户看不出来；
- 字段内可能有 `\r\n`、`""`、逗号、前导空格，状态机里一律原样保留，**不做 trim**；
- `string.split("")` 返回 **0** 项（不是 `{""}`），所以空行判断要用 `#trim(acc)` 而不是 `acc == ""`。

---

## 10. 编码与 BOM：Excel 只认 BOM

导出 CSV 给 Excel/WPS 打开，**必须写 UTF-8 BOM**，否则中文全是乱码（用户第一句就是"乱码"）：

```aardio
var BOMUTF8 = ..string.char(0xEF,0xBB,0xBF);
saveText = function(file,text){ return ..string.save(file,BOMUTF8 ++ text); }
```

读回来时三种情况都要吃下（用户可能用记事本/Excel 另存成 GBK，也可能从别的系统拿到 UTF-16）：

```aardio
toUtf8 = function(s){
	var t = ..string.removeBom(s);           //有 BOM 就去掉（UTF-8/UTF-16 都认）
	if(t == null) t = s;
	if(!#t) return "";
	var u = ..string.getUtf(t);              //★ 位标志：&8=UTF-8  &16=UTF-16  &1=本机 ANSI
	if(u & 8) return t;                      //纯 ASCII 也走这里（实测 getUtf=8，不是 0）
	if(u & 16) return ..string.fromUtf16(t,65001);
	if(u & 1) return ..string.fromUtf16(..string.toUtf16(t,936),65001);
	return t;
}
```

**别用 `string.isUtf8` 的三态来判编码**——这是本项目踩过的真 bug（`test/probe_enc.aardio` 实测）：

| 内容 | `string.getUtf` | `string.isUtf8` |
| --- | --- | --- |
| 纯 ASCII `abc123.txt` | **8** | `true` |
| UTF-8 中文 | **8** | `true` |
| GBK 中文 | **1** | **`null`** |
| UTF-16LE 中文 | **16** | **`null`** |

`isUtf8` 返回 `null` 的真实含义只是"**不是** UTF-8"（源码 `builtin/string.aardio:139-151`：
`u&1` 和 `u&16` 都直接 `return`），里面混着 ANSI 与 UTF-16 两种完全不同的东西；
把它当成"纯 ASCII 直接返回"，结果就是 **Excel 另存的 ANSI CSV 读进来全是乱码**，
而且不报错、只在数据里烂掉。`getUtf` 的位标志才是可靠依据。

其它注意：

- 别用 `io.file(path,"rt")` + `io.lines` 逐行读：它按 `\n` 切，字段内换行会被切断（这正是
  `string.csv().each` 的坑），且编码要自己转；整读 + 自己解析更可控；
- 导出前先问一句"要不要给 Excel"，给就加 BOM；只是给自家程序回读，加不加都行（但加了更稳）；
- 写完 BOM 记得**字节级断言**一次（`string.left(raw,3) == string.char(0xEF,0xBB,0xBF)`），
  别靠"Excel 打开了看着正常"。

---

## 11. 表头契约 + 错误分层

"导入一张表"失败的原因分两类，处理方式必须不同：

| 层级 | 例子 | 处理 |
| --- | --- | --- |
| 文件级 | 列数不对、表头文案不对、引号未闭合、编码无法识别 | **整包拒绝**，列表保持原样，一条都不追加，日志说清哪一列不对 |
| 记录级 | 路径为空、文件不存在、时间格式非法 | **只跳过这一条**，继续处理后面的，最后汇总"跳过 N 条"并逐条给原因 |

```aardio
//文件级：先校验表头，不过就 return null
checkHeader = function(header){
	if(!header) return false, "缺少表头";
	if(#header != #COLUMNS){
		return false,..string.format("表头列数不对：应为 %d 列，实际 %d 列",#COLUMNS,#header);
	}
	for(i=1;#COLUMNS;1){
		var got = ..string.trim(tostring(header[i]));
		if(got != COLUMNS[i]){
			return false,..string.format("第 %d 列表头应为「%s」，实际是「%s」",i,COLUMNS[i],got);
		}
	}
	return true, "";
}

//记录级：单条有问题只记账，不 return
var res = {added=0;updated=0;skipped=0;warns={}};
if(#r != 8){ res.skipped = res.skipped + 1; ..table.push(res.warns,"第 "++i++" 行：列数不是 8 列，已跳过"); continue; }
```

- 表头文案当作**契约**写进常量（`COLUMNS`），界面列、CSV 列、自检、README 全引用同一份；
- 校验时 `trim` 表头（用户可能被 Excel 加了空格），但**数据字段不要 trim**（路径前后空格可能是真的）；
- 拒绝导入时把"应该长什么样"一起打出来，否则用户只会反复试。

---

## 12. 导入语义：唯一键 + 现值容差

导入不是"往列表尾部追加"，而是"**按唯一键合并**"（键通常是完整路径）：

- 已存在 → **覆盖**（更新大小/时间/新名字），并计入 `updated`；
- 不存在 → 追加，计入 `added`；
- 大小/类型/修改时间**一律重新 stat**，不要相信 CSV 里的值——CSV 可能是三天前导出的；
- 「新文件名」列空 = 交给规则算（`manual=false`），非空 = 手动指定（`manual=true`）。

**最容易翻车的一条：带"现值"的列会被当成"要改的值"。**
本项目「修改日期」列导出时写的是当前时间，用户原样导回来，统计立刻显示「将改时间 3 项」，
但执行时一项都不会动（执行侧有 2 秒容差）。修法是在导入侧也做同样的容差：

```aardio
var curFt = ..timeop.writeFtOf(p);
//和现值差不到 2 秒就当"没要求改时间"，否则导出→导入一圈会虚报
if(curFt && ..timeop.sameWithin(curFt,ft,2)){ targetTime = ""; }
else{ targetTime = canon; }
```

**通用教训**：导出文件里只要有"当前值"列，导入侧就必须定义「多接近算没变」的容差
（时间 2 秒、浮点 0.01、字符串 trim+大小写），否则"往返一圈"永远会虚报变更。

---

## 13. 导出：默认名、失败要说出来

```aardio
var def = "重命名列表_" ++ ..time().format("%Y%m%d_%H%M%S") ++ ".csv";
var f = ..sysdlg.save("CSV 文件|*.csv|所有文件|*.*","导出 CSV",null,winform.hwnd,def,"csv");
if(!f) return;                                   //用户取消，静默返回
if(..csvkit.txtio.saveText(f,text)){
	logAdd(..string.format("已导出 %d 行到 %s",model.count(),f),"ok");
}
else{ logAdd("CSV 导出失败（目标文件可能被占用或没有写入权限）","err"); }
```

- 默认文件名带时间戳，用户连点两次不会互相覆盖；
- **写失败必须报错**（文件被 Excel 占着是常态），不要"看起来成功了"；
- 保存对话框的 `flag` 参数位有坑（第 5 位是数字），用 `fsys.dlg.saveOp` 或自己封的
  `dlg.save`，见 `language-pitfalls.md` §33 / `assets/sysdlg/`。

---

## 14. 自检清单（这层几乎全是纯函数，好测）

CSV 侧（不需要界面，`test/selftest_*.aardio` 直接断言）：

- [ ] `encode` → `parse` 往返：普通字段、含逗号、含引号、含换行、空字段、中文、超长字段；
- [ ] `a,,b,,` → 5 个字段（空字段不丢）；
- [ ] `a,"x""y",c` → `x"y`（引号转义）；
- [ ] 跨行字段：`parse` 得 1 条记录、字段内含换行；
- [ ] 末尾引号未闭合 → 返回 `null` + 明确文案；
- [ ] 空文件 / 只有表头 → 明确报错（不是"0 行"）；
- [ ] BOM：带 BOM 的 UTF-8、GBK、UTF-16 都能读成正确中文；
- [ ] 表头 8 列但第 6 列文案不对 → 拒绝，并指出第几列。

列表侧（要界面，用状态导出通道核对）：

- [ ] `syncList()` 后 `#rows` == `model.count()`，且每行文本与 `model.rows(i)` 一致；
- [ ] 全选/反选后 `model` 的 `checked` 与 `lv.getChecked(i)` 逐行一致；
- [ ] 排序后第一行/最后一行的键符合预期（数值列按数值、时间列按时间）；
- [ ] `preadjust` 改宽后最后一列宽度跟着变（不是停在旧值）。

> 判"列表和模型是否一致"不要靠截图：加一个 `WM_APP+1` 的 `dumpState`，自动化读文本比对，
> 稳且能断言到每一行（见 §6）。
