# Reproduce this version · 固定版本安装

Use a fresh Python 3.9+ virtual environment with Git available. Pick one command pair below. Each wheel carries its own synthetic fixtures. The first command installs only the selected tool from [this code commit](https://github.com/ls-787/timewise-memory/tree/cbca1a28b5246610f2b1f1c7d202c6b50b61b98e).

使用安装了 Git 的 Python 3.9 以上虚拟环境。从下方选择需要的一项即可。每个安装包都自带示例。复现实验所需的额外依赖见各项目单独的说明。

### [retirecheck](retirecheck/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=retirecheck'
retirecheck --demo
```

### [factwindow](factwindow/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=factwindow'
factwindow --demo
```

### [claimbalance](claimbalance/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=claimbalance'
claimbalance --demo
```

### [memorypatch](memorypatch/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=memorypatch'
memorypatch --demo
```

### [forgetplan](forgetplan/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=forgetplan'
forgetplan --demo
```

### [retrievallane](retrievallane/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=retrievallane'
retrievallane --demo
```

### [memorycodec](memorycodec/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=memorycodec'
memorycodec --demo
```

### [decaydesk](decaydesk/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=decaydesk'
decaydesk --demo
```

### [entitybridge](entitybridge/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=entitybridge'
entitybridge --demo
```

### [writefold](writefold/)

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git@cbca1a28b5246610f2b1f1c7d202c6b50b61b98e#subdirectory=writefold'
writefold --demo
```

## Reproduce the complete local walkthrough

```sh
git clone https://github.com/ls-787/timewise-memory.git
cd timewise-memory
git checkout --detach cbca1a28b5246610f2b1f1c7d202c6b50b61b98e
python walkthrough.py
python verify.py
```

Only the last two commands are offline. [Compatibility notes](CHANGELOG.md) · [Home](README.md)
