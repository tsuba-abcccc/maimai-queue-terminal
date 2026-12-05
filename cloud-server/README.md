# maimai Q Cloud API

为 maimai Q 现场终端提供队列公开展示、玩家资料私有备份、网站线上登记、QQ Bot 查询与终端命令回流。

## 数据权威关系

- 机厅终端始终是队列操作和轮换结果的最终数据源。未绑定玩家账户的玩家资料仍由终端管理；绑定后的账户字段由服务端按资料修订号保护，旧终端快照不能覆盖网页更新。
- 终端操作先写入本机，再上传服务器；服务器不可用时不影响现场排队。
- 网站和 QQ Bot 的修改先保存为待执行命令，终端拉取并按本地规则校验，通过后才成为正式数据。
- 终端可以独立关闭“QQ Bot 联动”；关闭时 Bot 接口停止服务，待执行命令失效，关闭期间不积压通知。
- 终端可以独立关闭“允许线上登记”；关闭后只拒绝新建线上登记，队列查询、通知、资料同步和已有登记管理保持可用。
- `GET /api/queue-status` 与 `GET /api/queue-logs` 是公开接口。只有玩家选择“允许网站显示”后，队列状态才为其当前有效登记返回 QQ；性别、资料 UUID、完整资料库和私有命令不会公开。
- Bot、终端和管理端私有接口分别使用独立令牌，不能在网页前端暴露。

## 环境变量

```dotenv
QUEUE_SYNC_TOKEN=<终端写入令牌，至少 32 个 UTF-8 字节的随机值>
QUEUE_BOT_TOKEN=<Koishi Bot 令牌，至少 32 个 UTF-8 字节且与终端令牌不同>
QUEUE_MANAGEMENT_TOKEN=<管理端令牌，至少 32 个 UTF-8 字节且与前两者不同>
QUEUE_PROFILE_SCOPE_ID=maimai-q-main
QUEUE_DEVICE_ID=
QUEUE_PRIMARY_DEVICE_ID=
QUEUE_DATABASE_PATH=/var/lib/maimai-queue-status/queue.db
QUEUE_PLAYER_AVATAR_DIRECTORY=/var/lib/maimai-queue-status/player-avatars
QUEUE_ONLINE_TIMEOUT_SECONDS=90
QUEUE_TEST_SESSION_LEASE_SECONDS=180
QUEUE_COMMAND_TIMEOUT_SECONDS=600
QUEUE_COMMAND_CLAIM_LEASE_SECONDS=15
QUEUE_COMMAND_RETENTION_SECONDS=2592000
QUEUE_EVENT_RECIPIENT_RETENTION_SECONDS=2592000
QUEUE_CORS_ORIGIN=https://example.com
QUEUE_PUBLIC_SITE_URL=https://example.com
QUEUE_MOBILE_SESSION_TTL_SECONDS=600
QUEUE_MOBILE_SESSION_RETENTION_SECONDS=86400
QUEUE_PLAYER_ACCOUNT_SITE_URL=https://example.com
QUEUE_PLAYER_PROFILE_CREATION_TTL_SECONDS=600
QUEUE_PLAYER_PROFILE_CREATION_SESSION_RETENTION_SECONDS=86400
QUEUE_PLAYER_SESSION_TTL_SECONDS=2592000
# The player app's sign-in: 90 days, renewed by every use; and its status polling limit.
QUEUE_PLAYER_MOBILE_SESSION_TTL_SECONDS=7776000
QUEUE_PLAYER_STATUS_LIMIT_PER_MINUTE=60
QUEUE_PLAYER_BINDING_TTL_SECONDS=600
QUEUE_PLAYER_AUTH_LIMIT_WINDOW_SECONDS=900
QUEUE_PLAYER_AUTH_LIMIT_BLOCK_SECONDS=900
QUEUE_PLAYER_AUTH_LIMIT_FAILURES=5
QUEUE_PLAYER_AUTH_LOOKUP_LIMIT_REQUESTS=30
QUEUE_PLAYER_COOKIE_SECURE=true
# /api/versions: what this venue has deployed, read from these files (defaults match the
# project's Nginx example), and the project's latest release asked from GitHub Releases.
QUEUE_SITE_ROOT=/var/www/queue-site/dist
QUEUE_TERMINAL_UPDATE_MANIFEST=/var/www/queue-site/terminal-updates/terminal-update.json
QUEUE_MOBILE_UPDATE_MANIFEST=/var/www/queue-site/mobile-updates/mobile-update.json
QUEUE_RELEASE_REPOSITORY=tsuba-abcccc/maimai-q
QUEUE_RELEASE_CHECK=on
QUEUE_RELEASE_CHECK_INTERVAL_SECONDS=21600
QUEUE_BOT_AVAILABLE=false
# Only for 1.0.0 clients reading /api/queue-versions, and only where the files above are missing.
QUEUE_LATEST_TERMINAL_VERSION=1.0.1
QUEUE_LATEST_WEBSITE_VERSION=1.0.0
QUEUE_LATEST_BOT_VERSION=0.4.0
```

版本信息（`GET /api/versions`，网页端“机厅与系统”、管理端和现场终端都读它）：`QUEUE_SITE_ROOT` 是网页目录，服务端从其中的 `queue-client-version.json` 读取已部署的网页端版本；`QUEUE_TERMINAL_UPDATE_MANIFEST` 是现场终端更新清单，从中读取机厅可提供的终端版本；两者缺失时对应版本显示为未知。`QUEUE_MOBILE_UPDATE_MANIFEST` 是移动端（玩家应用）的更新清单，格式与终端的相同；缺失时版本信息中移动端显示“暂时不可用”和“这个机厅尚未提供移动端安装包。”。`QUEUE_RELEASE_REPOSITORY` 是查询项目最新发布的 GitHub 仓库（用自己分支部署时改成自己的），服务端默认每 6 小时（`QUEUE_RELEASE_CHECK_INTERVAL_SECONDS`，最少 600）询问一次 GitHub Releases 接口，查询失败时 10 分钟后再试，并保留上次成功的结果；机厅部署的版本比上次读到的发布更新时，下一次请求就再问（两次至少相隔 1 分钟），所以先部署、后发布时，发布后再打开“版本信息”就会显示“已是最新版本”；`QUEUE_RELEASE_CHECK=off` 可关闭查询。现场终端不需要访问 GitHub。`QUEUE_BOT_AVAILABLE` 在 QQ Bot 重构完成前保持 `false`，版本信息中 QQ Bot 显示“暂时不可用”。Docker 部署时，网页目录和更新清单需要挂载进容器并相应设置这两个路径。

`QUEUE_PROFILE_SCOPE_ID` 表示同一机厅共享的玩家资料库。主备终端使用相同值即可读取同一份云端资料；同 UUID 通过递增的资料版本合并，终端仍负责拒绝昵称、QQ 和当前队列冲突。

公开/自建部署必须显式填写 `QUEUE_CORS_ORIGIN` 和 `QUEUE_PUBLIC_SITE_URL`。服务端不会再默认使用维护者的网站地址；前者用于浏览器跨域校验，后者会编码进终端生成的移动设备登记二维码。Docker Compose 会在缺少任一必需地址时拒绝启动配置。

每份鉴权令牌在启用对应私有接口时都必须达到 32 个 UTF-8 字节；三份令牌不能相同。某份配置缺失或过短时，对应私有接口统一返回 `503`；角色令牌相同时，相关私有接口都会返回 `503`。健康检查仍会响应，服务不会降级为未鉴权访问。可使用 `openssl rand -hex 32` 分别生成三份独立令牌。管理令牌可以读取和修改完整队列与私有玩家资料，必须只保存在受控管理设备和服务端环境文件中。

`QUEUE_COMMAND_TIMEOUT_SECONDS` 是资料或队列命令等待终端处理的最长时间，默认 10 分钟。超时命令会被拒绝，玩家可以重新提交；当前权威终端发生接管时，仍在有效期内的命令会自动转交给新终端。

`QUEUE_COMMAND_CLAIM_LEASE_SECONDS` 是终端领取命令后的短期租约，默认 15 秒。同一运行实例不会在租约内重复取得同一命令；如果应用在处理期间异常退出，租约结束后当前权威实例可以重新领取，避免命令永久卡住。

`QUEUE_COMMAND_RETENTION_SECONDS` 控制已完成命令的保留时间，默认 30 天。到期后会删除包含 QQ 的命令载荷，避免私有信息无限期留存。

`QUEUE_EVENT_RECIPIENT_RETENTION_SECONDS` 控制日志通知与 QQ 收件人的私有关联保留时间，默认 30 天。到期后只删除 QQ 收件人关联，公开日志仍会保留。清理由终端同步或 Bot 读取通知时执行。

`QUEUE_PUBLIC_SITE_URL` 是终端“使用移动设备登记”二维码打开的排队页面。`QUEUE_MOBILE_SESSION_TTL_SECONDS` 控制二维码有效时间，默认 10 分钟；`QUEUE_MOBILE_SESSION_RETENTION_SECONDS` 控制已结束会话和结果的保留时间，默认 24 小时。

`QUEUE_PLAYER_PROFILE_CREATION_TTL_SECONDS` 控制终端“创建玩家资料”弹窗中创建玩家账户的二维码的有效时间，默认 10 分钟；`QUEUE_PLAYER_PROFILE_CREATION_SESSION_RETENTION_SECONDS` 控制已完成或过期创建会话的保留时间，默认 24 小时。创建会话会绑定终端运行实例，终端重启后旧二维码不能继续提交。

`QUEUE_PLAYER_ACCOUNT_SITE_URL` 是终端“绑定玩家账户”二维码打开的页面；留空时使用 `QUEUE_PUBLIC_SITE_URL`。公开 HTTPS 部署必须保持 `QUEUE_PLAYER_COOKIE_SECURE=true`。账户会话默认保留 30 天，绑定二维码默认 10 分钟有效；登录、绑定、修改 QQ 或修改密码连续验证失败 5 次后默认限制 15 分钟。

`QUEUE_PLAYER_AVATAR_DIRECTORY` 保存玩家账户上传后统一生成的 512 × 512 WebP。该目录必须与 SQLite 一起持久化和备份，只允许 API 服务账户写入；不要放在每次部署都会替换的源码目录。未显式配置时默认使用数据库同级的 `avatars` 目录。头像处理依赖 `requirements.txt` 中的 Pillow。

## 接口边界

公开接口：

```text
GET  /api/queue-status
GET  /api/queue-logs
GET  /api/queue-versions
GET  /healthz
```

网站线上登记接口不使用 Bot 令牌，仅在终端在线、开启与服务端同步且现场规则允许线上登记时可用：

```text
POST /api/queue-online/profile                 {"qq":"<QQ号>"}
POST /api/queue-online/join                    {"request_id":"<UUID>","qq":"<QQ号>","machine_id":"A"}
GET  /api/queue-online/commands/<command_id>
```

玩家玩家账户使用现场终端生成的一次性绑定凭据和浏览器会话，不使用终端或 Bot 令牌：

```text
POST /api/queue-terminal/player-bindings
GET  /api/player-account/bindings/<binding_token>
POST /api/player-account/bindings/<binding_token>/complete
POST /api/player-account/login
GET  /api/player-account
PATCH /api/player-account/profile
POST /api/player-account/avatar
POST /api/player-account/password
GET  /api/player-account/queue
POST /api/player-account/queue-commands
POST /api/player-account/logout
GET  /api/player-avatars/<64 位小写十六进制引用>.webp
```

修改资料、头像、密码和排队状态需要会话 Cookie 与 `X-CSRF-Token`。头像上传还要求当前资料修订号，原图最大 8 MB；服务端解码、中心裁切并重新编码，不直接公开原始文件。QQ 只能在网页修改，并要求再次输入当前密码。个人排队命令的 QQ 由服务端根据登录账户填写，客户端不能指定或替换；最终操作仍由现场终端校验。

终端二维码对应的移动设备登记接口使用短时会话令牌，不使用 Bot 令牌：

```text
GET  /api/queue-mobile/sessions/<session_token>
POST /api/queue-mobile/sessions/<session_token>/submit
GET  /api/queue-mobile/sessions/<session_token>/result
```

如果未配置 `QUEUE_PUBLIC_SITE_URL`，创建移动登记会话会安全返回 `503`，不会生成指向未知站点或无效相对路径的二维码。

终端“新建玩家资料”使用独立的一次性手机页面。终端创建会话需要 `QUEUE_SYNC_TOKEN`，手机页面只凭短时会话令牌读取和提交资料：

```text
POST /api/queue-terminal/player-profile-sessions
GET  /api/player-profile-creation/sessions/<session_token>
POST /api/player-profile-creation/sessions/<session_token>/complete
```

反向代理必须把 `/api/player-profile-creation/` 转发到 API；二维码页面本身不需要把终端或管理令牌暴露给浏览器。该会话绑定终端运行实例，过期、重复使用或终端重启后均会失效。

终端接口使用 `QUEUE_SYNC_TOKEN`、稳定的 `X-Device-ID`，以及每次进程启动生成的 `X-Terminal-Instance-ID` 和单调递增的 `X-Terminal-Instance-Generation`。服务器只允许当前权威运行实例上传快照、领取命令和提交回执；旧版终端缺少实例请求头时仍按稳定设备编号兼容：

```text
POST /api/queue-status
GET  /api/queue-terminal/profiles
GET  /api/queue-terminal/commands
POST /api/queue-terminal/mobile-registration-sessions
POST /api/queue-terminal/commands/<command_id>/result
```

Koishi 接口，使用 `QUEUE_BOT_TOKEN`：

```text
POST  /api/queue-bot/players      {"qq":"<QQ号>"}
POST  /api/queue-bot/profiles     {"qq":"<QQ号>"}
POST  /api/queue-bot/events       {"qq":"<QQ号>","after":0,"limit":50}
GET   /api/queue-bot/events?after=<游标>&limit=50
PATCH /api/queue-bot/profiles/<profile_id>
POST  /api/queue-bot/queue-commands
POST  /api/queue-bot/identity
GET   /api/queue-bot/commands/<command_id>
```

管理端接口，使用独立的 `QUEUE_MANAGEMENT_TOKEN`，请求统一带有 `Authorization: Bearer <QUEUE_MANAGEMENT_TOKEN>`：

```text
GET   /api/queue-management/overview
POST  /api/queue-management/commands
POST  /api/queue-management/queue-commands
POST  /api/queue-management/queue-reorders
POST  /api/queue-management/registrations
GET   /api/queue-management/commands/<command_id>
PATCH /api/queue-management/profiles/<profile_id>
POST  /api/queue-management/profiles/<profile_id>/password
PATCH /api/queue-management/terminal-policy
PATCH /api/queue-management/terminal-settings
PATCH /api/queue-management/registration-availability
PATCH /api/queue-management/machine-status
GET   /api/queue-management/logs
```

管理命令只进入待执行命令表，不直接改写 `queue_snapshot`。现场终端会复核队列批次、登记上下文、机台稳定身份和配置修订号；过期或冲突请求返回拒绝结果。设置接口覆盖登记排队状态、营业时间、机台分组与完整配置、机台停止状态和已经开放的终端策略。同步总开关、同步模式、服务地址和终端令牌仍由现场终端维护，不通过管理 API 迁移。`/api/queue-management/overview` 和 `/logs` 返回完整私有数据，只能从受控管理端调用。

当公开快照中的 `onebot_sync_enabled` 为 `false` 时，上述所有 Bot 接口返回 `503 QQ Bot 联动已关闭`。服务器保留玩家资料，但会拒绝待执行命令、清除当前通知收件关系，并且不会在重新开启后补发关闭期间的事件。

按 QQ 筛选一律使用 HTTPS POST JSON 请求体，避免 QQ 进入 Nginx、Gunicorn 或监控系统的 URL 访问日志。GET 仅用于不含 QQ 查询条件的全量读取。

`QUEUE_BOT_TOKEN` 是服务级凭据，不是单个玩家的登录凭据。持有该令牌的服务可以读取完整玩家资料库中的昵称、性别、默认偏好、资料 UUID 和 QQ，也可以读取当前登记绑定及通知事件中的全部 QQ 收件人；还可以请求修改任一与 `actor_qq` 相符的玩家资料。玩家命令只能操作发送者本人，是 Koishi 插件结合 OneBot 会话身份施加的限制。Bot 令牌必须只保存在受控服务端，泄漏后应立即轮换。

当前允许 QQ 用户修改自己的昵称、性别和默认游玩偏好，并管理与发送者 QQ 对应的本人登记。QQ 是身份键，不能通过普通资料修改命令更换。线上登记尚未在现场签到时只允许退出排队；创建后的 30 分钟签到时限和轮到时自动退出规则由现场终端执行。关闭“允许线上登记”只会隐藏并拒绝新建入口，不影响这些已有功能。

未登录网站只能查询与指定 QQ 对应的单份资料并创建线上登记，不能取得完整玩家资料库。绑定并登录本人账户后，可以修改本人资料并管理本人登记；服务端按账户关联资料确定身份，不能通过提交其他 QQ、昵称、玩家编号或登记编号操作他人。网站提交成功后只会获得不含私有命令载荷的状态回执；现场终端仍会重新检查队列批次、资料、机台状态、登记上限和本次偏好。

### 排队命令

Koishi 使用 `POST /api/queue-bot/queue-commands` 提交本人操作。请求包含 `request_id`、`actor_qq` 和 `operation`，并按操作附带机台或本次游玩偏好。当前操作包括：

- `JOIN_QUEUE`
- `DEFER_ONE_ROUND` / `CANCEL_DEFER_ONE_ROUND`
- `TEMPORARILY_LEAVE` / `CANCEL_TEMPORARY_LEAVE`
- `TRANSFER_MACHINE`
- `CHANGE_PLAY_PREFERENCE`
- `LEAVE_QUEUE`

服务器按最新公开快照先行检查，终端再以本机状态复核。相同 `request_id` 和相同请求内容会返回原命令，不会重复建立登记或执行操作；同一玩家已有待处理命令时，新请求返回 `409`。

## Koishi 资料修改示例

Koishi 必须把 OneBot 事件中的发送者 QQ 写入 `actor_qq`，服务器会确认它与资料绑定一致：

```http
PATCH /api/queue-bot/profiles/37e41698-46f8-489b-92dc-d29c71f00f7d
Authorization: Bearer <QUEUE_BOT_TOKEN>
Content-Type: application/json

{
  "request_id": "d4a50f7f-e37c-43fd-b5a8-bd8fd79dd274",
  "actor_qq": "12345678",
  "nickname": "新昵称",
  "gender": "UNDISCLOSED",
  "default_preference": "OPEN_TO_JOIN"
}
```

服务器返回 `202 Accepted` 和 `command_id`。Koishi 随后查询 `/api/queue-bot/commands/<command_id>`：

- `PENDING`：等待终端处理。
- `APPLIED`：终端已经接受并写入本机。
- `REJECTED`：本地资料较新、昵称冲突或资料已不存在；通过 `result_detail` 向玩家说明。
- 超过命令有效期仍未被终端处理时，也会变为 `REJECTED`，不会永久停留在待处理状态。

相同 `request_id` 重试不会创建重复命令。一个资料已有待处理命令时，新的修改返回 `409`。

`APPLIED` 只表示当前权威终端已经完成本机持久化。服务器不会根据命令载荷直接改写玩家资料；资料接口会在终端随后上传的新快照中更新，从而始终以终端实际保存的内容为准。

终端读取命令时，服务器会记录领取时间与领取终端。命令先被服务器标记为超时后，如果当前权威终端已经领取并实际写入，首个迟到回执仍可把结果纠正为 `APPLIED`。该纠正只适用于服务器自身产生的超时结果，不能覆盖终端已经返回的首个 `APPLIED` 或 `REJECTED`。

## 通知轮询

Koishi 保存每个机厅的 `next_cursor`，周期读取：

```text
GET /api/queue-bot/events?after=<next_cursor>&limit=50
```

每个事件包含 `affected_players`，可以按 `qq_number` 发送与本人有关的日志；`operation_source` 说明事件来自现场终端、移动设备登记、QQ Bot、系统自动流程或预留的网站远程操作。事件首次入库时会一次性固定当时的 QQ 接收人；同一事件编号再次上传不会增加、替换收件人，之后修改资料 QQ 也不会把历史通知转给另一账号。`PLAYING_CHANGED` 可用于游玩位置通知；未到场、暂缓一次、暂时离开和退出等事件也会保留对应 QQ 关联。开始新队列后，上一队列的当前登记关联会清除；历史通知关联在达到配置的保留期限后删除。

使用 POST 按 QQ 筛选事件时，`affected_players` 只返回该 QQ 自己的关联，不会附带同一事件中其他玩家的 QQ。使用 GET 读取全量通知时仍会返回全部收件人，供受信任的 Koishi 服务统一投递。同一玩家在当前队列批次退出后重新登记时，当前 QQ 绑定会跟随新登记；退出期间已经固定的历史通知收件人不会改变。

## 本地验证

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m unittest -v
```

Windows PowerShell 激活命令为 `.venv\Scripts\Activate.ps1`。

## Docker 部署

1. 复制 `.env.example` 为 `.env`，分别生成终端、Bot 和管理端令牌。
2. 设置稳定的 `QUEUE_PROFILE_SCOPE_ID`；默认 `/app/data/player-avatars` 会与 SQLite 共用 `queue-status-data` 持久卷。
3. 运行 `docker compose up -d --build`，确认镜像已经安装 Pillow。
4. 将 `nginx-location.conf.example` 中的 location 加入自己的 HTTPS 站点。
5. 执行 `nginx -t` 并重载 Nginx。
6. 访问 `https://example.com/queue-api-healthz` 验证服务（将域名替换为自己的域名）。

## systemd 部署

1. 将 `app.py` 和 `requirements.txt` 部署到 `/opt/maimai-queue-status`。
2. 在该目录创建 `venv` 并安装依赖。
3. 创建仅 root 可读的 `/etc/maimai-queue-status.env`，填写上述环境变量。
4. 创建仅 `maimaiqueue` 可访问的数据目录和头像目录：`install -d -o maimaiqueue -g maimaiqueue -m 0700 /var/lib/maimai-queue-status /var/lib/maimai-queue-status/player-avatars`。若已有 `queue.db`、`queue.db-wal` 或 `queue.db-shm`，将它们的属主改为 `maimaiqueue:maimaiqueue`，权限改为 `0600`。
5. 安装 `maimai-queue-status.service`，执行 `systemctl daemon-reload` 和 `systemctl enable --now maimai-queue-status`。

服务单元使用 `UMask=0077`，确保以后创建的 SQLite 数据库、WAL 和 SHM 文件不会被其他本机用户读取。调整既有文件权限后应重启服务，并确认 `ls -la /var/lib/maimai-queue-status` 中目录为 `drwx------`、文件为 `-rw-------`。

不要提交 `.env`、生产数据库或任何令牌。`QUEUE_BOT_TOKEN` 只应存在于 Koishi 服务端配置中；`QUEUE_MANAGEMENT_TOKEN` 只应存在于管理端的受控配置或管理员输入中，不能发送到群聊、浏览器或公开仓库。

## 已有服务器升级与首次联调

从 1.0.2 起，已有服务器的升级用发布包和部署脚本完成，见 [发布与部署](../docs/deploy.md)：自动备份、换服务端、换网页端、放终端更新，失败自动退回。下面的手工步骤留作首次联调和排查时参考。

不要在旧后端上直接启用 Koishi 插件或管理端。Bot 需要新版 `app.py`、独立的 Bot 令牌和 Nginx 的 `/api/queue-bot/` 路由同时生效；管理端还需要 `/api/queue-management/` 路由和独立管理令牌；只更新其中一项仍然无法使用。

### 1. 升级后端

升级时保留原有 `QUEUE_SYNC_TOKEN` 和 `QUEUE_PROFILE_SCOPE_ID`，否则现场终端会失去写入权限或改用另一份玩家资料库。另行生成 Bot 令牌：

```bash
openssl rand -hex 32
```

把结果写入服务器的 `.env` 或 `/etc/maimai-queue-status.env`，变量名为 `QUEUE_BOT_TOKEN`。它不能与 `QUEUE_SYNC_TOKEN` 相同，也不能少于 32 个 UTF-8 字节。

systemd 部署建议先停止服务并备份数据目录，再更新文件：

```bash
sudo systemctl stop maimai-queue-status
sudo cp -a /var/lib/maimai-queue-status "/var/lib/maimai-queue-status.backup-$(date +%Y%m%d-%H%M%S)"
sudo install -m 0644 cloud-server/app.py /opt/maimai-queue-status/app.py
sudo install -m 0644 cloud-server/webpush.py /opt/maimai-queue-status/webpush.py
sudo install -m 0644 cloud-server/generate_vapid_key.py /opt/maimai-queue-status/generate_vapid_key.py
sudo install -m 0644 cloud-server/requirements.txt /opt/maimai-queue-status/requirements.txt
sudo /opt/maimai-queue-status/venv/bin/pip install -r /opt/maimai-queue-status/requirements.txt
sudo install -m 0644 cloud-server/maimai-queue-status.service /etc/systemd/system/maimai-queue-status.service
sudo systemctl daemon-reload
sudo systemctl start maimai-queue-status
sudo systemctl status maimai-queue-status --no-pager
```

网页推送（1.2.0 起）：服务端用 `webpush.py` 向玩家开启推送的浏览器发送排队通知，依赖 `requirements.txt` 中的 `cryptography`。在服务器上运行一次 `sudo -u <服务账户> /opt/maimai-queue-status/venv/bin/python /opt/maimai-queue-status/generate_vapid_key.py /var/lib/maimai-queue-status/vapid-private.pem` 生成私钥（权限 600，已存在时不覆盖，只输出公钥），再在环境文件中设置 `QUEUE_VAPID_PRIVATE_KEY_PATH=/var/lib/maimai-queue-status/vapid-private.pem`，可选 `QUEUE_VAPID_SUBJECT`（`mailto:` 或 `https` 地址，默认用 `QUEUE_PUBLIC_SITE_URL`），重启服务。不设置时推送关闭，其他功能照常。私钥与数据库一起备份；更换私钥后，玩家需要在网页端重新开启推送。详见 `docs/cloud-queue-sync.md` 的“网页推送”。

`app.py` 启动时会补齐新增的数据表和字段，不会清空已有队列快照。上述命令假定当前目录是仓库根目录；若服务器上的源码位于其他位置，应替换命令左侧的源文件路径。

Docker 部署则在保留原数据卷的前提下更新代码与 `.env`，再执行：

```bash
cd cloud-server
docker compose up -d --build
docker compose logs --tail=100 maimai-queue-status
```

### 2. 更新 Nginx 路由

把当前 [nginx-location.conf.example](./nginx-location.conf.example) 中的 `/api/queue-online/`、`/api/queue-mobile/`、`/api/queue-bot/`、`/api/queue-terminal/`、`/api/queue-management/`、`/api/player-account/` 和 `/api/player-avatars/` location 合并到现有 HTTPS 站点。头像上传的精确路径 `/api/player-account/avatar` 需要 `client_max_body_size 9m`，其他账户接口继续使用 `1m`。不要用示例文件覆盖站点中的证书、静态网站或其他 location。随后执行：

```bash
sudo nginx -t
sudo systemctl reload nginx
```

### 3. 验证线上接口

先验证公开健康检查：

```bash
curl -i https://example.com/queue-api-healthz
curl -i https://example.com/api/queue-management/overview
curl -i -X POST https://example.com/api/player-account/avatar
curl -i https://example.com/api/player-avatars/0000000000000000000000000000000000000000000000000000000000000000.webp
curl -i -X POST -H 'Content-Type: application/json' \
  -d '{"qq":"00000"}' https://example.com/api/queue-online/profile
curl -i https://example.com/api/queue-mobile/sessions/invalid-token
curl -i 'https://example.com/api/queue-bot/events?after=0&limit=1'
```

第一条应返回 `200`。第二条故意不带管理令牌，应返回 `401` 和“管理端认证失败，请核对管理令牌”；带正确管理令牌时应返回 `200` 或现场终端尚未上传新版快照时的明确状态。第三条未登录上传头像应返回 JSON `401`；第四条不存在的头像应返回 JSON `404`。随后线上登记测试 QQ 不存在时通常返回 `404 PROFILE_NOT_FOUND`，移动登记无效令牌返回 JSON `404`，无令牌访问 Bot 路由返回 `401` 和“Bot 认证失败”。其他结果的含义如下：

- `404 接口不存在`：新版 `app.py` 或 Nginx 的 `/api/queue-bot/` 路由尚未部署。
- `503 服务器鉴权配置无效`：Bot 令牌缺失、少于 32 字节，或与终端令牌相同。
- Nginx 的 HTML `404`：请求没有转发到后端，检查站点中的 location。

再在不把令牌写入命令历史的情况下验证鉴权和玩家资料：

```bash
read -rsp 'QUEUE_BOT_TOKEN: ' QUEUE_BOT_TOKEN; echo
curl -sS -H "Authorization: Bearer ${QUEUE_BOT_TOKEN}" \
  'https://example.com/api/queue-bot/events?after=0&limit=1'
curl -sS -X POST \
  -H "Authorization: Bearer ${QUEUE_BOT_TOKEN}" \
  -H 'Content-Type: application/json' \
  -d '{"qq":"替换为已建资料的QQ号"}' \
  'https://example.com/api/queue-bot/profiles'
unset QUEUE_BOT_TOKEN
```

两条鉴权请求都应返回 JSON，而不是 `401` 或 `404`。如果返回 `503 QQ Bot 联动已关闭`，请在现场终端确认“与服务端同步”和“QQ Bot 联动”均已开启；其他 `503` 表示鉴权配置无效。资料查询返回空数组时，通常不是 Koishi 问题：确认现场安装的是当前 `terminal` 变体、右上角同步状态已成功，并且该玩家资料确实填写了同一个 QQ 号。纯本地 `local` 变体不会上传资料。

### 4. 启用 Koishi

服务器验证通过后，再按 [Koishi 插件说明](../koishi-bot/README.md) 安装插件。Koishi 必须已经启用数据库、HTTP 服务和在线的 OneBot 适配器。首次联调依次执行：

```text
查看队列
我的资料
我的排队
加入排队
```

`查看队列` 验证公开队列读取；“我的资料”和“我的排队”验证 OneBot 会话 QQ、私有鉴权和终端资料同步。“加入排队”会真实建立登记，只应使用准备好的测试玩家资料执行。登记建立后，还应在现场终端确认“线上登记 · 待签到”、完成签到，并分别验证 Bot 的暂缓一次、暂时离开、切换机台、修改本次偏好和退出排队。
