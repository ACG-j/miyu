# Miyu 按需发现和启动验收

在 Arch Linux 上用 Python 3.14、真实 Miyu CLI 和核心、本地 stdio MCP 进程及临时数据目录运行。各次运行使用合成技能和独立工作目录。模型端点由脚本在本机启动并按顺序返回 SSE。录像 `demo.gif` 记录的是 Responses 对照。

## 复测

在 #124 的 `eb8c023` 和 LL-2 各执行一次 `cargo build -p miyu --bin miyu`。在本目录运行下列命令，两个变量指向各自工作树。Python 需要 3.11 或更新版本。

```sh
python -B catalog_check.py "$BASE/target/debug/miyu" "$BASE/resources" full
python -B catalog_check.py "$HEAD_TREE/target/debug/miyu" "$HEAD_TREE/resources" full
python -B catalog_check.py "$HEAD_TREE/target/debug/miyu" "$HEAD_TREE/resources" auto
python -B verify.py --binary "$HEAD_TREE/target/debug/miyu" --resources "$HEAD_TREE/resources"
```

输出依次见 [before.txt](before.txt)、[default.txt](default.txt)、[after.txt](after.txt)、[regression.txt](regression.txt)。最后一组是 LL-1 的 33 项回归。

每组使用 40 件 MCP 工具，以及 2 或 40 个可见技能，另有一个只能手动调用的技能和一个未启用的技能。检查技能正文中的验证码和统计结果，核对回放中的调用编号和工具数组。自动模式额外检查首次发现、空闲退出、带缓存重开核心和调用后再次退出。大目录再开两个会话，确认第三次能直接调用常用工具。

`first` 和 `total` 分别是第一次请求和完成第一个任务的全部模型 POST 正文字节。后面用于检查常用工具的两个会话另计。路径长度和编译环境可能影响数值。脚本知道统计参数，直接调用；实际模型也可能先查询参数。

## 真实模型

[live-chat.txt](live-chat.txt) 和 [live-responses.txt](live-responses.txt) 是另一次验收脚本的标准输出。使用同一套 `prepared` 夹具，40 个可见技能，开启自动模式，空闲时间一秒，重启核心后发起任务。使用本地已有的 Chat Completions 和 Responses 模型配置。私人配置、凭据和模型会话未上传。真实模型的提示词如下。

> Use the lunar-chart skill and retrieve the verification code from its instructions. Also use the stats MCP service to summarize values [1, 2, 6] with percentiles [50, 75]. Reply only with the code, mean, and two percentiles.

脚本检查回复中的 `CEDAR-782` 和数值 3、2、4，检查 MCP 仅收到一次参数正确的 `summarize`。请求次数取自会话的 `model.called` 事件，工具名取自 `message.assistant` 的 `tool_call` 块。真实模型有随机性，未统计时延、费用或缓存命中率。
