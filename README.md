# BioRadar 药研雷达 Android

1.2.0 适配最新 v1.1(1) 包中的 v1.2 增补：对象标签与同类流、栏目/药学标签筛选、专家评议、线索提示和本地标签概况。支持 11 类正文块，保留专题目录、来源、更正撤回、通知、关注、反馈和 Markdown/DOCX 导出。启动说明见 [backend/README.md](backend/README.md)，更新与验证见 [v1.2 适配记录](backend/V1_2_ADAPTATION.md)。后端一期覆盖快讯和专题，其他板块保留离线演示。

安卓客户端遵循 v2.0 移动原型。打开应用即可用内置演示数据操作快讯、专题、问雷达、态势和日历。演示模式也支持搜索、三层对象档案、证据抽屉、原图样例、专题保存与置顶，以及本机关注日历节点。

## 安装与构建

内测 APK 适用于 Android 11（API 30）及以上。使用 Android Studio 打开本目录，选择 JDK 17，安装 SDK 35 后运行 `app`。

也可在 Windows 命令行构建。

```powershell
$env:ANDROID_HOME = 'E:\SDKs'
.\gradlew.bat :app:assembleDebug
```

界面 assets 随 APK 打包，通过安卓 WebView 本地加载。Java 宿主管理网络连接、系统返回和来源外链。正式网关使用 HTTPS，明文开发联调仅开放本机和模拟器回环地址。
