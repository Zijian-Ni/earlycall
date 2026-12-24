# earlycall

**胜负已定的评测，别再烧钱跑了。**

[English](README.md) | 简体中文 | [在线演示](https://zijian-ni.github.io/earlycall/)

选举夜的计票台不会等到最后一张票，但也不会瞎猜。earlycall 把这套做法用在模型、提示词和 Agent 的 A/B 评测上：盯着结果一题题出来，等剩下的题基本不可能翻盘时，就宣布赢家。

![SWE-bench Verified 上的两份提交，500 题跑到第 181 题就能宣布](docs/assets/race.zh.png)

色带是最终分差还可能落在的范围。整条离开零线，就可以停了。

- **有保证。** 不管你看多少次，叫错赢家的概率始终不超过 5%（可以自己设）。每跑一题看一眼 `p < 0.05` 做不到这点：在我们的模拟里，两个*完全相同*的系统有 23% 的概率被看出「赢家」，earlycall 是 2.9%。
- **不用改现有评测。** 把它指向一个正在写入的结果文件就行。没有 SDK，不用重写，没有依赖。
- **分不出来就直说。** 两边只差两题时，它会告诉你「还没定」，接着跑。

## 安装

```bash
pip install git+https://github.com/Zijian-Ni/earlycall
```

需要 Python 3.10 以上，只用标准库。

## 用法

### 盯一个正在跑的评测

你的评测程序每跑完一题追加一行：

```json
{"task": "django-11099", "arm": "old", "score": 1}
{"task": "django-11099", "arm": "new", "score": 0}
```

```console
$ earlycall watch results.jsonl --n 500 --order order.txt --exec "pkill -f my-eval"
181/500 tasks   old ahead by 8.8 points so far
final margin will land between +0.2 and +18.2 points (old minus new)
-18.2 ────────────────────┼████████████████████ +18.2
CALLED  old beats new. 319 of 500 tasks not needed.
```

`order.txt` 是题目的启动顺序，必须是随机的：`earlycall shuffle tasks.txt > order.txt`。[为什么这很重要](#唯一的规矩)。

### 让它来启动任务

```bash
earlycall run --tasks tasks.txt --jobs 8 \
  --arm small="./solve.sh small {task}" \
  --arm medium="./solve.sh medium {task}" \
  --arm large="./solve.sh large {task}"
```

什么命令都行。退出码 0 算做对；用 `--score last-line` 的话，最后一行打印 0 到 1 的得分。谁被明确击败就立刻淘汰，没有意义的任务会被终止，中断后重跑会从日志接着来。

### 比较两份跑完的结果

```console
$ earlycall compare trae.json sonar.json --n 500
500 paired tasks
  trae    78.8%   only it solved 31
  sonar   79.2%   only it solved 33
  difference +0.4 points, 95% interval -2.7 to +3.5, p = 0.9
These 500 tasks do not separate them. If the true gap is 0.4 points, about 62,789 tasks would.
```

放进 CI 时，`--gate` 只在第二份明确变差时才让构建失败，`--format markdown` 可以直接贴进 PR。

### 花钱之前先算算

```console
$ earlycall plan --gap 3 --n 500 --cost 0.8
```

它会告诉你：想看出 3 分的差距要多少题，提前叫停平均能省多少。

### 在 Python 里用

```python
from earlycall import Race

race = Race(n=500)
for task in shuffled_tasks:
    verdict = race.update(run(old, task), run(new, task))
    if verdict.decided:
        break
```

两个以上的系统用 `Field(["a", "b", "c"], n=500)`。

## 能读什么

Inspect 日志（`.json` 和 `.eval`）、promptfoo 输出、SWE-bench 报告，以及任何带题号和得分的 JSONL、JSON、CSV。zstd 压缩的 `.eval` 需要 Python 3.14，或者先用 `inspect log dump` 转成 JSON。

## 真实数据上能省多少

我们用 [SWE-bench Verified](https://github.com/SWE-bench/experiments) 官方公开的逐题结果，把前 50 名两两回放，共 4,816 场，题目顺序随机。

| 最终差距 | 需要跑几题（中位数，共 500） | 平均节省 |
| --- | ---: | ---: |
| 1 到 4 题 | 498 | 1% |
| 5 到 9 题 | 489 | 4% |
| 10 到 19 题 | 429 | 20% |
| 20 到 39 题 | 266 | 49% |
| 40 题以上 | 123 | 73% |
| **全部** | **301** | **40%** |

4,816 场里叫错 1 场。同样这些比赛，如果一看到 `p < 0.05` 就停，会叫错 25 场。

同一份数据还说明了另一件事：前 40 名里，**39 对相邻名次没有一对分得出高下**（精确 McNemar 检验，5% 水平），第 1 名和第 2 到第 8 名也分不出来。相邻名次本来就接近，这不是基准的毛病，只是说明别把「高一名」当成「更强」。[看每份提交的名次范围](https://zijian-ni.github.io/earlycall/#ranks-h)。

复现：`python studies/swebench/replay.py`、`python studies/aa_test.py`。

## 唯一的规矩

**题目必须随机排序，并且按启动顺序计数。**

并行跑的时候，快的题先出结果，而快的题往往更简单。如果某个系统恰好擅长简单题，按完成顺序计数就会让它白捡一个早赢。`earlycall run` 会自动处理，`watch` 需要传 `--order`。

另外两点：

- 默认回答的是「谁赢下*这* n 题」。想问「同类题目上谁更强」，用 `--target population`，需要的证据更多，决定要不要上线时应该问这个。
- `compare` 只用于跑完的结果。对着一个还在增长的文件反复跑它，就又回到了偷看的老问题。

数学推导、前提假设、验证方式和相关工作见 [METHOD.md](METHOD.md)（英文）。

## 许可

MIT。SWE-bench 的结果归其作者所有，本仓库只保存每份提交做对了哪些题。这是独立项目，与 SWE-bench 及榜上团队没有关联。
