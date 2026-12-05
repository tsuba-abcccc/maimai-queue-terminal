# 项目网站（maimaiq.abcccc.top）

面向玩家的新功能介绍，以及面向机厅的项目介绍。纯静态页面，不需要安装依赖：

```bash
node project-site/build.mjs
```

输出在 `project-site/dist/`（不进入版本库）。

- `content/posts/`：新功能介绍，一篇一个文件，文件名是“版本-英文短名”。开头写 `title`、`version`、`date`、`summary`、`cover`。正文每行一段，另有四种块，都以 `:::` 结束：
  - `:::figure phone|wide|card [two|one]`：图，一行一张，`![说明](图片名)`，可加 `{w=470}`（宽）或 `{ring=左,上,宽,高}`（蓝框，百分比）；
  - `:::rule`：一行一条的规则；
  - `:::timeline`：一行 `时间 | 标题 | 说明 | 颜色`；
  - `:::queue`：一行 `标题 | A ; B + C`，画出每一轮。
- 开头写 `pinned: 1`、`pinned: 2` 的文章置顶在新功能页的“重点功能”，不再出现在版本分组里；没有置顶的文章时不显示“重点功能”。目前没有置顶的文章（2026-12-05 起）；首页仍单独介绍单人游玩时允许越过和两台机台之间的安排。
- 开头的 `cover` 是 `covers.mjs` 里的头图名，一篇一张，只画这一篇讲的那一件事（331 × 190）。
- `content/guide/`：写给玩家的使用指南，一章一个文件，文件名是“序号-英文短名”；章节的分组和先后在 `build.mjs` 的 `PARTS`。除了上面四种块，还可以用 `## 小标题` 和：
  - `:::steps`：一行一步，`标题 | 说明`；
  - `:::rows`：一行一条，`名称 | 说明`；
  - `:::states`、`:::tiles`、`:::icons`：位置、登记、圆形按钮的图例；
  - `:::tip`：浅蓝底的提醒；
  - 正文里 `[文字](guide:短名)` 链接到另一章。
  指南写的是最新正式版的功能，发新版本时要跟着改。
- `drawings.mjs`：全部画面都是按产品的尺寸、颜色和图标绘制的矢量图，不放截图；文章里写 `![说明](图名)`，图名就是这里的名字。产品改了画面，这里也要改。
- `assets/og.png`：分享链接时显示的图，由 `t-home` 生成。
- `content/releases.json`：各版本写给玩家和机厅的改动、下载文件。
- 每篇介绍另生成一份纯文字 `news/<文件名>/text.txt`，可以单独发布。
- 还没有发布的版本写在 `content/next/`（文章、指南的整章替换、`releases.json` 的新条目）和 `drawings-next.mjs`，`node project-site/build.mjs --next` 输出到 `dist-next/` 供预览，平时的构建不含它们。发布后把这些内容移到正式位置，改好日期，并把 `RENAMED` 里的改名落到原文。
- 样式取自产品（`QueueUiTokens.kt`、`docs/ui-guide.md`）。
- 新文章放进 `content/posts/` 后排在最前；要指定位置时改 `build.mjs` 里的 `order`。
