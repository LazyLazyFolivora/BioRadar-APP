# BioRadar 药研雷达 Android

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
