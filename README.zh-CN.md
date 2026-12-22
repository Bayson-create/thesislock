# ThesisLock

**AI 可以改你的句子，不能改你的事实。**

[English](README.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/editor-zh-dark.png">
  <img alt="改写把 0.3 °C 变成了 0.2 °C。ThesisLock 把两个数值放在同一列，并且不提供接受按钮。" src="docs/assets/editor-zh-light.png">
</picture>

```bash
pip install thesislock
thesislock serve --demo
# 打开 http://127.0.0.1:8765
```

不用注册，不用密钥。演示论文是虚构的，也不会保存任何内容。

## 它做什么

你让 AI 润色一句话。句子更顺了，`0.3 °C` 却变成了 `0.2 °C`。

ThesisLock 在改写进入正文之前，先把它和原文逐项对照：

| 判定 | 含义 | 能否接受 |
|---|---|---|
| **事实未变** | 识别到的数字、单位、引用、公式、交叉引用、链接和插图都还在 | 一键接受 |
| **核对意思** | 事实都在，但否定、语气强弱、因果、范围、上下界、变化方向、名称或顺序变了 | 你确认后才行 |
| **事实被改** | 有事实丢失、新增或变化 | 不能接受 |

判定由确定性代码完成，不靠另一个模型。点接受时，服务器会再查一遍。

- **配合任何 AI。** 复制提示词，粘贴回答。也可以接 OpenAI 兼容接口，包括本地模型。
- **支持 Markdown、LaTeX 和 BibTeX**，中英文都行，整篇用 zip 导入导出。
- **26 条写作规则**，管引用、结构和文风。许多能自动修复，每次修复也必须通过同一把锁。
- **每次保存都是一个版本**，可以对比和恢复。遇到冲突不会悄悄覆盖。
- **到 Crossref 查 DOI**：只在你点按钮时联网，只接受标题与年份完全一致的结果。
- **清单会承认自己判断不了什么**，不打分。

## 命令行与持续集成

```bash
thesislock guard before.md after.md     # 事实被改时退出码为 1
thesislock check thesis/ --lang zh      # 还可用 --format json 或 sarif
```

```yaml
- uses: Bayson-create/thesislock@v0.1.0
  with:
    path: thesis
```

## 这把锁有多可靠？

在 [`evals/`](evals/README.md) 的 105 对标注句子上测得：

| 数据 | 对数 | 查出的改动 | 误报的无害改写 | 直接拦下的事实改动 |
|---|---|---|---|---|
| 开发集 | 46 | 30 / 30 | 0 / 16 | 18 / 18 |
| 留出集 | 59 | 38 / 39 | 0 / 20 | 21 / 24 |

请谨慎看待这些数字。数据量小，而且句子和锁出自同一作者（为本项目编程的 AI 助手）。句子在锁写成之前就已提交，留出集没有用来调参。换成独立数据，结果很可能更低。

已知漏判：主语和宾语对调（“甲胜过乙”变成“乙胜过甲”），而又没有名称或数字能看出来。

## 它不做什么

- 这是 0.1 版，请自己留备份。
- 不编译 PDF，没有多人实时协作。
- 它不知道事实是真是假，只知道改写有没有动过它。
- 没有登录功能，请只在自己的电脑上用。

## 接入自己的模型

```bash
export THESISLOCK_MODEL=你的模型
export THESISLOCK_BASE_URL=http://127.0.0.1:11434/v1   # 默认 https://api.openai.com/v1
export THESISLOCK_API_KEY=...                          # 接口需要时才填
thesislock serve
```

密钥只从环境变量读取，不保存、不显示、不写日志。选中的段落和前后各 800 个字符会发给该接口；审阅会发送当前文件，最多约 48,000 个字符。

内容保存在 `~/.thesislock/thesislock.db`，可用 `THESISLOCK_HOME` 换位置。

## 从源码运行

需要 Python 3.10 以上和 Node 22 以上。

```bash
git clone https://github.com/Bayson-create/thesislock && cd thesislock
(cd web && npm ci && npm run build)
pip install -e ".[dev]"
pytest
```

[架构](docs/ARCHITECTURE.zh-CN.md) · [设计决定](docs/DECISIONS.md) · [威胁模型](docs/THREAT_MODEL.md) · [参与贡献](CONTRIBUTING.md) · [更新记录](CHANGELOG.md)

采用 MIT 许可证。随附的字体和库保留各自的许可证。
