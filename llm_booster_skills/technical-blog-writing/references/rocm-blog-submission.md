# ROCm blog 投稿

以后发 **ROCm blog** 都走这个流程。仓库是 [AMD-ROCm-Internal/rocm-blogs](https://github.com/AMD-ROCm-Internal/rocm-blogs)，默认分支 `develop`。

外部博客不走这个流程。vLLM、SGLang、PyTorch Blog，以及其它不进 `rocm-blogs` 的稿子，按对方自己的投稿方式处理。

公开仓库 `ROCm/rocm-blogs` 和已归档的 `ROCm/rocm-blogs-internal` 都不是内部投稿地址。

流程说明在 Confluence [GitHub Blog Creation and Editing](https://amd.atlassian.net/wiki/spaces/DCGPUPM/pages/788890399)。

## 不要手开 PR

手开的 PR 会被编辑打回。入口是 GitHub issue：

- 模板：`.github/ISSUE_TEMPLATE/blog-create.yml`（Create a new blog post）
- 标签：`Blog Creation`
- 标题前缀：`[New Post] `

工作流 `.github/workflows/blog-pr.yml` 在 issue 被 opened 或 edited、且带 `Blog Creation` 时，在 self-hosted runner `[self-hosted, cgy-magikarp]` 上跑 `scripts/create_blog_post.py`，生成骨架 PR。

runner 排队时不要再手开一个 PR。卡住了问 Amy Wiebe（`awiebe_amdeng`）或 Adam Chan（`adchan_amdeng`）。发 Teams 之前要用户确认。

已经手开的 PR：关掉，改开 issue。PR 494 就是这样关掉的，正确提交是 [issue 501](https://github.com/AMD-ROCm-Internal/rocm-blogs/issues/501)。

## 账号

这个 org 要 EMU 账号。在 Hattie 的机器上用 `hatwu_amdeng`，它的 gh 配置放在单独的目录里，用 `GH_CONFIG_DIR` 指定（当前机器是 `~/.config/gh-hatwu`；换机器时先用 `ls` 确认实际路径）。`wuhuikx` 和 `XiaobingSuper` 看不到这个 org。

- 不要改全局 `gh` 登录，不要改 git config。
- 推代码用 `git -c credential.helper='!gh auth git-credential'`，并带上这个 `GH_CONFIG_DIR`。
- 仓库很大。sparse clone：`GH_CONFIG_DIR=~/.config/gh-hatwu gh repo clone AMD-ROCm-Internal/rocm-blogs -- --depth 1 --filter=blob:none --sparse --branch develop`

## 开 issue

`gh issue create` 的正文必须保留下面这些 `###` 标题，拼写与模板 label 一致。工作流用 awk 按 `###` 切字段。不要用 gh-prose 改写这份正文。

所有字段必填。Description 最多 150 字符。标题和 Description 不要单引号（wiki 要求）。File Path Name 用小写和连字符，不要空格、单引号或其它特殊字符。Jira 没有票就写 `N/A`。

File Path Name：最多 3 个词。脚本先取前 30 个字符，去掉 `!@#$%^&*?/|<>:"\'`，再只留前 3 段。提交前在 `develop` 上确认这个目录还不存在。

Category 会变成目录名：

- `Software tools & optimizations` → `blogs/software-tools-optimization/`
- `Applications & models` → `blogs/artificial-intelligence/`
- `Ecosystems and Partners` → `blogs/ecosystems-and-partners/`

下拉框的值必须用模板里的原文。

```markdown
### File Path Name

word1-word2-word3

### Author

Name One, Name Two

### Tags

AI/ML, LLM

### Category

Software tools & optimizations

### Market Vertical

AI, Developers

### Audience

who the post is for

### Key Value Proposition

one sentence, no apostrophes

### Description

portal summary, 150 characters max, no apostrophes

### Keywords

keyword one, keyword two

### AMD Technical Blog Type

Tools, Features, and Optimizations

### AMD Hardware Deployment Platforms

Instinct GPUs

### AMD Applications

AI Inference

### AMD Software Deployment Platforms

ROCm Software

### AMD Blog Topic Categories

Enterprise & Data Center Trends

### Jira Ticket

N/A
```

issue 被拒时，改这份 issue。编辑会再次触发工作流。不要另开 PR。

## 骨架 PR 出来之后

把正文填进机器人开的那个 PR。不要再开第二个 PR。

- 保留生成的 YAML front matter。把 `thumbnail: ''` 改成封面图。
- 用文章替换占位的引言和 `## Body`。保留 `## Summary`，放在 References 前面。Summary 是编辑的硬性要求：读者学到了什么、主要结论。数字只抄文章里已有的测量，不新编。
- 保留 `## Disclaimers`。
- 拷入 `images/` 和 `data/`。删掉 `images/README.md`（内容是 `delete me before publishing blog`）。
- 生僻词补进 `.wordlist.txt`。
- 不要为了配图去改 `blogs/conf.py`，除非这次生成的 PR 确实缺构建钩子。

文章开头是一段没有标题的引言，主动语态。文章正文不写进 issue。
