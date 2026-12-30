# Miyu #124 · LL-3 验收

2026-12-30，AI 在 Arch Linux 上运行 Miyu 核心和 CLI，Rust 1.97、Python 3.14.10，使用独立临时数据目录。没有真人多日验收。对照的是同一份 LL-3 程序的四种预设。改动前后的时间线另测。二进制 SHA-256 见 [regression.txt](regression.txt) 第一行。

**这次数据支持先精简预设。** 仓库任务中，自动组和精简组都通过 16/16，用了相同的 37 次模型请求。自动组多用 19,586 个 token，估费高约 90%。不同组命中缓存的比例有差别，不能把费用差都归给工具入口。实验无法证明在日常工作中能省钱。

## 两组 Chat Completions 对照

使用配置名为 `deepseek-flash` 的真实端点。每组、每个背景长度、每次重复都新起核心和会话，组的顺序按重复编号轮换。每段会话按固定顺序做任务，后续用 `ask -c`。短组直接开始，长组先发一轮约三万 token 的背景。背景准备的开销在 [summary.txt](summary.txt) 的 setup 单列，incl_setup 给出包含准备的总数。下表取 all，包含后续每次请求、重试和失败，含每次重发的历史。全表 112 次任务、273 次模型请求，另有 20 次背景准备。每个请求都有 usage，缓存写入全为 0。

| 任务与模式 | 通过 | 请求 | 查询（多件） | 工具错误 | 未缓存 | 缓存读 | 输出 | 合计 token | 估算 USD | 每成功任务 USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 仓库 full | 15/16 | 39 | 0 | 0 | 14,631 | 717,184 | 3,175 | 734,990 | 0.006251202 | 0.000416747 |
| 仓库 preset | 16/16 | 37 | 0 | 1 | 12,199 | 591,360 | 3,480 | 607,039 | 0.005691930 | 0.000355746 |
| 仓库 manual | 16/16 | 49 | 4（3） | 12 | 19,648 | 742,912 | 7,272 | 769,832 | 0.009539136 | 0.000596196 |
| 仓库 auto | 16/16 | 37 | 0 | 1 | 43,104 | 579,200 | 4,321 | 626,625 | 0.010795800 | 0.000674737 |
| 统计 full | 12/12 | 24 | 0 | 0 | 4,783 | 523,520 | 2,101 | 530,404 | 0.003548610 | 0.000295717 |
| 统计 preset | 12/12 | 24 | 0 | 0 | 4,709 | 374,528 | 2,077 | 381,314 | 0.003076134 | 0.000256344 |
| 统计 manual | 12/12 | 31 | 2（0） | 5 | 23,063 | 507,520 | 3,244 | 533,827 | 0.006928410 | 0.000577367 |
| 统计 auto | 12/12 | 32 | 3（3） | 7 | 30,310 | 472,576 | 4,086 | 506,972 | 0.008415828 | 0.000701319 |

- [仓库任务](repository.py)使用上游公开快照 `af15f2c` 和只读 filesystem MCP（本轮 @modelcontextprotocol/server-filesystem 2.6.0）。长背景取同一快照的三篇英文指南。各重复两次，每次依次核对工具链和工作区版本、出厂预设文件、三个界面版本、两种语言顶层指南文件的数目和差集。脚本按预期值、文件名、顺序和至少一次成功的实际工具调用判分。全量组一次把 27 个文件答成 28。[逐任务记录](repository.jsonl)中的 targets 是模型尝试调用的目标，含拼错的名称。执行状态见 statuses。
- [统计任务](live.py)的长背景是生成的 CI 历史。各重复三次，先求均值、分位数和最高频标签，再换一组数字只求前两项。检查答案及 MCP 实际收到的参数。[逐任务记录](chat.jsonl)中的 received 是实际收到的调用。40 件工具由两个功能各复制 20 份而来，不能代表 40 个独立功能。自动组六次双工具任务中三次批量查询，共 20 次模型请求，精简组共 12 次。后续单工具任务每组均为 12 次请求。
- full 开放全部文件工具（10 件）或统计工具（40 件）。preset 只保留三个文件工具 read_text_file、read_multiple_files、list_directory 或两个统计工具。MCP 的资源入口另计。manual 直接给 read_text_file，其余文件工具逐件设为按需。统计任务直接给 summarize，frequency 设为按需，其余按组估算。auto 只开 auto_lazy。预先知道任务需要哪些工具对精简组有利。
- 四类用量相加，reasoning 已在输出内。固定假设每百万 token 未缓存输入 0.15、缓存读 0.003、输出 0.60 美元。逐请求核对 Miyu 的估算金额。每成功任务费用为整组金额除以通过数，包含失败成本。该假设只供同价比较，实际账单未核对。重复背景可能命中前次缓存，未控制供应商路由或缓存热度。
- 仓库自动组没有查参数，第一次长背景后的第一条任务请求就有 28,390 个未缓存输入。全组输入缓存读取占比为 93.07%，精简组为 97.98%。[敏感性分析](sensitivity.txt)固定实际请求、输入和输出，假设各组命中比例相同。按 90% 重算，自动组比精简组贵约 6.5%。这只是算术推演。按实测 token 看，统计任务的自动组相对全量，短背景少 60.9%，长背景多 6.7%。长背景上再发一轮历史可能抵消首次节省。
- 脚本输出计数、目标、状态和用量，没有附上私人会话、密钥、端点或完整回答。规则判分无法检验所有推理过程，重复任务也不等于独立用户样本。

## 其他验证

- [Responses](responses.jsonl) 使用 gpt-6.3-astra，自动模式的双工具任务先一次查两件，再同轮调用两件，后续直接复用，共 5 次模型请求。[首个端点的失败记录](responses-unavailable.jsonl)中 CLI 报 403/503，无 usage。改用另一已配置端点后通过。两份记录都不参与上表。
- [之前](before.txt)和[之后](after.txt)分别运行 d9cc76a 和 LL-3。在 Chat Completions、Responses、Messages 三个模拟 SSE 端点上，脚本让模型依次查询两件或一次查两件，再执行同一个工具。真实 CLI 导出时间线，检查调用编号、回放和 MCP 收到的参数。4 次变 3 次来自脚本指定的查询顺序。录屏使用 Xvfb 和 kitty。Messages 仅测模拟端点。
- [回归](regression.txt)保留旧单件查询、权限、直接执行和重试，三驱动 33 项通过。[目录测试](catalog.txt)检查技能检索、重启、空闲和后续会话的常用工具。文件中的数值是请求正文字节。

![Responses 脚本模型和真实 CLI 的时间线对照](demo.gif)

## 复测

在对应版本用 `cargo build -p miyu --bin miyu`，将 BASE、HEAD 指向两份可执行文件，BASE_RES、HEAD_RES 指向各自的 resources 目录。以下命令在本证据目录运行，保留 Python 的断言。

```sh
python -B totals.py chat.jsonl repository.jsonl | cmp - summary.txt
python -B sensitivity.py | cmp - sensitivity.txt
python -B timeline.py "$BASE" "$BASE_RES" old
python -B timeline.py "$HEAD" "$HEAD_RES" new
python -B verify.py --binary "$HEAD" --resources "$HEAD_RES"
python -B catalog_check.py "$HEAD" "$HEAD_RES" auto
python -B check_daily.py "$HEAD" "$HEAD_RES"
```

真实模型会产生费用。将 PROVIDER_URL 和 PROVIDER_KEY 通过环境变量传入，切换协议前换成对应端点的值。MIYU_REPO 指向包含上游修订的仓库。PUBLIC 只放可以发给模型的公开文件。服务需支持 --read-only，服务器版本和工具目录变化会影响结果。

```sh
export DRIVER=openai-chat MODEL=deepseek-flash
python -B live.py "$HEAD" "$HEAD_RES" 3 short,long
npm install --ignore-scripts --no-audit --no-fund @modelcontextprotocol/server-filesystem
PUBLIC=$(mktemp -d)
git -C "$MIYU_REPO" archive af15f2c Cargo.toml heads.toml rust-toolchain.toml docs/zh/guide/ docs/en/guide/ resources/presets crates/miyu-policy/Cargo.toml | tar -xf - -C "$PUBLIC"
python -B repository.py "$HEAD" "$HEAD_RES" "$PWD/node_modules/.bin/mcp-server-filesystem" "$PUBLIC" 2 short,long
# 换好 Responses 端点和密钥后
DRIVER=openai-responses MODEL=gpt-6.3-astra python -B live.py "$HEAD" "$HEAD_RES" 1 short auto
```

## 还需要的日常对照

[daily.py](daily.py) 只在本地读选定的 LL-3 会话，按任务汇总。事先安排同一模型、同一端点、同一计价下的可比任务，轮换预设并覆盖多个日期。保留失败和重试，按任务需要的工具数和起始背景长度分组，事先固定长短界线。按真实目标是否达成标记 passed。每个任务一条，turns 列出同一会话涉及的所有轮次，使用 turn.started 的序号。示例仅说明格式。

```json
[{"session":"example-session","turns":[42,56],"mode":"preset","length":"long","tools":"many","passed":true}]
```

在本地运行 `python -B daily.py labels.json`，不要上传清单或会话。mode 取 full、preset、manual、auto，length 取 short、long，tools 取 one、many。天数按 UTC 去重。同轮只能计一次，缺少结束事件或混用模型、端点会报错。查询数按有入口标记的请求计算，工具错误计所有非成功结果。没有归到所选轮次的后台请求不计入。用量或美元估价不齐时只报已知合计，每成功任务费用留空。脚本已用本地模拟会话验证，尚无多日自然使用的对照结果。
