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

验证顺序：IDE 里 F5 看到日志出现「就绪」→ 点按钮有输出 →
再写 `test/selftest_xxx.aardio` 做无界面自检（结果写日志文件，不依赖界面）。
