# 文档索引

## 规范与说明（`docs/` 根目录）

| 文档 | 内容 |
| --- | --- |
| [user-manual.md](user-manual.md) | 玩家使用手册 |
| [update.md](update.md) | 更新日志（各版本给玩家和机厅看的改动说明） |
| [roadmap.md](roadmap.md) | 版本路线和未完成的工作 |
| [deploy.md](deploy.md) | 发布与部署：维护者发布版本，各机厅部署到自己的服务器 |
| [public-beta-deployment.md](public-beta-deployment.md) | 公开测试版自建部署方案 |
| [cloud-queue-sync.md](cloud-queue-sync.md) | 终端、服务端、网页端、移动端和 QQ Bot 之间的同步协议 |
| [copywriting-guide.md](copywriting-guide.md) | 文案规范：用词、写法和各处句子 |
| [ui-guide.md](ui-guide.md) | 界面规范：字号、颜色、按钮、弹窗和各页面的样式 |
| [automatic-machine-arrangement.md](automatic-machine-arrangement.md) | 自动在两台机台之间安排登记的机制说明 |
| [development-log.md](development-log.md) | 开发与交付记录 |

## 子文件夹

| 文件夹 | 内容 |
| --- | --- |
| [releases/](releases/) | 版本发布说明（0.10.1 至 1.0.1，之后的版本写在 [update.md](update.md)） |
| [plans/](plans/) | 版本开发计划、功能设计与方案、文字对照表 |
| [reviews/](reviews/) | 审查、对照与排查记录 |
| [mockups/](mockups/) | 定稿示意图。界面按这些示意图实现，用浏览器打开 `.html` 文件即可查看 |
| [handoff/](handoff/) | 交接记录：每一步做了什么、为什么。1.1.0 起写在 [2026-11-30-handoff.md](handoff/2026-11-30-handoff.md)，之前的在 [2026-11-17-project-review.md](handoff/2026-11-17-project-review.md)；维护者在审查中关注的问题见 [2026-11-28-review-focus.md](handoff/2026-11-28-review-focus.md) |
| [branding/](branding/) | logo 原稿。各处的 logo 都由 [make_logo.py](branding/make_logo.py) 生成，要改只改它；`maimai-q-logo-concept-v1` 是 1.1.0 及以前的旧稿，不再使用 |

### plans/

| 文档 | 内容 |
| --- | --- |
| [player-app-plan.md](plans/player-app-plan.md)、[player-app-design.md](plans/player-app-design.md)、[player-app-copy.md](plans/player-app-copy.md) | 移动端：设计方案、详细设计、新写和改写的句子 |
| [release-pipeline-plan.md](plans/release-pipeline-plan.md) | 发布与部署流程 |
| [version-api-plan.md](plans/version-api-plan.md) | 统一的版本接口与版本显示 |
| [repo-layout-plan.md](plans/repo-layout-plan.md) | 仓库整理方案 |
| [dual-machine-queue-plan.md](plans/dual-machine-queue-plan.md)、[dual-machine-queue-copy.md](plans/dual-machine-queue-copy.md) | 自动在两台机台之间安排登记：开发计划和文字对照表 |
| [wait-estimate-2026-11.md](plans/wait-estimate-2026-11.md) | 等待时间估算的算法 |
| [solo-pass-plan-2026-11.md](plans/solo-pass-plan-2026-11.md)、[fixed-pair-pass-plan-2026-11.md](plans/fixed-pair-pass-plan-2026-11.md) | 单人游玩、固定组合允许后方的登记越过 |
| [ui-redesign-2026-11.md](plans/ui-redesign-2026-11.md) | 现场终端界面重新设计 |
| [test-sync-plan-2026-12.md](plans/test-sync-plan-2026-12.md) | 测试同步改版（随 1.1.3 发布，服务端和网页端已部署） |
| [notifications-plan-2026-11.md](plans/notifications-plan-2026-11.md) | 排队通知改版：四类、默认值、文字和兼容（已实现，1.1.1） |
| [recommended-order-2026-11.md](plans/recommended-order-2026-11.md)、[settings-sync-plan-2026-11.md](plans/settings-sync-plan-2026-11.md) | 推荐排序的新算法、设置保存到服务端（已实现，1.1.1） |
| [0.10.0-plan.md](plans/0.10.0-plan.md)、[0.10.1-plan.md](plans/0.10.1-plan.md)、[0.11.0-plan.md](plans/0.11.0-plan.md)、[0.12.0-plan.md](plans/0.12.0-plan.md)、[0.13.0-management-app-plan.md](plans/0.13.0-management-app-plan.md) | 0.10 至 0.13 各版本的开发计划 |

### reviews/

| 文档 | 内容 |
| --- | --- |
| [usability-review-2026-11.md](reviews/usability-review-2026-11.md) | 使用细节：维护者的要求和发现的问题 |
| [copy-review-2026-11.md](reviews/copy-review-2026-11.md)、[copy-fixes-2026-11-28.md](reviews/copy-fixes-2026-11-28.md) | 文案审查与修改对照 |
| [type-radius-review-2026-11.md](reviews/type-radius-review-2026-11.md) | 字号与圆角对照 |
| [review-2026-11-27.md](reviews/review-2026-11-27.md) | 1.0.0 发布前的整体审查 |
| [website-review-2026-11.md](reviews/website-review-2026-11.md)、[web-terminal-alignment-2026-11.md](reviews/web-terminal-alignment-2026-11.md) | 网页端审查、网页端与终端的功能对照 |
| [web-current-2026-12.html](reviews/web-current-2026-12.html) | 网页端现状（1.1.5）：各页截图和问题，重画前的盘点 |
| [terminal-performance-2026-11.md](reviews/terminal-performance-2026-11.md) | 现场终端卡顿排查 |

## 2026-11-30 仓库整理：新旧路径对照

GitHub 不会为移动的文件提供跳转。下面是这次整理移动或删除的文件；整理前的地址仍可在提交历史中打开。

| 原路径 | 现在 |
| --- | --- |
| `docs/releases/` 中的计划与设计（上表 plans/ 中的 17 个） | `docs/plans/` 下同名 |
| `docs/releases/` 中的审查与排查（上表 reviews/ 中的 8 个） | `docs/reviews/` 下同名 |
| `tmp/claude-work/ui-review/` 中被引用的示意图（不在版本库中） | `docs/mockups/` 下同名 |
| `settings.gradle.kts`、`build.gradle.kts`、`gradle.properties`、`gradlew`、`gradlew.bat`、`gradle/` | `android/` 下同名 |
| `app/`、`queue-core/`、`ui-common/`、`player-client/`、`player-app/` | `android/` 下同名 |
| `scripts/terminal_update_manifest.py` | `deploy/terminal_update_manifest.py` |
| `docs/promo/`（宣传海报、图片和视频脚本，0.10 时期的界面） | 已删除 |
| `docs/images/queue-status-mobile.png`（0.2 版网页端截图） | 已删除 |
| `output/pdf/maimai-Q-玩家使用手册.pdf`（0.9.2 时生成，已过时） | 已删除；需要时用 `python3 scripts/generate_user_manual_pdf.py` 生成 |

交接记录、开发记录和各版本发布说明里写的是当时的路径，没有改写。
