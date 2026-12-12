# Reproduce this version · 固定版本安装

Use a fresh Python 3.9+ virtual environment with Git available. Pick one command pair below. Each wheel carries its own synthetic fixtures. The first command installs only the selected tool from [this code commit](https://github.com/ls-787/timewise-memory/tree/801d7200f994445062665d573e3cc068a7282e6b).

使用安装了 Git 的 Python 3.9 以上虚拟环境。从下方选择需要的一项即可。每个安装包都自带示例。复现实验所需的额外依赖见各项目单独的说明。

### [retirecheck](retirecheck/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=retirecheck'
retirecheck --demo
```

### [factwindow](factwindow/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=factwindow'
factwindow --demo
```

### [claimbalance](claimbalance/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=claimbalance'
claimbalance --demo
```

### [memorypatch](memorypatch/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=memorypatch'
memorypatch --demo
```

### [forgetplan](forgetplan/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=forgetplan'
forgetplan --demo
```

### [retrievallane](retrievallane/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=retrievallane'
retrievallane --demo
```

### [memorycodec](memorycodec/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=memorycodec'
memorycodec --demo
```

### [decaydesk](decaydesk/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=decaydesk'
decaydesk --demo
```

### [entitybridge](entitybridge/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=entitybridge'
entitybridge --demo
```

### [writefold](writefold/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@801d7200f994445062665d573e3cc068a7282e6b#subdirectory=writefold'
writefold --demo
```

## Reproduce the complete local walkthrough

```sh
git clone https://github.com/ls-787/timewise-memory.git
cd timewise-memory
git checkout --detach 801d7200f994445062665d573e3cc068a7282e6b
python walkthrough.py
python verify.py
```

Only the last two commands are offline. [Compatibility notes](CHANGELOG.md) · [Home](README.md)
