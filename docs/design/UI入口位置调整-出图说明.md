# UI 入口位置调整：设计预览

此版已被后续要求替代：隐藏首页连接条、新增“我的 → 配置”。请以 [v2 设计说明](UI入口位置调整-v2-我的与配置.md) 为准。

用户约束：保留已有配色、字体、卡片、按钮和五个底部导航，仅调整功能入口的位置。本文件为设计提案，不表示应用代码已修改。

- 顶部全局栏依次放任务记录图标、通知铃铛、原有连接设置。铃铛专用于通知，红点代表有未读通知；任务记录用于查看进行中的任务和失败原因。
- 快讯卡片原有操作区保留“生成快讯”“我的快讯”，移走任务记录、通知、数据说明。
- 数据说明移到连接设置内，与使用说明同属辅助信息；不在阅读列表里堆放。
- 通知页面继续沿用原有卡片、返回按钮和正文样式，仅将“全部标为已读”移到标题栏右侧。
- 专题、定时生成继续沿用现有页面；本轮不增加“我的”底部导航，也不替换现有五项导航。
- 通知和任务入口在主页面保持一致；二级页面保留返回关系，返回时恢复原页面和阅读位置。

![位置调整样式图](UI入口位置调整-保留原样式.png)

本图使用内置 image_gen 工具，以上两张实际 App 截图为编辑参考生成。图中长正文仅用于保留布局，实际实现应使用现有页面原文、组件和尺寸，不从图片重新抄写。

<details><summary>完整出图提示词</summary>

```text
Use case: precise-object-edit / UI layout adjustment.
The two provided images are REAL CURRENT ANDROID APP SCREENSHOTS. Image 1 is the homepage; Image 2 is the existing notifications page.
USER'S STRICT CORRECTION: keep the existing visual style completely unchanged. ONLY relocate existing function entries. Do NOT use a redesigned 3-tab app, new branding, modernized typography, new cards, new colors, new navigation, new shadows or a new design system. Ignore any previous concept image.
Create one high resolution review board on a plain light gray background containing exactly TWO full-height portrait screens side by side, matching the proportions of the supplied screenshots, with modest space between them. Tiny external board heading "保留原样式 · 仅调整入口位置". Left external label "首页：入口调整", right external label "通知：保留现有页面". Preserve native deep blue Android status bar, original Chinese typography, font weights, sizes relative to screen, all original screen content and existing colors, original card corner radii and borders. Preserve the supplied screenshots faithfully as the underlying screens.

LEFT SCREEN: use Image 1 as an edit target and change ONLY these two regions:
1) The pale blue global strip directly BELOW the Android status bar currently has "网关连接 · tester" left and "连接设置" right. KEEP BOTH texts and positions as much as possible, add TWO small navy icon-only tap targets in the existing empty area between them: a task-list/clipboard icon, followed by a bell icon with one tiny red unread dot, then the unchanged "连接设置" text at the far right. They must fit without clipping or overlap. These are global task-history and notification entry points. They must look like the app's existing small icon buttons, not colored tiles, no fancy backgrounds. Do not add them to the dark blue region below. Outside the phone, a concise annotation below it: "顶部：任务记录 · 通知 · 连接设置".
2) The button row INSIDE the white "生成快讯" card currently contains FIVE actions: navy filled "生成快讯", text "我的快讯", text "任务记录", text "通知", text "数据说明". REMOVE ONLY the last THREE actions. KEEP "生成快讯" and "我的快讯" exactly in their original navy styles, original left-aligned positions, and original button shapes. Keep the row, do not replace it with tabs, floating buttons or other layouts. The content card title "生成快讯", small "平台快讯" and green pill "引用可查" must remain unchanged. All article content, line wrapping and pill tags must remain visually faithful. Slightly trim long article content only if essential to fit original screenshot composition.
CRITICAL: preserve the original bottom FIVE navigation items, icons and exact labels "快讯", "专题", "问雷达", "态势", "日历", INCLUDING the large teal circular middle 问雷达 button. Do NOT introduce 我的 or remove any tab.
Preserve the blue "全部内容" band, the "临床进展专题" and "定制专题" quick entry grid, and the category tabs, unmodified.

RIGHT SCREEN: Image 2 as an edit target. KEEP original notification page layout, same pale gray background and white large rounded card, same back button "← 返回", same centered title "通知", same notification content "你提交的内容已生成", "你的专题研报已生成，点击查看内容。", timestamp and "查看内容" in their original styles.
ONLY MOVE existing text action "全部标为已读" from the content area to the white title bar's right-hand side, using the exact same navy text style at a suitable small size so the centered title and back button have room. The first notification card shifts upward to use the space freed by moving that action. Do not replace the big existing card with a list, don't add tab filters, don't add new notice types, do not add a bottom navigation bar on this pushed detail screen.
Outside the two screens, add short footnote "数据说明移入连接设置；专题与定时生成沿用原有页面样式。"
This is a POSITION-ONLY proposal. Fidelity to the current screenshot style is far more important than polishing or redesign. No new illustrations, no new medical content.
```

</details>
