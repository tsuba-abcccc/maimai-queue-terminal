# 仓库整理方案（2026-11-30 重写，同日实施）

> 维护者：“按方案整理”。实施记录见交接记录 [`8.1`](../handoff/2026-11-30-handoff.md)。文中“现状”一节描述的是整理之前的仓库。GitHub 仓库已改名为 `maimai-q`（维护者：“改名为 maimai-q”）。

维护者（2026-11-27）：“实际上这个项目早就不只是终端了，而是多端建在一个项目里。之后有机会可以整理一下项目目录使之有序。”2026-11-30：“我现在想整理一下项目仓库”“改动可以大一些，关键是整理清楚。但是不能产生较大影响”“整理的同时删除一些没用的旧文件”。

本文件只提出方案，编写时没有移动或删除任何文件。文中的数字均于 2026-11-30 读文件或运行只读命令核对。11-27 的旧版方案（推荐只整理文档）已由本文取代：那以后仓库多了移动端的三个模块和发布脚本，维护者也接受更大的改动，所以现在推荐把安卓工程收进一个文件夹。

## 一、结论

推荐一次整理到位，分几次提交：

1. **安卓工程收进 `android/`**：根目录的 Gradle 文件和五个安卓模块（`app`、`queue-core`、`ui-common`、`player-client`、`player-app`）移入 `android/`。模块名、应用 ID、签名和安装包文件名都不变，已安装的终端、管理端、移动端照常覆盖升级。
2. **文档按用途分开**：`docs/releases/` 只留版本发布说明；计划与设计、审查与排查分到 `docs/plans/`、`docs/reviews/`；定稿示意图从临时目录复制到 `docs/mockups/`；加一份文档索引。
3. **删除没用的旧文件**：过时的宣传材料、0.2 版的截图、0.9.2 时生成且早已过时的手册 PDF 等（第四节）；本机的旧工作树、已并入的分支和临时文件移到废纸篓。
4. **README 重写**，`.gitignore` 补上签名文件和 Claude 的本机文件。
5. **GitHub 仓库改名为 `maimai-q`**；本机文件夹不改名。

**不影响的**：机厅实例服务端、网页端、QQ Bot 的部署方式和数据；已安装的各个应用；已发布的版本和 Release 附件。**会变的**：安卓的构建命令要先进入 `android/`（发布脚本、文档和记忆一起改好）；有人收藏的 `main` 分支上某个设计文档的网址会失效（有新旧路径对照表）。

**时机**：移动端会话正在主工作区修改终端、服务端和网页端（现场二维码和扫码签到）。移动文件会打断它，所以要等它把手上的一段提交、暂停之后再做。删除本机旧文件和补 `.gitignore` 与它无关，可以先做。

## 二、现状

### 2.1 根目录

根目录被跟踪的有 21 项：

| 类别 | 项目 |
| --- | --- |
| 安卓的 Gradle 根工程（6 项） | `settings.gradle.kts`、`build.gradle.kts`、`gradle.properties`、`gradlew`、`gradlew.bat`、`gradle/` |
| 安卓模块（5 项） | `app/`（本地版、现场终端、管理端）、`queue-core/`（排队核心）、`ui-common/`（共用界面）、`player-client/`（移动端数据层）、`player-app/`（移动端） |
| 其他部分（4 项） | `cloud-server/`（服务端）、`public-site/`（网页端）、`koishi-bot/`（QQ Bot）、`deploy/`（发布与部署脚本） |
| 其余（6 项） | `docs/`、`scripts/`、`output/`（只跟踪一个 PDF）、`README.md`、`LICENSE`、`.gitignore` |

不熟悉安卓开发的人很难看出前 11 项都只属于安卓。

### 2.2 各部分之间的路径

- **移动端的对照测试**跨目录：`player-client` 的 `WebParityTest` 读取 `../public-site/src/queue`；网页端的 `scripts/export-player-client-fixtures.mjs` 写入 `../../player-client/src/test/resources/`。
- **发布脚本**：`deploy/release.sh` 在根目录运行 `./gradlew`，从 `app/build/outputs/apk/` 取安装包；`deploy/release_tool.py` 读写 `app/build.gradle.kts`、`cloud-server/app.py`、`public-site/package.json` 等处的版本号；`release.sh` 还调用 `scripts/terminal_update_manifest.py`。
- **Gradle**：`app/build.gradle.kts` 有 3 处把调试包复制到“Gradle 根目录下的 `output/apk`”。
- **服务端、网页端、QQ Bot** 各自只用本目录内的路径。网页端、终端和 QQ Bot 的代码里没有指向本仓库文件的网址。

### 2.3 文档

- `docs/releases/` 有 39 个文件，只有 14 个是版本发布说明；另有 17 个计划与设计（含移动端方案、设计、文案表，发布流程、版本接口方案和本文件），8 个审查与排查记录。
- 代码注释引用这 25 个计划与审查文档共 44 处，分布在 28 个文件；其他文档引用 157 处（17 个文件）；交接记录 78 处（不改写）。
- 界面规范要求界面与定稿示意图一致，但示意图只在被忽略的 `tmp/claude-work/ui-review/` 里。代码和文档引用了其中 16 个文件（另有一张图片被示意图引用），共约 4 MB；其余约 84 MB 是过程截图。
- 交接记录 `docs/handoff/2026-11-17-project-review.md` 已有 6,414 行。
- `docs/` 根目录的 10 个规范和说明（用户手册、文案规范、界面规范、同步协议、部署说明等）被代码注释、记忆和各文档大量引用，移动收益小，保留原位。

### 2.4 没用的旧文件（被跟踪）

| 文件 | 最后修改 | 现状 |
| --- | --- | --- |
| `docs/promo/`（19 个，约 2.5 MB：宣传海报、图片、视频脚本） | 0.10.0（2026-08-11） | 画的是 1.0.0 改版以前的界面；仓库里没有任何地方引用。其中的视频脚本读版本号的写法也早已对不上 |
| `docs/images/queue-status-mobile.png` | 0.2.13（2026-07-24） | 0.2 版网页端的截图，只有 README 引用 |
| `output/pdf/maimai-Q-玩家使用手册.pdf` | 0.9.2（2026-08-08） | 手册之后改了很多，PDF 已过时；README 链接它。生成脚本 `scripts/generate_user_manual_pdf.py` 保留，需要时随时生成 |
| `docs/branding/`（logo 概念稿 v1，2 个文件） | 0.8.1（2026-08-05） | 没有任何地方引用；现在的应用图标在各模块的资源里。是否保留由维护者决定 |

已实现的 0.10–0.13 版本计划（5 个）只有路线图引用，记录了当时的设计理由，建议移到 `docs/plans/` 保留，不删。

### 2.5 本机的旧文件（不在版本库中）

| 位置 | 大小 | 现状 |
| --- | --- | --- |
| `.claude/worktrees/compassionate-borg-dbf75e` 和分支 | 571 MB | 卡顿修复会话的工作树，已并入 `main` |
| `.claude/worktrees/player-app` 和分支 `claude/player-app` | 710 MB | 移动端会话已改在 `main` 上工作，分支已并入 |
| `tmp/claude-work/ui-review` 中示意图以外的过程截图 | 约 84 MB | 示意图复制进 `docs/mockups/` 之后不再需要 |
| `tmp/claude-work/perf-2026-11-28` | 127 MB | 卡顿排查的模拟器备份、截图和脚本；结论在 `terminal-performance-2026-11.md` |
| `tmp/claude-work/review-2026-11-27`、`copy-review`、`queue-logic-audit`、`snapshots`、`round-end-button-mock.*` | 约 12 MB | 已完成的审查和过程文件 |
| `tmp/claude-work/deploy/server-1.1.0-21fb72a` | — | 机厅先行更新时的旧服务端部署包；之后已部署 `1b5ed74`，旧包不再需要 |
| `output/apk/maimai-Q-1.0.1-terminal.apk` | 42 MB | 来历不明，与 1.0.1 发布包里的安装包不同 |
| `output/player-app-design/` | 24 KB | 移动端设计初稿的预览页，已由定稿文档取代 |
| `output/test-packages/` 的构建 77 和移动端构建 1 | 约 7 MB | 已由构建 78、移动端构建 2 取代 |
| 根目录的 `build/`、`.gradle/`、`.kotlin/` | 约 104 MB | 构建缓存；安卓工程移入 `android/` 后会在新位置重新生成，旧的没用 |

保留：`tmp/claude-work` 的 `demo/`（本地演示）、`venues/`（机厅部署配置）、`mixed_eol_edit.py`（编辑换行符混用文件的工具）、最新的服务端部署包；`output/release-*`（各版本的发布包，发布脚本读取其中的构建号，`release-1.0.0` 按约定不动）；构建 78、移动端构建 2。

## 三、目标结构

```text
maimai-q/（GitHub 仓库改名后；本机文件夹仍叫 maimai-queue-terminal）
├─ android/                     安卓应用的 Gradle 工程（模块名不变）
│  ├─ app/                      本地版、现场终端、管理端
│  ├─ player-app/               移动端
│  ├─ player-client/            移动端数据层
│  ├─ ui-common/                共用界面
│  ├─ queue-core/               排队核心
│  └─ gradle/  settings.gradle.kts  build.gradle.kts  gradle.properties  gradlew  gradlew.bat
├─ cloud-server/                服务端（不动）
├─ public-site/                 网页端（不动）
├─ koishi-bot/                  QQ Bot（不动）
├─ deploy/                      发布与部署脚本（terminal_update_manifest.py 从 scripts/ 移入）
├─ scripts/                     generate_user_manual_pdf.py
├─ docs/
│  ├─ README.md                 新增：文档索引和新旧路径对照
│  ├─ releases/                 版本发布说明（14 个）
│  ├─ plans/                    版本计划、功能设计与方案、文字对照表（17 个）
│  ├─ reviews/                  审查、对照与排查记录（8 个）
│  ├─ mockups/                  定稿示意图（16 个文件和 1 张图片，约 4 MB）
│  ├─ handoff/                  交接记录（新开一份，见第五节）
│  └─ 用户手册、文案规范、界面规范、同步协议、部署说明等 10 个（不动）
├─ output/  tmp/                被忽略
└─ README.md  LICENSE  .gitignore
```

根目录被跟踪的由 21 项减为 10 项：每个部分一个文件夹，进入文件夹再构建，安卓与服务端、网页端、QQ Bot 的用法一致。

不把服务端、网页端、QQ Bot 改成短名（`server/`、`web/`、`bot/`）：用 Docker 部署服务端的人再次运行时会换用一个新的空数据卷，网页端的发布附件名和 Nginx 示例也都用 `public-site` 这个名字。这些影响不符合“不能产生较大影响”。

## 四、要改的地方

### 4.1 安卓工程移入 `android/`

- `git mv` 移动 6 个 Gradle 根文件和 5 个模块；`settings.gradle.kts` 本身不用改。
- `android/app/build.gradle.kts`：复制调试包的 3 处改为仓库根目录的 `output/apk`。
- 跨目录路径：`WebParityTest` 的 `../public-site` 改为 `../../public-site`；`export-player-client-fixtures.mjs` 的输出改为 `../../android/player-client/...`。
- `deploy/release.sh`：Gradle 在 `android/` 中运行，安装包从 `android/app/build/outputs/` 取；`deploy/release_tool.py` 中版本号文件的路径；`terminal_update_manifest.py` 移入 `deploy/` 后的调用。
- `.gitignore`：安卓构建缓存的规则改为 `android/` 下的路径。
- 文档：README、`deploy.md`、`public-beta-deployment.md`、文案规范、界面规范中的构建命令和路径。
- 记忆中的构建命令；告诉移动端会话。

### 4.2 文档

- `git mv` 25 个文档到 `docs/plans/`、`docs/reviews/`，单独一次提交，git 能识别为改名，`git log --follow` 可查历史。
- 代码注释 44 处（28 个文件，只改注释）、文档 157 处的路径；交接记录不改写，在新的一节列出新旧路径对照。
- 示意图复制到 `docs/mockups/`，文档和代码中指向它们的引用改过去。仓库是公开的：复制前逐个打开确认只有演示数据（初步检索只见演示用 QQ `12345678` 和六位演示玩家编号）。
- 新增 `docs/README.md`：各子目录的用途、文档索引、新旧路径对照。

### 4.3 删除

- 被跟踪的：第 2.4 节前三项；logo 概念稿按维护者决定。README 中对截图和 PDF 的链接一并去掉。
- 本机的：第 2.5 节各项，移到废纸篓（`git worktree remove` 删除工作树登记，`git branch -d` 删除已并入的分支）。

### 4.4 README 和 `.gitignore`

- README 重写：项目由哪些部分组成、各自在哪个文件夹、怎样构建和测试、文档索引；去掉“当前版本仍处于 `0.x` 阶段”等过时内容。
- `.gitignore` 补上 `*.p12`、`*.pfx`、`release-signing.properties`、`management-token.txt`（签名文件夹里实际有的文件名），以及 `/.claude/launch.json`、`/.claude/settings.local.json`、`/.claude/worktrees/`（现在只在本机的 `.git/info/exclude` 里排除工作树）。

## 五、交接记录

现在的交接记录写到 7.18x 为止不再续写，从 1.1.0 起新开一份（例如 `docs/handoff/2026-12-handoff.md`），开头写清前情和旧文件的位置。两个会话都在写交接，新文件的名称和编号要同时告诉移动端会话。

## 六、GitHub 仓库改名

- 改为 `maimai-q`，与应用名、安装包文件名前缀、QQ Bot 插件名和签名文件夹一致。GitHub 会把旧地址自动跳转到新地址，`git fetch`、`git push` 照常；标签、Release 和附件全部保留。之后不能再在这个账户下新建同名的 `maimai-queue-terminal` 仓库，否则跳转失效。
- 要改的：README 和 `public-beta-deployment.md` 中的仓库地址；本机 `git remote set-url`。
- 本机文件夹不改名：Claude 的记忆、会话记录、`cloud-server/.venv` 和签名文件夹的说明都写着现在的路径，改名的影响大于收益。
- 改名是对外的操作，执行前再确认一次。

## 七、实施顺序

先决条件：移动端会话把手上的改动提交并暂停；工作区干净；演示服务和模拟器不在用。

1. 补 `.gitignore`；把本机旧文件移到废纸篓（这一步与移动端会话无关，可以先做）。
2. 文档：纯移动一次提交；改引用、加索引一次提交；复制示意图一次提交。
3. 删除被跟踪的旧文件，一次提交。
4. 安卓工程：纯移动一次提交；改构建配置、发布脚本和文档一次提交。
5. README 重写；新开交接记录。
6. 全部测试和构建（第八节）。
7. 更新记忆，告诉移动端会话新的路径和命令。
8. GitHub 仓库改名（再确认一次后执行）。

每一步单独提交，任何一步之后都可以停下；推送之前可以直接放弃，推送之后用 `git revert` 撤销。整理期间不发布。

## 八、整理后的检查

- 排队核心、三个应用、共用界面、移动端数据层、移动端应用的测试（在 `android/` 中运行），服务端、QQ Bot 测试，网页端构建，对照数据检查（`export-player-client-fixtures.mjs --check`）。
- 构建四个安装包（本地版、现场终端、管理端、移动端），确认调试包仍出现在仓库根目录的 `output/apk/`。
- `deploy/release.sh` 的检查部分能找到各处版本号。
- 检索残留的旧路径（交接记录和对照表以外应当没有结果）。
- `git status --ignored`：没有构建缓存变成未跟踪文件。
- 仓库改名后：打开旧地址和一个旧 Release 附件，确认跳转；`git fetch` 正常。

## 九、需要维护者决定的事

1. 按第三节的目标结构整理（安卓工程收进 `android/`，文档分类）。
2. 删除第 2.4 节的旧文件；logo 概念稿删不删。
3. 第 2.5 节的本机旧文件移到废纸篓。
4. 定稿示意图进入公开的版本库（`docs/mockups/`）。
5. 交接记录从 1.1.0 起新开一份。
6. GitHub 仓库改名为 `maimai-q`。

## 十、顺带发现（与目录无关，未处理）

- 发布脚本还不会打包移动端：`release.sh` 只构建本地版、现场终端、管理端三个安装包，`terminal-update.json` 也只有终端。1.1.0 发布前要加上移动端（构建、签名、核对、放进发布包和 Release，以及机厅服务端上的移动端安装包和更新清单）。
