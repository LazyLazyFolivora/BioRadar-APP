# BioRadar 网页前端

工作台使用 Vue 3、Vue Router 4、Pinia 和 Vite。在 frontend 目录使用 Node.js 22.12+ 执行 npm ci 安装依赖，npm run dev 启动开发站，npm run build 生成 dist 静态站点。

开发预览 http://127.0.0.1:5173/?demo=1#/app/calendar 。开发代理默认指向本机 18765 端口，可通过 BIORADAR_GATEWAY 配置。生产站仍需配置同源 /api/v1/mobile/ 反向代理。

## Vue 迁移交接

- `frontend/src/` 包含官网、登录、导航、资讯、问雷达、专题、收藏、报告、态势、关于及日历筛选组件。日历主体在 `web/calendar-view.mjs` 中用 Vue 渲染函数实现。
- `src/framework.js` 导出组件并定义 Hash 路由和 Pinia 实例。`web/vue-shell.mjs` 挂载工作台，`web/public-pages.mjs` 协调登录与页面切换。`web/mobile-api.mjs` 继续负责会话、令牌更新和请求。
- 目前采用渐进迁移。`web/workbench.mjs` 仍负责部分业务流程、研究任务、流式回答、弹窗和原件详情。通过 `asNodes` 保留旧 DOM 的事件处理。图表、Canvas 动效和报告滚动向导保留各自的原生实现。新增页面优先写 Vue 组件，卸载时释放观察器、请求和动画。
- `npm run build` 先在 `.vite/framework/` 构建，再把许可声明和运行包写入 `web/framework.mjs`，同时复制静态预览到 `dist/`。不要手改运行包。组件或依赖变化后，提交源码、锁文件和更新的运行包。线上发布只读取提交中的 `frontend/web/`，不会运行 npm。

### 回归验证

在 `frontend/` 下执行。浏览器测试需要 Python Playwright 和 Chrome，使用本地数据或模拟网关，不访问生产库。

```powershell
npm run build
python -B -m unittest discover -s tests -v
```

测试覆盖跨账号收藏隔离、报告跨日刷新与重试、月刊入口、权限、资讯筛选、搜索、跨页导航、图表切换和发布清单。真实校园认证、正式 PDF 和生产网关仍需在集成环境验收。

## 本地预览

根路径显示官网。本机回环地址支持 `?demo=1#/login` 和 `?demo=1#/app/daily` 离线预览。正式站始终使用网关登录，发布时排除离线数据与「关于」案例模块。视域筛选和问答里的深度研判切换仅用于本地预览。

工作台按登录接口返回的能力显示问雷达、研究任务和定制入口。定制资讯与定制专题需要同时支持内容生成和异步任务，且生成服务未标记为演示模式。智库月报仅在 PDF 目录有已发布期刊时显示，目录为空时旧链接会打开周报。

在项目根目录运行：

```powershell
python -m http.server 8080 --bind 127.0.0.1 --directory frontend/web
```

访问 `http://127.0.0.1:8080/?demo=1`。样例取自业务截图中的两条试验案例。样例证据页显示截图摘要、采集时间和官方来源链接。独立存证链接只在服务实际提供时显示。

## 联调入口

### 移动网关

网页端与 `backend/` 下的移动网关在同一个仓库开发和发版。网页工作台沿用交互图纸 S 的配色、侧栏、卡片和证据抽屉，从「连接移动网关」使用已有账号登录。

默认从网页同源的 `/api/v1/mobile/` 访问移动后端。部署时可通过反向代理保留该路径，或在 `index.html` 的 `bioradar-mobile-api` 中设置 HTTPS 网关根地址并配置允许网页源的 CORS。正式登录的 Bearer 会话保存在当前标签页，刷新后可继续使用，断开连接或令牌到期后需要重新登录。应用的资讯和专题卡片可在当前浏览器收藏，收藏暂未跨端同步。

本地联调从仓库根目录运行 `python frontend/web/serve.py --gateway http://127.0.0.1:18765`，然后打开 `http://127.0.0.1:8081/#/login`。本地服务转发同源移动 API 请求。对接远程网关时，将 `--gateway` 改为网关的 HTTPS 源地址。启动代理后仍需使用该网关认可的账号登录。

如果指定的测试环境只提供远程 HTTP，可在本地联调时显式添加 `--allow-insecure-gateway`。此选项不会加密本地代理到网关的请求。

资讯流、我的资讯、文章及专题简报、订阅、生成任务、站内通知、原件溯源、反馈、专题简报导出和关键日历使用移动网关。关键日历读取后台定时同步的月度快照。登录后，对象检索通过 `GET objects/search` 按名称查询，点选结果后按 `tag_id` 查看实体概况和相关资讯。离线演示模式使用样例目录。部署连通性可先检查相同域名下的网关路径，再验证已有账号的资讯、专题和原件读取。

### 态势总览

「态势总览」读取移动端已实现的 `GET /api/v1/mobile/radar/dashboard`，使用 Envelope 的 `data`、`schema_version=1` 与四个固定主题 ID `cn1`、`cn2`、`fda`、`combo`。正式工作台进入页面或点击「刷新数据」后重新验证 HTTP 缓存，并显示 `snapshot_date`。该读取请求不携带账户令牌。演示模式和旧网关返回 404 时会明确显示本地快照。其他接口错误可重试，页面保留真实错误状态。

管理员可沿用 App 后台的「态势看板」校验和发布流程。四组数据随同一次发布更新，数据更新不需要重新部署网页。Excel 供更新固定表和生成发布配置使用，后台目前通过 JSON 发布。请参考移动端的 [态势看板与 Excel 数据维护](https://github.com/LazyLazyFolivora/BioRadar-APP/blob/68020e51b12e7ac1286ddc8aa693e8d06e0038f4/docs/态势看板与Excel数据维护.md)。

绘图工作簿位于项目 `Data-viewer/outputs/态势数据`。工作表各区块使用固定的 Excel 表名。导入时以表名和列头定位，不依赖单元格位置。

| 工作表 | 对应发布数据 |
| --- | --- |
| 1 类新药 | `Cn1_Annual / Regions / Disease / Mechanism / Overseas` 分别对应 `cn1` 的 `annual / regions / disease / mechanism / overseas`。疾病和机制列为计数，由显示端按期算占比。用 `Cn1_Records` 的药品 ID 建立下钻。 |
| 2 类药品 | `Cn2_01` 至 `Cn2_09` 对应 `cn2` 的同名数字图表 ID。07、08、09 表内比例用小数保存。按现有发布契约，09 的 `series.values` 转成百分点。审批分母见 `Cn2_ApprovalBase`。药品、受理号、年份、地区及下钻以药品 ID 关联。 |
| FDA CDER | `Fda_00` 至 `Fda_09` 对应 `fda` 的图表 ID `0` 至 `9`，占比字段已用百分点表示。发布时同步维护图表序列和明细表。现有逐药名单另行维护。 |
| 复方药物 | `Combo_Disease / Region` 对应 `disease / region`，`Combo_Nodes / Edges` 对应 `network`。通过 `Combo_NodeDrill / EdgeDrill` 与 `Combo_Records` 的药品 ID 关联。 |

2 类药品的网页底表含中药，统计为 176 个跨年去重药品、2025 年 71 个。App 当前发布配置为 173 个、2025 年 69 个。联调时以所连接网关的发布值为准，整组更新前需确认中药纳入范围。FDA 汇总 238 款与现有 237 条逐药明细有独立口径。

### 洞察报告

每次进入页面重新读取报告目录，周报和月报在北京时间跨日后刷新。部分收录日读取失败时可点击「重试」。收藏按登录账号保存在当前浏览器中，重新打开时按该事件涉及的日期合并来源。旧版未记录账号的收藏仍留在本机，不自动归入任何账号。

「洞察报告」默认打开最近有数据的一周，旧的日报日期链接打开对应周报。周报按周一到周日、月报按自然月汇总平台已发布的公开快讯，按北京时间确定收录日。同期重复事件保留最新内容和不同的来源版本。导读优先展示各栏排名靠前的事实类快讯，各栏首次展示 5 条，点击「查看更多」可继续阅读。往期报告在目录区域切换。

「智库月报」是只读 PDF 阅读页。默认打开最新一期，也可从往期目录切换、在新标签页阅读或下载。`GET daily/journals` 读取目录，`GET daily/journals/:id/pdf` 通过登录会话读取后端已发布的 PDF。服务器配置见 [后端洞察报告说明](../../backend/INSIGHT_REPORTS.md)。

正式模式使用 `index.html` 中的 `bioradar-mobile-api` 配置和共用网关的 Bearer 会话。API 返回标准网关响应，前端适配层从 `data` 读取业务字段。页面处理 401、403、加载、失败重试和四类业务状态，线上请求失败时不会回退到样例。

以下是前端适配层提供给页面的读取契约。

| 请求 | 响应 |
| --- | --- |
| GET `daily/issues` | `{ status, coverageStatement?, issues: [{ date }] }` |
| GET `daily/issues/:date` | `{ status, coverageStatement?, issue: { date, cutoff?, triggered?, headlineId?, highlights?, signals?, sections } \| null }` |
| GET `daily/evidence/:id` | `{ status, coverageStatement?, evidence: { id, label?, capturedAt?, disclosedAt?, locator?, sha256?, excerpt?, snapshotUrl?, url? } \| null }` |

`status` 支持 `normal`、`partial_coverage`、`unresolved`、`ambiguous`。栏目为 `{ title, cards }`。卡片必需字段为 `id`、`title` 和 `summary`；可选字段及日期精度、事实引证和对照格式可查看 `daily-fixture.mjs`。版本或字段缺失时页面显示已提供的部分。样例数据与正式读取模式分开。
## 校园统一身份认证（网页）

网页与 Android 复用移动网关。登录调用 POST `auth/school`，提交 `portal_token`，续期和退出分别调用 `auth/refresh`、`auth/logout`。学校凭据仅用于兑换。BioRadar 访问和续期凭据保存在当前标签页的 sessionStorage 中，退出后清除。不要将学校凭据放入 URL、日志或配置。

校园入口默认关闭。启用前需确认生产网关已启用校园登录、网页与网关同源 HTTPS，且校方已提供能向 BioRadar 交接身份的授权页面。普通学校登录页不能替代该页面。

以下为网页端预留的交接约定，尚未确认校方支持。将校方确认的 https://i.cpu.edu.cn 下的交接页面地址填入 index.html 的 bioradar-campus-bridge。网页打开新窗口并附带一次性 state。交接页面需校验应用白名单，仅向指定的 BioRadar 来源发送 postMessage，消息结构为 {type: "bioradar.school", state, portal_token}。网页同时检查学校来源、窗口引用和本次 state。不可用通配符作为目标来源。若学校仅提供 CAS ticket 或 OIDC code，不得将其直接作为 portal_token 使用。

上线验收需使用真实校园账号检查认证、取消、回到原栏目、刷新、续期、设备注销，并核对同一学工号与移动端的用户标识一致。
