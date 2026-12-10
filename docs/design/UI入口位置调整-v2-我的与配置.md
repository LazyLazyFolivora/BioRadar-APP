# UI 入口位置调整 v2：我的与配置

本版替代前一版设计。入口调整已在 Android 1.3.1 实现；图为设计参考，实际界面继续复用原有组件。

## 本次确认的方向

- 沿用现有配色、字体、卡片、按钮和图标风格。
- 首页移除网关连接状态条，不再直接显示账号、服务器连接状态或连接设置。
- 任务记录和通知铃铛放在主页面右上角，通知铃铛只进入通知列表，未读时显示红点。
- 保留现有快讯、专题、问雷达、态势、日历，底部新增“我的”。六项入口等宽，保持足够触控面积。
- “我的”包含账号信息、配置、使用说明、数据说明。
- “我的 → 配置”承接服务器地址、账号、密码、登录并连接、内置演示切换。密码始终遮蔽，连接状态仅在配置内展示。
- 登录失效或连接异常时，在当前操作处提供明确提示和前往配置的入口，不恢复常驻的网关连接条。
- 快讯列表操作区仅保留生成快讯与我的快讯；通知、任务、辅助说明从此处移走。
- 专题详情、定时设置、正文阅读继续使用现有组件样式；通知页面继续采用上一版的入口调整。

![我的与配置位置调整](UI入口位置调整-v2-我的与配置.png)

图中账号、地址与连接状态为界面示意，不能作为实际连接状态或凭据。实现时继续复用现有组件和真实状态。

本图使用内置 image_gen 工具，以实际首页截图和上一版位置调整图为参考生成。

<details><summary>完整出图提示词</summary>

```text
Use case: precise-object-edit / mobile UI layout adjustment.
Create an updated design proposal for the SAME BioRadar Android app as the supplied references. Image 1 is the ACTUAL EXISTING home screen and is the authoritative visual style. Image 2 is the preceding position-only proposal; reuse its style fidelity and tiny task/notification icon treatment, NOT its visible gateway strip. The user explicitly wants the existing fonts, colors, cards, buttons, rounded corners and icons preserved, not a new look.
NEW USER REQUIREMENT: hide the "网关连接 · tester" banner and "连接设置" entry from the home screen by default. Add a bottom navigation destination "我的". Put server address / login connection configuration under "我的 → 配置". Keep dedicated task and notification icons at upper right.
Make a high-resolution board with exactly THREE complete portrait Android screens side by side, enough width for legible Chinese text, matching existing screenshot proportions, no perspective and no decorative device hardware. Neutral pale gray board background, header outside screens "保留原样式 · 入口调整". Footer outside screens "设计预览 · 配置集中到 我的 → 配置". Use the real original deep blue native status bar, original navy #0F3D6E and teal colors, Chinese typography, large rounded white cards with subtle gray border. Do not introduce new brand typography, editorial design, illustrations, metric dashboards, gradients beyond the existing blue band, or a new visual theme.
FIRST screen external label "首页".
Use original screenshot as base. Remove the entire pale blue gateway banner between status bar and the blue content header, and shift the underlying content up to occupy the freed space. Native blue status bar remains. In existing blue header keep the "全部内容" pill at LEFT in its existing style. At RIGHT of this SAME blue header place two small existing-style icons: a task-list clipboard, then a bell with a tiny red unread dot. These are the only new global icons, well separated, white/light enough for contrast on blue. No account name, no server name, no connection status or connection setting text anywhere on the home screen. Retain the shortcut grid with "临床进展专题" and "定制专题", existing category row "重要事件 / 产业动态 / 监管审评 / 前沿科研 / 临床进展", and existing outer white "生成快讯" content card with small "平台快讯" and green "引用可查". Inside it retain ONLY original navy filled button "生成快讯" and original navy text action "我的快讯"; no tasks or notification text buttons here.
Preserve original article cards, their shapes, typography, spacing, content style and tag pills; image is a UI layout reference, do not alter the biomedical claims or add new factual claims. Fit one whole article and a partial next article like the reference.
BOTTOM NAV: preserve ALL five existing destinations and icon treatments, and ADD a SIXTH "我的" using a simple person-outline icon. Order exactly "快讯", "专题", "问雷达", "态势", "日历", "我的". Keep the existing raised teal circular 问雷达 icon as the third item. Six evenly spaced touch targets with compact two/three-character labels, within screen width. 快讯 selected, the others inactive. Do not replace/remove any original destination.

SECOND screen external label "我的".
Same existing app style. Native blue Android status bar. Below a white title bar with bold navy "我的" left, task-list icon and bell with red unread dot at upper right, same functional positions as home. Background original pale gray. A modest white rounded account card in existing card style showing a small gray/navy circular user icon, bold "tester", and small secondary text "个人账号". No stats, paid plans or new features.
Below, an existing-style white rounded list card with comfortable row heights and dividers, left navy icons and right chevrons, labels exactly:
"配置" with smaller secondary line "服务器地址与登录连接"
"使用说明" with smaller secondary line "快讯、专题与定时生成"
"数据说明" with smaller secondary line "资料来源与覆盖范围"
These are navigation entries not toggles. The 配置 row is the clear location to enter connection settings. Keep generous blank space below.
Same six-item bottom navigation as screen 1, 我的 selected. No gateway/connection banner.

THIRD screen external label "我的 → 配置".
Secondary pushed page using original app overlay style: native dark blue status bar, white header with "← 返回" at left and centered "配置". No primary bottom nav. Pale gray background. One large existing-style rounded white form card:
small section title "连接设置"
label "服务器地址"
rounded light gray input containing "https://你的服务地址" as EXAMPLE placeholder (do NOT use a real credential, personal IP or imply valid live URL).
label "账号"
input "tester"
label "密码"
password input showing bullet dots only, never an actual secret.
original navy filled rounded button "登录并连接".
Below button subtle text "当前连接正常" in teal, only shown on this configuration page.
Below the card original-style navy text link "切换到内置演示", and one small muted explanation "连接信息仅在配置中查看，首页专注内容。"
No new switches or advanced server/model controls. Do not put network or account configuration back into the other screens.
Critical constraints: Chinese words legible; original visual style preserved, only relocation/removal of gateway row and addition of 我的 destination. No three-tab redesign. No white status bar. No massive typography redesign. No floating generation FAB.
```

</details>
