# Android B 稿接口与验收

移动端接口统一使用 `/api/v1/mobile` 前缀和登录令牌。上线前在后端环境执行 `alembic upgrade head`，确认唯一版本为 `ef1453f7cab1`，再启动服务。迁移链合并日历与校园登录分支，并新建 reader_actions、reader_profiles、calendar_follows、local_device_sessions 和 reader_feedback 表，并扩展会话和通知字段。

## 已接入

| 操作 | 接口 | 行为 |
| --- | --- | --- |
| 快讯、专题报告 | GET /articles/{id} 或 /reports/{id} | 返回 liked、favorited、my_mark，阅读时更新浏览历史 |
| 点赞、收藏 | POST /docs/{id}/{likes 或 favorites}/state | 请求体为 `{"enabled":true}` 或 `{"enabled":false}`。重复设置同一状态不会重复记录，独立于文档评价 |
| 个人列表 | GET /me/reading/{favorites、likes 或 history} | page 从 1 开始，limit 默认 20，上限 50。返回 items、has_more，仅显示当前可读的已发布内容 |
| 导入旧收藏 | POST /me/favorites/import | ids 最多 100 个，用户在「我的收藏」选择导入，成功项从本机旧列表移除 |
| 清空浏览记录 | POST /me/history/clear | 发送空对象，保留已读和通知记录 |
| 昵称与搜索历史 | GET、POST /me/profile | nickname 最多 30 字，search 追加去重后保留最近 8 条，clear_searches 清空 |
| 热门与速览 | GET /discovery | 近 7 天公开快讯按点赞数、发布时间排序。推荐词取自公开标签，按栏目统计快讯篇数，不代表药品受理数量 |
| 同栏目推荐 | GET /docs/{id}/related | 仅使用公开快讯，每页 5 条，排除当前文章 |
| 日历节点关注 | POST /calendar/follow | 传入 month、milestone_id、enabled，开启时验证当月快照中的节点，按账号幂等写入。GET /calendar 加 include_follows=true 读取个人状态，不修改共享缓存 |
| 主题、日历、通知与任务 | 复用既有接口 | 我的关注按快讯和专题分类。月历按月、类型查询，列表每批显示 30 条 |
| 个人头像 | POST /me/avatar | pixels 为 128 × 128 RGBA 字节的 Base64，空字符串恢复默认头像。GET /me/profile 仅返回本人的头像 |
| 文字反馈 | POST /me/feedback | message 为 1 到 1500 字，doc_id 可选，后台「用户反馈」可分页查看、标为已处理 |
| 分享 | POST /docs/{id}/share | 返回 path 和 expires_at，可拼接同源地址在浏览器阅读 |
| 登录设备 | GET /me/devices、POST /me/devices/{id}/revoke 和 POST /me/logout | 仅限同一登录方式下本人的会话，注销后访问和刷新同时失效 |

普通与校园登录返回 reader_actions、calendar_follows 和 reader_tools 能力标识。日历仅给有明确日期的节点标绿点，月份估计值在月列表展示。开启调度的 worker 在北京时间 9 点后为当日明确日期的关注节点写入站内通知，每个账号每个节点至多一次。旧服务未声明时保留本机收藏、历史、昵称和原有「有用」评价。升级后重新登录可刷新能力。旧浏览记录和搜索记录不会自动上传。

## 客户端边界

- 系统分享仅为已发布、非演示的平台文章附加链接。持链接者无需登录即可阅读纯文本，7 天后或版本变更、撤回后失效。私人内容不产生公开链接。
- Android 在关注未来节点的设备上注册本地通知，北京时间当天 9 点触发，系统省电策略可能延迟。退出或切换账号将清理提醒。权限被拒时仍可查看站内通知。其他设备操作不会即时同步已排定的本机通知。预计月份没有确定日期，隐藏添加入口。
- 头像在客户端裁剪，只上传缩略图。校园改密由学校身份系统负责。开发用本地账号也支持查看与下线设备，生产环境继续禁用本地登录。升级前签发的无设备 ID 令牌需重新登录才能管理会话。
- 历史列表记录最近阅读时间。导出报告也会读取报告并更新该时间。

## 验收

- 后端在独立 PostgreSQL 库运行 test_library、test_campus_auth、test_calendar。新增 test_reader_actions 验证未登录、跨账号访问、收藏导入、重复操作、点赞独立性、历史清除、公开推荐和资料同步。
- 使用 `py -3.12 scripts/check-mobile-ui.py --browser chrome` 检查 WebView 前端，使用 `scripts/check-dashboard.py` 检查态势。两者使用隔离测试数据。
- 真机需另行核验系统分享、日历应用和跨设备登录。预览包使用调试签名。
