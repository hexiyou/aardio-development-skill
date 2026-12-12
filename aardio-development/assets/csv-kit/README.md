# csv-kit —— CSV 编解码 + 文本编码归一（可直接拷进任意 aardio 工程）

从实测项目 `aardio-MultiRename`（8 列 × CSV 全链路 E2E）抽出来的独立小库，
**不依赖界面、不依赖任何业务代码**，拷 `lib/csvkit/` 整个目录到目标工程即可用。

## 文件

```
lib/csvkit/_.aardio      库索引（import csvkit; 一次拿到整包）
lib/csvkit/text.aardio   字面量替换 / 行尾归一 / 补零
lib/csvkit/txtio.aardio  文本读写：BOM 剥离 + UTF-8/UTF-16/GBK 归一
lib/csvkit/csvio.aardio  RFC4180 编解码 + 表头契约校验
test/selftest.aardio     29 条无界面自检（纯函数 + 真文件）
```

## 装进工程

```sh
cp -r assets/csv-kit/lib/csvkit  <你的工程>/lib/
cp    assets/csv-kit/test/selftest.aardio <你的工程>/test/
```

工程里 `import csvkit;` 就能用（aardio 的库搜索根包含工程的 `lib/`）。

## 用法

```aardio
import csvkit;

//① 写：二维数组 → CSV 文本（行尾 CRLF）→ 带 UTF-8 BOM 存盘（Excel 打开不乱码）
var COLUMNS = {"名称";"大小";"修改日期";"路径"};
var rows = {COLUMNS};
for(i=1;#items;1){ ..table.push(rows,{items[i].name;items[i].size;items[i].mtime;items[i].path}); }
..csvkit.txtio.saveText("D:/导出.csv", ..csvkit.csvio.encode(rows));

//② 读：自动识别 BOM/UTF-8/UTF-16/GBK，再按表头契约校验；失败返回 null + 原因
var rows, why = ..csvkit.csvio.load("D:/导出.csv", COLUMNS);
if(!rows){
	logAdd("已拒绝导入：" ++ why, "err");     //文件级问题：整包拒绝，列表一条都不动
	return;
}
for(i=2;#rows;1){                          //rows[1] 是表头
	var r = rows[i];
	if(!#..string.trim(r[4])){ /* 记录级问题：只跳过这一行 */ continue; }
	//……
}
```

## 三条设计取舍（照用即可，别改回去）

1. **表头是契约**：`load(file, expect)` 会把表头逐列比对，差一个字都拒绝整包 ——
   比"导入完发现列错位"容易排查一百倍。不传 `expect` 就跳过校验。
2. **错误分层**：文件级（列数/表头/引号未闭合/编码）整包拒绝；
   记录级（路径空、文件不在、时间格式错）只跳过该行并汇总成 `warns`。
3. **字段零加工**：不 trim 数据字段、不解 HTML 实体、不识别 Markdown 表格 ——
   文本进来什么样就什么样（表头是唯一会 trim 的地方）。

## 已知边界

- 字段内换行解析后是 **LF**（原 CRLF 在逐行阶段被剥掉）；要字节级往返一致就别剥 `\r`。
- `encode` 只加引号不排序、不校验列数一致性，列数不一致由调用方保证。
- 编码判定依赖 `string.getUtf` 的位标志（`&8`/`&16`/`&1`），**不要**换回
  `string.isUtf8` 的三态判断：它的 `null` 只是"不是 UTF-8"，会把 GBK/UTF-16 当 ASCII 放过去
  （实测对照见技能包 `references/list-csv.md` §10）。

## 自检

```sh
python <skill>/scripts/aardio_ide.py run default.aproj test/selftest.aardio
```

判据：`test/_out/selftest.log` 末两行是 `[SUMMARY] pass=29 fail=0` 和 `RESULT  ALL_OK`。
**只看"没有 FAIL 字样"不够** —— 脚本中途抛异常时文件是半截的，必须确认汇总行存在。
