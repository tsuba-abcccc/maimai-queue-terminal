# maimai Q

[![Version](https://img.shields.io/badge/version-1.0.2-007AFF)](https://github.com/tsuba-abcccc/maimai-queue-terminal/releases)
[![Android](https://img.shields.io/badge/Android-10%2B-34C759?logo=android&logoColor=white)](https://developer.android.com/about/versions/10)
[![Kotlin](https://img.shields.io/badge/Kotlin-2.2.10-7F52FF?logo=kotlin&logoColor=white)](https://kotlinlang.org/)
[![Jetpack Compose](https://img.shields.io/badge/UI-Jetpack%20Compose-007AFF)](https://developer.android.com/compose)

面向机厅现场、支持 1 至 10 台机台的电子排队系统。maimai Q 用电子队列模拟现场“挪东西排卡”的流程，在保留玩家游玩偏好和现场调整能力的同时，提供等待时间估算、本机保存、操作日志，并可选择与服务端同步。

现场终端是队列的最终操作端。网络不可用时，排队仍然完整运行在终端本机；开启同步后，网页端、移动端、管理端和 QQ Bot 可以查看队列，并提交由现场终端校验后执行的操作。

> 用于真实现场前，请先根据本机厅规则完成测试，并安排能够处理误操作和机台故障的现场人员。

## 项目由哪些部分组成

| 部分 | 文件夹 | 说明 |
| --- | --- | --- |
| 现场终端、本地版、管理端 | [`android/app/`](android/app/) | 同一个安卓模块的三个版本：横屏现场终端（联网）、纯本地版（不联网）、管理员用的竖屏管理端 |
| 移动端 | [`android/player-app/`](android/player-app/) | 玩家用的安卓应用（1.1.0 开发中），数据层在 [`android/player-client/`](android/player-client/) |
| 排队核心、共用界面 | [`android/queue-core/`](android/queue-core/)、[`android/ui-common/`](android/ui-common/) | 排队规则和估时的纯 Kotlin 实现；终端与移动端共用的界面组件 |
| 机厅实例服务端 | [`cloud-server/`](cloud-server/) | Flask + SQLite 的同步与查询接口，每个机厅部署一份 |
| 网页端 | [`public-site/`](public-site/) | Vue + Vite 的公开队列页、玩家账户、扫码登记 |
| QQ Bot | [`koishi-bot/`](koishi-bot/) | Koishi OneBot 插件（暂时停用，重构后随新版本恢复） |
| 发布与部署 | [`deploy/`](deploy/) | 维护者的发布脚本和各机厅的部署脚本 |
| 文档 | [`docs/`](docs/) | 见 [文档索引](docs/README.md) |

安卓的五个模块是一个 Gradle 工程，构建命令都在 `android/` 中运行；服务端、网页端和 QQ Bot 各自在自己的文件夹中构建和测试。

## 快速链接

- [玩家使用手册](docs/user-manual.md)
- [更新日志](docs/update.md)
- [版本路线](docs/roadmap.md)
- [发布与部署](docs/deploy.md)
- [公开测试版自建部署方案](docs/public-beta-deployment.md)
- [服务端部署说明](cloud-server/README.md)、[网页端说明](public-site/README.md)、[QQ Bot 说明](koishi-bot/README.md)
- [同步协议](docs/cloud-queue-sync.md)、[文案规范](docs/copywriting-guide.md)、[界面规范](docs/ui-guide.md)
- [文档索引](docs/README.md)：各版本发布说明、计划与设计、审查记录和定稿示意图

## 项目定位

maimai Q 处理的是机厅现场排队，不是线上预约系统。它把现场的 1 至 10 台机台视为各自独立的队列，并把每名玩家的登记、游玩偏好和现场状态组合成一轮轮可执行的等待位置。

| 概念 | 含义 |
| --- | --- |
| 登记 | 一名玩家的一次排队记录 |
| 等待位置 | 按顺序和游玩偏好组成的一轮候场玩家 |
| 游玩位置 | 当前应当正在对应机台游玩的玩家 |
| 允许他人加入 | 接受系统与另一名开放玩家自动组成共同游玩 |
| 固定组合 | 两份登记固定一起进入游玩位置，不参与自动重新配对 |

主要功能（完整说明见[玩家使用手册](docs/user-manual.md)和[更新日志](docs/update.md)）：

- **排队与现场推进**：最多 10 台机台和机台分组；单人游玩、允许他人加入、固定组合；结束本轮、撤回、补入；按各机台计划时间估算等待时间。
- **延后与未到场**：暂缓一次、轮空一次、暂时离开，以及未到场的处理；单人游玩时允许后方的登记越过。
- **自动在两台机台之间安排登记**：一对机台之间，按开始等待的先后把登记自动转至能更早游玩的机台，转至前先预览。
- **玩家资料与玩家账户**：玩家资料库、临时登记、使用移动设备登记；玩家账户（玩家资料加上密码保护）可以在网页端和移动端管理资料、头像和本人的登记。
- **线上登记与签到**：网页端、移动端和 QQ Bot 可以用已绑定 QQ 的玩家资料线上登记，登记后需要到现场签到。
- **管理端**：管理员在手机上查看全部机台，处理登记、调整顺序，管理营业时间、机台和终端设置。
- **本机保存与同步**：现场变化先保存到终端本机再上传；服务端的修改先成为待执行命令，由终端校验后生效；网络故障不影响现场排队。
- **在线更新**：现场终端从 1.0.1 起可以在“应用详情”中检查、下载并安装机厅服务器提供的新版本。

## 系统架构

```mermaid
flowchart LR
    Player[现场玩家] --> Terminal[现场终端]
    Terminal --> Local[(终端本机队列与玩家资料)]
    Terminal -->|上传队列与资料<br/>拉取并回执命令| API[机厅实例服务端]
    Web[网页端] <-->|公开查询、玩家账户、线上登记| API
    Mobile[移动端] <-->|本人登记、提醒、扫码| API
    Manager[管理端] <-->|管理命令| API
    Bot[QQ Bot] <-->|私有查询与待执行命令| API
```

- 现场终端是队列与玩家资料的最终数据源；其他各端提交的修改都由终端校验后执行。
- 本机保存优先于同步，服务器故障不会中断现场排队。
- 服务端按白名单构造公开数据，不原样保存终端传来的未知字段。

## 运行要求

- **现场终端**：Android 10（API 29）或更高，横屏、固定摆放并持续供电的平板；与服务端同步时需要联网。
- **管理端、移动端**：Android 10 或更高的手机。
- **开发环境**：JDK 21；Android SDK 36；项目自带 Gradle Wrapper 9.5.0。主要版本：Android Gradle Plugin 9.3.0、Kotlin 2.2.10、Jetpack Compose BOM 2026.02.01，minSdk 29、targetSdk 36。服务端需要 Python 3；网页端和 QQ Bot 需要 Node.js 与 pnpm。

## 构建

安卓应用（在 `android/` 中运行；Windows 用 `.\gradlew.bat`）：

```bash
cd android
./gradlew :app:packageLocalDebugApk                                    # 本地版调试包
./gradlew :app:packageTerminalDebugApk -PENABLE_TERMINAL_BUILD=true    # 现场终端调试包
./gradlew :app:packageManagementDebugApk                               # 管理端调试包
./gradlew :player-app:assembleDebug                                    # 移动端调试包
```

`package…DebugApk` 生成的调试包复制到仓库根目录的 `output/apk/`，文件名带版本号。第一次构建需要联网下载依赖。

- **本地版**（应用 ID `com.abcccc.maimaiqueue.local`）不申请联网权限，构建时强制写入空的服务器地址和令牌。
- **现场终端**（应用 ID `com.abcccc.maimaiqueue`）由 `ENABLE_TERMINAL_BUILD=true` 开启。公开构建必须显式传入 `-PEMBED_TERMINAL_SYNC_CONFIG=false -PQUEUE_SYNC_URL= -PQUEUE_SYNC_TOKEN=`，不含任何机厅的地址和令牌，安装后在“应用设置”中填写。只在受控设备间传递的私有包才可以预置连接（`-PEMBED_TERMINAL_SYNC_CONFIG=true`），绝不能公开发布。
- **管理端**的管理令牌是高权限凭据，不写入仓库或公开安装包；未预置时首次启动由管理员输入。

正式版本由维护者用 `deploy/release.sh` 构建、签名、核对并打包，步骤见[发布与部署](docs/deploy.md)。签名密钥和密码不在仓库中；各版本的公开安装包使用同一长期证书签名，证书 SHA-256 指纹为 `daa2e919d2f8d956c0a93417aae601e6ec658edc5ae7c9673830c53f649ec925`。公开渠道只能发布经过正式签名和核对的安装包，不能发布调试包、未签名包或预置了机厅连接信息的终端包。

服务端、网页端和 QQ Bot：

```bash
cd cloud-server && cp .env.example .env && docker compose up -d --build   # 服务端（Docker 部署；systemd 部署见服务端说明）
cd public-site && pnpm install && pnpm build                              # 网页端，输出 dist/
cd koishi-bot && pnpm install && pnpm build                               # QQ Bot
```

不自行构建的部署者可以直接使用 [GitHub Releases](https://github.com/tsuba-abcccc/maimai-queue-terminal/releases) 中的发布包，按[发布与部署](docs/deploy.md)或[公开测试版自建部署方案](docs/public-beta-deployment.md)部署。

## 测试

```bash
cd android
./gradlew :queue-core:test :ui-common:testDebugUnitTest \
  :app:testLocalDebugUnitTest :app:testTerminalDebugUnitTest :app:testManagementDebugUnitTest \
  :player-client:test :player-app:testDebugUnitTest -PENABLE_TERMINAL_BUILD=true
```

```bash
cd cloud-server && python -m unittest        # 服务端
cd koishi-bot && pnpm test                   # QQ Bot
cd public-site && pnpm build                 # 网页端构建
node public-site/scripts/export-player-client-fixtures.mjs --check   # 移动端与网页端的对照数据是否最新（在仓库根目录运行）
```

## 项目结构

```text
maimai-queue-terminal/
├─ android/                安卓应用的 Gradle 工程
│  ├─ app/                 现场终端、本地版、管理端
│  ├─ player-app/          移动端
│  ├─ player-client/       移动端数据层
│  ├─ ui-common/           共用界面
│  ├─ queue-core/          排队核心
│  └─ gradle/  settings.gradle.kts  build.gradle.kts  gradlew …
├─ cloud-server/           机厅实例服务端
├─ public-site/            网页端
├─ koishi-bot/             QQ Bot
├─ deploy/                 发布与部署脚本
├─ scripts/                生成玩家手册 PDF 的脚本
├─ docs/                   文档（索引见 docs/README.md）
└─ output/                 本机构建产物（不进入 Git）
```

## 数据和隐私

| 数据 | 终端本机 | 服务端私有数据 | 公开网页端 |
| --- | --- | --- | --- |
| 昵称、机台、队列位置 | 是 | 是 | 是 |
| 游玩偏好、暂缓一次、暂时离开、未到场 | 是 | 是 | 是 |
| 公开队列事件 | 是 | 是 | 是 |
| 当前登记的 QQ 号 | 是 | 是 | 由玩家决定，仅当前登记详情 |
| 性别、默认游玩偏好 | 是 | 是 | 否 |
| 玩家资料 UUID | 是 | 是 | 否 |

应用关闭了 Android 系统备份。开启同步后，玩家资料和完整 QQ 只通过需要专用令牌的私有接口保存；只有选择“允许网页端显示”的玩家，其 QQ 才会随当前有效登记出现在网页端详情中。仓库中没有生产环境的令牌或正式签名密钥。

## 参与开发

提交改动前请注意：

1. 队列逻辑应模拟现场真实推进，不能只调整画面顺序。
2. 游玩位置玩家与等待玩家的状态变化必须分开处理。
3. 会延后其他玩家的操作需要明确确认和对应测试。
4. 新增公开同步字段时，必须同步检查隐私白名单和旧协议兼容。
5. 界面文字遵循[文案规范](docs/copywriting-guide.md)，界面样式遵循[界面规范](docs/ui-guide.md)；现场终端、网页端、移动端的流程和文字保持一致。

建议先创建 Issue 说明现场场景、预期队列演化和边界情况，再提交 Pull Request。

## 许可证

本项目按 [GNU General Public License v3.0](LICENSE) 发布，SPDX 标识为 `GPL-3.0-only`。复制、修改和分发时应遵守许可证中的源代码公开与版权声明要求。

## 声明

maimai Q 是独立开发的非官方现场排队工具，与 SEGA 或 maimai 官方没有隶属、授权或背书关系。项目名称中提及的产品和商标归其各自权利人所有。
