# native-theme-skin —— 原生控件自绘的蓝白主题（参考实现）

`theme.aardio` 是**把原生 `Button` / `Edit` 画成现代扁平样式**的完整实现：
窗口壳体不动（保留系统标题栏、系统边框），只给按钮/复选框加 `BS_OWNERDRAW` 自绘，
输入框用「`bkplus` 圆角外框 + 内缩的原生 `EDIT`」。

配套说明见 `references/gui-styling.md` **§11**，这里只讲怎么用。

## 验证状态（别当成"没测过的示例"）

- 来源：`aardio-AuthBrowser`（WebView2 浏览器壳，1072×752）实际交付代码，
  在该工程里通过 **40 条像素级断言** + **298 条无界面自检**（含 43 条控件行为回归）；
- 收进技能包时**只改了 `namespace browser.theme` → `native.theme`**（以及 intellisense 块里的
  名字），逻辑一字未动；
- 改名后已用 `loadcode` 重新做过编译校验（`COMPILE OK`）。

## 依赖

```aardio
import gdip; import gdip.graphics; import gdip.solidBrush; import gdip.pen; import gdip.path;
import win.ui.ctrl.edit;
import win.ui.ctrl.bkplus;
import native.theme;        //← 把这个文件放进工程的 lib/native/theme.aardio
```

## 用法

```aardio
//① 按钮：**创建时必须 ownerDraw=true**（决定 BS_OWNERDRAW 样式位，事后改不可靠）
var btn = winform.add({
	cls = "button"; text = "保存"; ownerDraw = true;
	font = native.theme.font(-13);
});
native.theme.button(btn, "primary");     // kind: "primary" / "ghost" / "danger"

//② 复选框：勾选态必须走 theme.check / isChecked（BS_OWNERDRAW 之后 ctrl.checked 恒 false）
var chk = winform.add({ cls="button"; text="显示浮动工具条"; ownerDraw=true;
	font = native.theme.font(-13); });
native.theme.checkbox(chk, cfg.showFloatbar);   // 第二参是初始勾选态
native.theme.check(chk, true);
var on = native.theme.isChecked(chk);

//③ 输入框：返回 {frame; edit; layout(x,y,w,h); setFocus(on); repaint()}
var fld = native.theme.field(winform, { text = ""; inset = 3; });
fld.layout(8, 6, 300, 28);
fld.edit.onKeyDown = function(...){ /* 业务事件都在 fld.edit 上 */ };

//④ 分隔线 / 状态栏底色（都是 static，比 bkplus 便宜）
var line = native.theme.hline(winform);
var bar  = native.theme.fill(winform, { color = native.theme.ARGB.subtle });
```

## 五条不能省的规则

1. **控件仍必须是 `cls="button"` / `cls="edit"`**，不要换成 `plus`：换掉就丢
   `BM_CLICK`、Tab 顺序、IME、`WS_DISABLED`，已有自动化脚本全部失效。
2. **`ownerDraw=true` 只在创建时给**；加了 0xB 却没挂 `onDrawItem` 会画成白块。
3. **复选框的 `BM_GETCHECK`/`BM_SETCHECK` 已由本模块接管**，所以外部脚本用 `BM_CLICK`
   读/写仍然正常；但你自己代码里请用 `theme.check/isChecked`（更直接）。
4. **自绘控件不要套 `win.ui.tracker`**（点一次执行两遍），本模块已自带
   `TrackMouseEvent` + `WM_MOUSELEAVE`。
5. **颜色只在 `ARGB` 表里改**；填到 `color` 属性或 `SetTextColor` 上必须过 `theme.bgr()`。

## 放到非白色容器上

圆角之外的四个角会被刷成 `parentBg`（默认白）。控件放在浅灰/浅蓝底上时：

```aardio
native.theme.setParentBg(btn, native.theme.ARGB.subtle);
```

## 字号与度量

- `theme.font(h, weight, name)` 默认 `h=-13 / weight=400 / Microsoft YaHei UI / quality=3`；
- 单行 `EDIT` 文字是**顶部对齐**的，所以外框 28px、内缩 3px（EDIT 22px）时，
  文字中线正好和同排按钮重合 —— 改高度时记得同步 `inset`。
