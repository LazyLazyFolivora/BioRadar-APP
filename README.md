# BioRadar 药研雷达 Android

1.2.4 在快讯和专题任务提交后提示可以先浏览其他内容；生成完成后保存站内通知。App 在前台每 15 秒检查未读通知，回到前台时也会检查，点击提醒即可进入通知列表查看结果。关闭 App 后不会发送手机系统通知，重新登录仍可查看未读通知。服务端需同步更新此版本，历史完成任务不补发通知。

1.2.3 修复手机端标签越界、弹层返回顺序、标题居中和空白表单提示；日期统一按北京时间展示，任务记录将日期范围显示为用户选择的首尾日期。“我的快讯”隐藏暂不适用的栏目筛选。

1.2.0 适配最新 v1.1(1) 包中的 v1.2 增补：对象标签与同类流、栏目/药学标签筛选、专家评议、线索提示和本地标签概况。支持 11 类正文块，保留专题目录、来源、更正撤回、通知、关注、反馈和 Markdown/DOCX 导出。启动说明见 [backend/README.md](backend/README.md)，更新与验证见 [v1.2 适配记录](backend/V1_2_ADAPTATION.md)。后端一期覆盖快讯和专题，其他板块保留离线演示。

安卓客户端遵循 v2.0 移动原型。启动时进入服务器登录，使用移动端账号连接。连接设置也可以切换到离线演示，体验快讯、专题、问雷达、态势、日历、对象档案和证据抽屉。

## 安装与构建

内测 APK 适用于 Android 11（API 30）及以上。使用 Android Studio 打开本目录，选择 JDK 17，安装 SDK 35 后运行 `app`。

也可在 Windows 命令行构建。

```powershell
$env:ANDROID_HOME = 'E:\SDKs'
.\gradlew.bat :app:assembleDebug
```

界面 assets 随 APK 打包，通过安卓 WebView 本地加载。Java 宿主管理网络连接、系统返回和来源外链。发布 APK 默认连接 `http://124.222.208.39:18765`。连接设置支持 HTTPS 网关。HTTP 仅对当前服务器和本地联调地址开放。

页面回归检查：安装 Python Playwright 后运行 `python scripts/check-mobile-ui.py --browser chrome`。检查使用隔离的合成数据，不调用真实接口；覆盖 320/360/412 宽度、标签边界、返回顺序、时间范围和表单提示，截图保存在 `backend/artifacts/mobile-layout/`。安卓打包与静态检查使用 `gradlew.bat :app:assembleDebug :app:lintDebug`。
