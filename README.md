# Team Dispatch

**简体中文** | [English](README.en.md)

让 **Codex** 和 **Claude Code** 在同一个项目里互相派任务的本地 MCP 服务器，适用于 Windows。

在 Claude Code 里说“请 Codex 独立复核这次修改”，或者在 Codex 里说“让 Claude 找出最重要的三个测试缺口”，任务就会在后台交给对方执行，结果回到当前聊天。

- 自动使用当前打开的项目，不用维护项目清单
- 两边共享同一份任务记录，可以续聊、查看历史、取消任务
- 默认只读，写入权限需要单独开启
- 只在本机运行，不开放网络端口

> **仅限非商业用途。** 可以免费使用、修改和分享，不可以用于商业用途，详见[许可证](#许可证)。

## 运行要求

| 项目 | 要求 |
| --- | --- |
| 系统 | Windows 10 或 11（已在 Windows 11 测试） |
| Python | 3.11 或更新版本（已用 3.14 测试），从 [python.org](https://www.python.org/downloads/windows/) 安装 |
| Codex CLI | 已安装并登录 |
| Claude Code CLI | 已安装并登录 |

只装桌面版不够，需要有 `codex` 和 `claude` 两个命令行工具。如果已经有 [Node.js](https://nodejs.org/)，可以这样安装：

```powershell
npm.cmd install -g @openai/codex @anthropic-ai/claude-code
```

然后分别登录：

```powershell
codex.cmd login
```

```powershell
claude.cmd auth login
```

> 用 npm 安装时，PowerShell 可能因为禁止运行脚本而拒绝 `codex` 和 `claude`，改用 `codex.cmd` 和 `claude.cmd` 即可。用其他方式安装的，去掉下文命令里的 `.cmd`。

## 下载

安装后，客户端会记住程序所在的文件夹，所以请直接放到一个固定位置，并且不要放在你的项目目录里。下面以 `%LOCALAPPDATA%\TeamDispatch` 为例。

**方式一：用 Git**

```powershell
git clone https://github.com/ZzzymFr/team-dispatch.git "$env:LOCALAPPDATA\TeamDispatch"
```

**方式二：下载 ZIP**

1. 在本页点击 **Code → Download ZIP**。
2. 完整解压，不要在压缩包里直接运行。
3. 把解压出来的 `team-dispatch-main` 文件夹改名为 `TeamDispatch`，移到 `%LOCALAPPDATA%` 下。这个位置默认隐藏，可以把 `%LOCALAPPDATA%` 粘贴到资源管理器的地址栏打开。

## 安装

1. 完全退出 Codex 和 Claude，包括任务栏右下角的图标。
2. 按 `Win + R`，输入下面这行并回车：

   ```text
   %LOCALAPPDATA%\TeamDispatch\install.cmd
   ```

3. 按提示填写：

   | 提示 | 建议输入 | 说明 |
   | --- | --- | --- |
   | 项目目录 | `auto` | 自动使用当前打开的项目 |
   | 允许写入 | 直接回车 | 首次安装默认关闭，以后可以再开 |
   | 桌面接续 | `4` 关闭，或直接回车开启 | 开启后，派发的新会话会尝试显示在对方的桌面版里 |
   | 客户端 | `5` | 同时接入 Codex 和 Claude Code |

4. 安装程序会创建 Python 虚拟环境、联网下载依赖并运行自测。自测使用模拟的命令行工具，不消耗模型额度。
5. 看到“安装完成”和“已为当前 Windows 用户接入 Claude Code”后，重新打开客户端。

## 检查是否装好

在 Codex 或 Claude Code 里打开一个项目，新建会话并输入：

> 调用 team_dispatch 的 list_projects，告诉我 current_path、preferred_dispatch 和 default_peer，不要派发任务。

| 字段 | 在 Claude Code 里 | 在 Codex 里 |
| --- | --- | --- |
| `current_path` | 当前项目的路径 | 当前项目的路径 |
| `preferred_dispatch` | `team_dispatch` | `team_dispatch` |
| `default_peer` | `codex` | `claude` |

如果 `current_path` 不是当前项目，先不要派发任务，换到正确的项目文件夹重新打开会话。

## 使用

直接用自然语言说就行：

> 请 Codex 独立检查这个函数的边界条件，等它完成后告诉我结论。

> 在当前项目新建两个只读会话“架构”和“评审”，分别用 Codex 和 Claude 分析，等两边都完成后列出共同结论和分歧。

> 列出最近的任务，继续“评审”会话，针对第一项风险给出最小的复现方案。

> 让 Codex 用 high 思考强度重新检查一遍。

后台执行者看不到当前聊天的内容，只能看到任务文字和项目里已保存的文件，所以背景信息要写进任务里。

指定模型、允许写入、实时面板和全部工具的参数见[使用手册](docs/manual.md)。

## 设置

设置保存在安装目录的 `settings.json`，修改后要重启 Codex 和 Claude。

| 设置 | 含义 | 默认值 |
| --- | --- | --- |
| `allow_write` | 是否允许明确指定为 write 的会话修改项目文件 | `false` |
| `auto_desktop` | 新会话自动显示在哪些桌面版里，`[]` 为关闭 | `["codex", "claude"]` |
| `parallel` | 同时运行的任务数，最多 8 | `3` |
| `timeout_seconds` | 单个任务的时间上限，单位秒 | `1800` |

## 更新

先等任务结束，并退出 Codex 和 Claude。

- **用 Git 下载的：**

  ```powershell
  git -C "$env:LOCALAPPDATA\TeamDispatch" pull
  ```

- **用 ZIP 下载的：** 用新文件覆盖旧文件，保留 `settings.json`、`state`、`client-config` 和 `.venv`。

如果 `requirements.txt` 有变化，再运行一次 `install.cmd`。重复运行时提示“未能新增 Claude Code 配置”，通常是因为之前已经接入，用下面的命令确认即可：

```powershell
claude.cmd mcp get team_dispatch
```

## 移动安装位置

不要直接拖动已经装好的文件夹。退出客户端后，双击安装目录里的 `relocate.cmd`，输入一个还不存在的新位置。它会复制程序、保留设置和任务记录，并更新客户端配置。确认新位置能用之后，再删除旧文件夹。

## 卸载

1. 等待或取消所有任务，然后移除注册：

   ```powershell
   claude.cmd mcp remove --scope user team_dispatch
   ```

   ```powershell
   codex.cmd mcp remove team_dispatch
   ```

2. 退出 Codex 和 Claude，删除安装文件夹。任务记录在其中的 `state` 文件夹里，需要的话先备份。

## 常见问题

**安装时自测失败，提示 `None is not a valid string in this context`**

旧版 `worker.py` 与 pywin32 312 不兼容。本仓库已经修复，请重新下载。

**依赖下载超时**

在安装目录打开 PowerShell，放宽超时后重试：

```powershell
$env:PIP_DEFAULT_TIMEOUT = '90'; $env:PIP_RETRIES = '5'; .\install.cmd
```

**提示找不到 codex 或 claude**

确认两个命令能显示版本号，然后重新运行 `install.cmd`：

```powershell
codex.cmd --version
```

```powershell
claude.cmd --version
```

**会话里看不到 team_dispatch**

完全退出客户端再打开，然后新建会话。还是没有的话，用 `claude.cmd mcp get team_dispatch` 或 `codex.cmd mcp get team_dispatch` 检查是否已经注册。

**任务失败或状态不明**

先让客户端“列出最近的任务”查看错误信息，不要马上重新提交，以免重复执行和计费。

## 费用与隐私

- 每个派发的任务都会使用本机 Codex 或 Claude Code 登录的账号。用 API 密钥登录的会按量计费，可以用 `claude.cmd auth status` 查看登录方式。
- 任务内容、回复和错误以明文保存在本机的 `state\tasks.sqlite3`，不要把密码或密钥写进任务。
- 派发任务会把任务文字和执行者读取的项目内容发送给对应的模型服务商。
- 只在你信任的项目里使用。项目目录检查不等于操作系统级的隔离。
- `settings.json`、`state` 和 `client-config` 含有本机信息，已经在 `.gitignore` 中排除，不要手动提交。

## 开发与自测

在安装目录运行：

```powershell
.\.venv\Scripts\python.exe -I check.py
```

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

| 文件 | 作用 |
| --- | --- |
| `server.py` | MCP 入口和工具定义 |
| `backend.py` | 设置、项目识别和任务队列 |
| `worker.py` | 在后台执行单个任务 |
| `desktop.py` | 桌面版接续 |
| `live.html` | 实时任务面板 |
| `install.py`、`relocate.py` | 安装和迁移 |
| `check.py`、`test_dispatch.py` | 端到端自测和单元测试 |

## 许可证

本项目采用 [PolyForm Noncommercial License 1.0.0](LICENSE.md)，**不可以用于商业用途**。

| 可以 | 不可以 |
| --- | --- |
| 个人学习、研究、实验和业余项目 | 出售本软件，或放进收费的产品、服务 |
| 学校、慈善组织、公共研究机构和政府机构使用 | 在营利性公司的业务中使用 |
| 为上述用途修改和分享 | 去掉许可证或版权声明后再分享 |

分享本软件或修改版时，必须附上许可证全文或链接，并保留 `LICENSE.md` 开头的 `Required Notice` 一行。商业使用需要先获得作者的单独许可。

上面是方便阅读的说明，具体条款以 [LICENSE.md](LICENSE.md) 的英文原文为准。依赖的第三方软件包适用它们各自的许可证。

Required Notice: Copyright 2026 ZzzymFr (https://github.com/ZzzymFr)
