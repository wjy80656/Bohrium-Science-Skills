# Bohrium Science Skills | 科研工作流工具集

从检索结果到阅读清单，每个决定都应当能回到原文复核。

## [Screen Ledger 2.0 · 文献筛选与智能排序](01-literature-retrieval/01-screen-ledger/)

为什么一篇题名很贴切的论文没有入选？哪篇研究被检索式漏掉了？如果取消一项偏好，前两名会变吗？

Screen Ledger 用研究条件判断资格，用证据充分程度解释排序。每条导出保留独立标识，重复项回指同一作品。脚本交叉核对候选快照、原始清单与判定表，再逐项撤去偏好，定位对首屏影响最大的条件。

[使用说明与方法](01-literature-retrieval/01-screen-ledger/SUBMISSION.md) · [Agent 操作指南](01-literature-retrieval/01-screen-ledger/SKILL.md) · [输入示例](01-literature-retrieval/01-screen-ledger/example/)

### Quick start

Run from the repository root with Python 3.9+ (standard library only). On Windows, use `python` instead of `python3`.

```sh
cd 01-literature-retrieval/01-screen-ledger
python3 -B scripts/audit.py example/snapshot.json example/plan.json audit.json --table review.md
```

| 结果文件 | 用途 |
| --- | --- |
| `review.md` | 按阅读顺序查看决定、证据和下一步检查 |
| `audit.json` | 复算检索覆盖、去重、评分、平局和偏好敏感性 |

**输出示例**：五条记录中，A 和 C 优先阅读，D 需要补查，B 是不符合设计要求的综述，Z 是 A 的重复导出。C 没有出现查询词 dust，却用 particulate deposits 回答了同一个问题。

The example separates query matches from eligibility. The review table explains each decision, while the audit report records missed papers, duplicate links and changes to the top-k list when one preference is removed.
