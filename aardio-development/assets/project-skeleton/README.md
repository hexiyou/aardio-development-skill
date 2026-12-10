# 工程骨架

复制整个目录，改三处即可开工：

1. `default.aproj` 里的 `name` / `output` / `FileDescription`；
2. `lib/demo/` 改名，并同步 `lib/<name>/_.aardio` 里的 import 与 namespace；
3. `main.aardio` 里 `import demo;` 与 `demo.core(...)`。

约定（不要破坏）：

- `main.aardio` 只做界面 + 事件转发 + 日志，不写业务实现；
- 每项能力一个文件，`lib/<name>/<module>.aardio` 里必须有 `class <module>{}`；
- 业务模块不 `import win.ui`，不引用 `winform`，这样能整目录拷到别的工程；
- 需要嵌入 exe 的资源目录（网页、图标）在 `.aproj` 里写 `embed="true"`，
  读取时同时对「嵌入路径 `/web/x.html`」和「`io.fullpath` 绝对路径」做兜底。

验证顺序：先跑 `test/check_syntax.aardio`（全工程语法体检，`loadcode` 只编译不执行）→
IDE 里 F5 看到日志出现「就绪」→ 点按钮有输出 →
再写 `test/selftest_xxx.aardio` 做无界面自检（结果写日志文件，不依赖界面）。

## test/check_syntax.aardio

aardio 的**语法错误不弹框、不写日志**，脚本一行都不会执行（日志文件根本不存在），
只在 IDE 状态栏闪一下「脚本错误 行号」。所以写完代码先跑这个体检，比肉眼找快得多：

```sh
python <技能目录>/scripts/aardio_ide.py run default.aproj test/check_syntax.aardio
cat test/check_syntax.log      # 末行必须是 [SUMMARY] files=N err=0
```

失败时每个文件打印一段，行号精确：

```
ERR C:\...\test\zz_bad.aardio
{Error}:
{Line}:#3
{Error}:The first letter of the reserved constant name must be capitalized!
{Near}:'<constant>'
```

要检查的目录改脚本里的 `targets`（默认 `/main.aardio`、`/lib`、`/test`）。
