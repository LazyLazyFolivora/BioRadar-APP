# BioRadar 网页端启动与域名接入

生产地址为 **https://radar.jsbpia-ss.com/**。网页端是静态站点，入口为 `frontend/web/index.html`，可直接由 Nginx 或现有静态站点服务托管。浏览器从同一域名的 `/api/v1/mobile/` 请求现有 App 网关。前端部署无需启动 Node、Python 或独立数据库服务。

## 1. 本地启动

在 BioRadar-APP 仓库根目录执行。下列端口值为示例，使用已有网关实际监听的地址。

```bash
python3 frontend/web/serve.py --gateway http://127.0.0.1:18765 --port 8081
```

Windows 可使用 `python` 替换 `python3`。真实联调打开 `http://127.0.0.1:8081/#/login`，使用已有网关账号。仅预览界面可打开 `http://127.0.0.1:8081/?demo=1#/app/pulse`。若网关位于另一台服务器，本地启动参数使用该网关的 HTTPS 源地址，例如 `https://gateway.example.com`。

## 2. 发布同仓静态文件

网页端与后端一起从 BioRadar-APP 的 `dev` 发布。开发机在 `frontend/` 下使用 Node.js 22.12+ 执行 `npm ci` 和 `npm run build`。将 `src/`、依赖锁文件、构建脚本和 `web/` 变更一并提交。生产服务器只发布已提交的静态文件，不需要安装 Node.js。

必须包含 `frontend/web/framework.mjs` 和 `frontend/web/vue-shell.mjs`。运行包放在根目录以适配现有 Nginx 的模块规则，包含 Vue、Vue Router 和 Pinia 的许可声明。`dist/` 是本地预览副本，包含演示数据，不用于生产发布。

单仓发布和 Nginx 接入见[服务器部署说明](../../backend/deploy/native/README.md#发布同仓网页端)。发布脚本会保留 `situation/` 的目录层级。验收样例 `mobile-fixtures.json` 可用于本地演示，正式发布不包含此文件。

## 3. 域名、HTTPS 和同源转发

1. 在 DNS 中将 `radar.jsbpia-ss.com` 指向负责 HTTPS 的入口，并确认该入口能访问现有 App 网关。
2. 为域名签发证书并配置续期。HTTPS 入口可使用现有 Nginx、负载均衡或 CDN，HTTP 访问应跳转到 HTTPS。若域名已有虚拟主机，在现有配置内合并规则，并保留已对外提供的 App 和管理后台路径。
3. 保留源码中的 `<meta name="bioradar-mobile-api" content="/api/v1/mobile/">`。先在代理服务器上核对网关的实际监听地址。网关与代理同机时可以走回环地址；跨机时使用已配置的安全内网入口或 HTTPS 上游。

使用[仓库中的 Nginx 接入片段](../../backend/deploy/native/bioradar-web.locations.conf)。片段加入现有 HTTPS 虚拟主机，保留现有反向代理。静态页使用 `#/login` 和 `#/app/pulse` 等前端路由，片段在浏览器处理。缺失的 JS、CSS 和 API 请求应返回各自的错误响应。

如有 CDN，仅缓存静态文件，并确保 `/api/v1/mobile/` 直接回源。保留 API 的 Authorization、查询字符串、Range 及上游状态码，以便登录、分页和读取 PDF。

```bash
sudo nginx -t
sudo systemctl reload nginx
```

## 4. 上线验收

当前前端完成了官网、登录和工作台的交互。关键日历在正式模式下读取网关的月度快照，并显示最近同步时间。后台每 2 小时同步上月、本月和下月，Redis 快照有效期为 4 小时。历史月份从近往远逐月回填，起始月由网关的 `RADAR_CALENDAR_EARLIEST_MONTH` 配置，默认 `2026-01`。已取得的历史快照保存在 PostgreSQL，不参与每两小时的例行刷新。首次同步尚未完成或所选月份未同步时，页面会提示覆盖范围。问雷达和全局对象搜索仍可在本地演示模式验证。洞察报告的周报和月报汇集已发布日报数据，智库月报读取后台发布的 PDF。

```bash
# 网关同机时先单独确认后端就绪
curl -fsS http://127.0.0.1:18765/health/ready

curl -fsSI https://radar.jsbpia-ss.com/
curl -fsSI https://radar.jsbpia-ss.com/app.mjs
curl -fsS https://radar.jsbpia-ss.com/api/v1/mobile/radar/dashboard
```

- 首页与 JS 均应返回 200，JS 的 Content-Type 应为 JavaScript。态势请求应返回 JSON；已发布的看板数据应含 `data.snapshot_date` 和 `data.schema_version`。若 API 返回 HTML，先检查同源转发是否命中；网关 404 则检查接口版本及发布状态。
- 浏览器访问正式域名，不加 `?demo=1`。验证官网动画、登录、刷新保持登录、资讯列表、正文及证据卷宗、态势总览。洞察报告和智库月报在后端有已发布内容时，检查报告原件链接及 PDF。
- 若静态访问正常但登录失败，先看浏览器 Network 里的 API 状态码。401 检查会话或账号，404 检查代理路径和后端版本，502 检查代理到网关的地址与连通性。
- 发版时记录当前与上一版 SHA。需要回滚时，将 `current` 链接指回上一版发布目录，再重新验证首页、JS 和登录。


### 官网数据底座

在 API 服务环境设置 `RADAR_FABRIC_LEDGER_PATH` 为 Fabric 的 `ledger-latest.json` 绝对路径，确保服务账号可读。若 Fabric 与 API 分开部署，将同一快照只读挂载或同步到 API 主机，更新时原子替换文件。配置后重启 API 服务并访问 `/api/v1/mobile/public/data-holdings` 检查。该接口只公开汇总指标和快照生成时间。官网打开时读取，停留在可见页面时每五分钟检查一次，服务不可用时显示最近可用快照。
