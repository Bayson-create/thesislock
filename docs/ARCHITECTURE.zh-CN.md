# 架构

[English](ARCHITECTURE.md)

```mermaid
flowchart LR
  web[React 客户端] -->|127.0.0.1 上的 HTTP| api
  cli --> core
  cli -->|serve| api
  api --> service
  subgraph app
    service --> store[(SQLite)]
    service --> archive
    service -.->|用户触发| crossref
    service -.->|用户触发| model
  end
  service --> core
```

| 层 | 内容 | 可以导入 |
|---|---|---|
| `core` | `lock`、`anchor`、`rules`、`rubric`、`bib`，全是纯函数，没有输入输出 | 只有 `core` 自己 |
| `app` | 用例、SQLite、zip、Crossref、模型 | `core` |
| `api`、`cli` | 校验、响应头、输出格式 | `app`、`core` |

`tests/test_core.py` 会解析导入语句，哪一层向外伸手，测试就失败。

## 一条改写的路径

1. 客户端把选区的位置和它看到的文件版本一起发来。
2. 版本已经过时，服务就拒绝；否则保存原文、改写和位置。
3. `core.lock.compare` 给出判定，并列出每个事实及其位置。客户端据此把两边画成对齐的列。
4. 接受时，服务再跑一次 `compare`。被拦下的改写，无论客户端发什么都不会通过；意思可能变了的，必须带 `confirm: true`。
5. `core.anchor.locate` 定位原文。文件之后若有改动，原文必须恰好出现一次；找不到或有歧义就拒绝，绝不猜。
6. 新正文、新版本和建议的状态在同一个事务里写入。

模型给的改写和手工粘贴的走同一条路。模型只能提议。

## 锁

`protected_tokens` 按固定顺序扫描：公式、插图、链接、引用、交叉引用、日期、时刻、数字、数词。每一步识别到的内容会被抹成空白，所以 `[@smith2020]` 里的 `2020` 不会再算成数字。数值会先归一：`1,240` 等于 `1240`，`5 ms to 10 ms` 等于 `5–10 ms`，`百分之十五` 等于 `15%`。

两边按多重集合比较，所以允许调整语序。如果数字或引用的先后变了，判定为“需确认”，因为“甲用 5 秒、乙用 9 秒”可能已经反了过来。

`meaning_risks` 统计否定词，并比较语气、因果、范围、上下界、变化方向和名称的类别。

## 数据

`projects` → `files` → `versions` 和 `suggestions`，级联删除。文件保存当前正文和版本号，每次写入都在 `versions` 里加一行；恢复也是新版本，历史不会被改写。

Python 按码点计数，JavaScript 按 UTF-16 单元计数，由客户端在边界处换算（`web/src/text.ts`）。

## 文案

终端和页面共用 `messages.json`。页面文案在 `web/src/i18n.ts`，中文词典的类型来自英文词典的键，缺一个键就无法构建。
