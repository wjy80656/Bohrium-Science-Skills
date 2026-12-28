# Bohrium Science Skills | 科研工作流工具集

能从一批论文中筛出直接证据，也能回答「为什么这篇没进前两名？」这里收录可由 Agent 调用的科研技能，以及可独立运行的复核脚本。

A collection of research skills with runnable, offline checks. Each skill includes its instructions, source code and a small example.

## 文献检索 · Literature retrieval

| 作品 | 用途 | 使用说明 |
| --- | --- | --- |
| [Screen Ledger](01-literature-retrieval/01-screen-ledger/) | 逐条核对有限文献快照，区分检索命中、证据相关性、重复记录与阅读优先级 | [Agent 指令](01-literature-retrieval/01-screen-ledger/SKILL.md) · [示例与判读方法](01-literature-retrieval/01-screen-ledger/SUBMISSION.md) |

## 本地运行 · Quick start

在仓库根目录执行。需要 Python 3.9 或更新版本，仅使用标准库。Windows 可将 `python3` 换成 `python`。

```sh
cd 01-literature-retrieval/01-screen-ledger
python3 -B scripts/replay.py example/snapshot.json hits.json
python3 -B scripts/ledger.py example/plan.json ledger.json
```

The synthetic demo has five input rows. The query retrieves A, B, D and Z. After evidence screening, A and C are the top two, D needs review, B is excluded and Z is a duplicate of A.

示例中的五条记录均为虚构。C 因同义表述而漏检，B 的标题虽命中却缺少原始实验。`hits.json` 记录关键词匹配，`ledger.json` 记录判定依据与排序。脚本核对已编码的证据判断，不代替阅读原文，也不访问在线数据库。