# Timewise Memory

[English](README.md) · [安装固定版本](INSTALL.md) · [兼容范围与版本变化](CHANGELOG.md) · [MIT](LICENSE)

5 月 6 日，助手说 Mira 在 5 月 5 日坐 B7。5 月 9 日再问同一天，两份记录却互相矛盾。回放两个时点，找出迟到的更正。

用 Python 3.9 或以上版本在本地运行示例。

```sh
git clone https://github.com/ls-787/timewise-memory.git
cd timewise-memory
python walkthrough.py
```

```console
Mira's desk on May 5, 16:00 UTC
Known by   Badge           Reservation     Result
05-06      B7 (badge-1)    B7 (book-1)     consistent
05-09      C4 (badge-2)    B7 (book-1)     conflict
May 6 at 00:00 UTC, badge-2/resume restores B7.
Conflicting evidence requires review.
```

这里只移动了知识截止时间。5 月 9 日补录的更正写着 C4，预约仍是 B7。仅凭这两份记录无法判断最终工位。 [演示与接入说明](GUIDE.md)

## 跟踪一次更正

[审查临时覆盖](retirecheck/) → [追加修订并按获知时间回查](factwindow/) → [检查证据是否独立](claimbalance/)。

演示使用合成数据，在内存中运行。`python walkthrough.py --json` 会打印完整修订链和后续撤回。接入自己的记录时必须提供实际获知时间。[查看 4,860 次 SQL 对照](factwindow/BENCHMARK.md) 或[导入说明](GUIDE.md#bring-your-own-edge-exports)。

## 按症状查找

| 遇到的问题 | 从这里开始 | 实验与局限 |
| --- | --- | --- |
| 后到的更正改变了历史答案 | [Factwindow](factwindow/) | [对照实验](factwindow/BENCHMARK.md) |
| 临时变更结束后原记录没有恢复 | [Retirecheck](retirecheck/) | [对照实验](retirecheck/BENCHMARK.md) |
| 两个工作进程同时改了记忆 | [Memorypatch](memorypatch/) | [对照实验](memorypatch/BENCHMARK.md) |
| 删除原会话后摘要仍受其影响 | [Forgetplan](forgetplan/) | [对照实验](forgetplan/BENCHMARK.md) |
| 过滤后丢失了可见结果 | [Retrievallane](retrievallane/) | [对照实验](retrievallane/BENCHMARK.md) |
| 迁入 Chroma 后仍能查到旧字段 | [Memorycodec](memorycodec/) | [对照实验](memorycodec/BENCHMARK.md) |
| 一次读取意外延长了有效期 | [Decaydesk](decaydesk/) | [对照实验](decaydesk/BENCHMARK.md) |
| 两套目录中的标识无法对应 | [Entitybridge](entitybridge/) | [对照实验](entitybridge/BENCHMARK.md) |
| 重复文本使批量写入失败 | [Writefold](writefold/) | [对照实验](writefold/BENCHMARK.md) |
| 同一来源被多份摘要重复引用 | [Claimbalance](claimbalance/) | [对照实验](claimbalance/BENCHMARK.md) |

## 单独安装与验证

在虚拟环境中从仓库根目录安装。命令自带合成样例，安装后可从任意目录运行。

```sh
python -m pip install ./factwindow
factwindow --demo
```

每个子项目独立安装，核心运行时只需要 Python 标准库。对照实验依赖另装。用 `python verify.py` 跑离线测试。在临时虚拟环境中运行 `python smoke.py --install`，会安装所有命令并从空目录验证输出与失败路径。

反馈问题时请注明版本、预期结果与最小合成输入，去除密钥和私人记录。提交修复请附回归测试。
