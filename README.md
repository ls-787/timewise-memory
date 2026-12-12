# Timewise Memory

[中文](README.zh-CN.md) · [Install a pinned version](INSTALL.md) · [Compatibility and changes](CHANGELOG.md) · [MIT](LICENSE)

On May 6, the assistant said Mira sat at B7 on May 5. On May 9, the same question produces conflicting records. Replay both answers and see which revision arrived late.

Run the local example with Python 3.9 or later.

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

Only the knowledge cutoff moves. The May 9 correction says C4 while the reservation still says B7. The conflict requires a decision by someone with independent evidence. [Walkthrough and integration](GUIDE.md)

## Follow a correction through the store

[Review the temporary override](retirecheck/) → [append new revisions and query history](factwindow/) → [inspect independent evidence](claimbalance/).

The example runs in memory and reads a synthetic fixture. Use `python walkthrough.py --json` for the full revision chain and the later withdrawal. Keep the true observation time when importing your own records. [See 4,860 SQL comparisons](factwindow/BENCHMARK.md) and [the exact conversion contract](GUIDE.md#bring-your-own-edge-exports).

## Find the failure

| What went wrong? | Start with | Reproduce |
| --- | --- | --- |
| A correction changed an earlier answer | [Factwindow](factwindow/) | [Comparison](factwindow/BENCHMARK.md) |
| A temporary move displaced the original fact permanently | [Retirecheck](retirecheck/) | [Comparison](retirecheck/BENCHMARK.md) |
| Two workers edited one memory | [Memorypatch](memorypatch/) | [Comparison](memorypatch/BENCHMARK.md) |
| A removed chat is still reflected in summaries | [Forgetplan](forgetplan/) | [Comparison](forgetplan/BENCHMARK.md) |
| A visible result disappeared after filtering | [Retrievallane](retrievallane/) | [Comparison](retrievallane/BENCHMARK.md) |
| A Chroma upsert retained an old profile field | [Memorycodec](memorycodec/) | [Comparison](memorycodec/BENCHMARK.md) |
| A read renewed a record that should expire | [Decaydesk](decaydesk/) | [Comparison](decaydesk/BENCHMARK.md) |
| Two catalogs disagree about IDs | [Entitybridge](entitybridge/) | [Comparison](entitybridge/BENCHMARK.md) |
| Repeated text breaks a bulk write | [Writefold](writefold/) | [Comparison](writefold/BENCHMARK.md) |
| Several summaries cite the same source | [Claimbalance](claimbalance/) | [Comparison](claimbalance/BENCHMARK.md) |

## Install only the tool you need

From the checkout root, in a virtual environment. The command includes its own synthetic input and runs from any directory.

```sh
python -m pip install ./factwindow
factwindow --demo
```

Every project is independently installable and uses the Python standard library at runtime. Benchmark packages are optional. Run `python verify.py` for the offline suites. In a disposable environment, `python smoke.py --install` installs every command and checks results and failure paths from empty directories.

For a bug report include the version, expected result and a minimal synthetic input. Remove secrets and private transcripts. Add a regression test when contributing a fix.
