# Team Dispatch

[简体中文](README.md) | **English**

A local MCP server for Windows that lets **Codex** and **Claude Code** hand tasks to each other in the same project.

Tell Claude Code "ask Codex to review this change independently", or tell Codex "have Claude find the three most important test gaps". The other side does the work in the background and the result comes back to your current chat.

- Uses the project you have open, so there is no project list to maintain
- Both sides share one task history: continue a session, read past results, cancel a task
- Read-only by default; write access has to be turned on separately
- Runs only on your computer and opens no network ports

> **Noncommercial use only.** You may use, change and share it for free, but not for commercial purposes. See [License](#license).

> The installer, the tool messages and the [user manual](docs/manual.md) are in Chinese. This page quotes the Chinese text you will see wherever you need to recognize it.

## Requirements

| Item | Requirement |
| --- | --- |
| System | Windows 10 or 11 (tested on Windows 11) |
| Python | 3.11 or later (tested with 3.14), from [python.org](https://www.python.org/downloads/windows/) |
| Codex CLI | Installed and signed in |
| Claude Code CLI | Installed and signed in |

The desktop apps alone are not enough: you need the `codex` and `claude` command-line tools. If you already have [Node.js](https://nodejs.org/), you can install them like this:

```powershell
npm.cmd install -g @openai/codex @anthropic-ai/claude-code
```

Then sign in to each one:

```powershell
codex.cmd login
```

```powershell
claude.cmd auth login
```

> If you installed with npm, PowerShell may refuse to run `codex` and `claude` because running scripts is disabled. Use `codex.cmd` and `claude.cmd` instead. If you installed them another way, drop the `.cmd` from the commands below.

## Download

After installation, the clients remember the folder the program is in. Put it in its permanent location from the start, and keep it outside your project folders. The examples below use `%LOCALAPPDATA%\TeamDispatch`.

**Option 1: Git**

```powershell
git clone https://github.com/ZzzymFr/team-dispatch.git "$env:LOCALAPPDATA\TeamDispatch"
```

**Option 2: ZIP**

1. On this page, click **Code → Download ZIP**.
2. Extract the whole archive. Do not run anything from inside the ZIP.
3. Rename the extracted `team-dispatch-main` folder to `TeamDispatch` and move it into `%LOCALAPPDATA%`. That folder is hidden by default; paste `%LOCALAPPDATA%` into the File Explorer address bar to open it.

## Install

1. Quit Codex and Claude completely, including their icons in the notification area of the taskbar.
2. Press `Win + R`, enter this line and press Enter:

   ```text
   %LOCALAPPDATA%\TeamDispatch\install.cmd
   ```

3. Answer the prompts:

   | Prompt | Suggested answer | Meaning |
   | --- | --- | --- |
   | Project folder (输入 auto 跟随会话…) | `auto` | Use whichever project is open |
   | Allow writing (允许明确指定为 write 的会话修改项目吗？) | Press Enter | Off on first install; you can turn it on later |
   | Desktop handoff (新会话默认接续到…) | `4` for off, or press Enter for on | When on, new sessions try to appear in the other side's desktop app |
   | Clients (5 Codex 和 Claude Code…) | `5` | Connect both Codex and Claude Code |

4. The installer creates a Python virtual environment, downloads the dependencies and runs a self-test. The self-test uses simulated command-line tools and does not use any model quota.
5. When you see "安装完成" (installation complete) and "已为当前 Windows 用户接入 Claude Code" (Claude Code connected for the current Windows user), open the clients again.

## Check that it works

Open a project in Codex or Claude Code, start a new session and enter:

> Call list_projects from team_dispatch and tell me current_path, preferred_dispatch and default_peer. Do not dispatch any task.

| Field | In Claude Code | In Codex |
| --- | --- | --- |
| `current_path` | Path of the current project | Path of the current project |
| `preferred_dispatch` | `team_dispatch` | `team_dispatch` |
| `default_peer` | `codex` | `claude` |

If `current_path` is not the current project, do not dispatch anything yet. Open a new session from the correct project folder first.

## Use

Just ask in plain language:

> Ask Codex to check the edge cases of this function independently, then tell me its conclusion when it is done.

> Create two read-only sessions in this project, "architecture" and "review", one for Codex and one for Claude. When both finish, list what they agree on and where they differ.

> List the recent tasks, then continue the "review" session and ask for a minimal way to reproduce the first risk.

> Have Codex check it again with high reasoning effort.

The other side cannot see your current chat. It sees only the task text and the files saved in the project, so put any background it needs into the task.

For choosing models, allowing writes, the live panel and the parameters of every tool, see the [user manual](docs/manual.md) (in Chinese).

## Settings

Settings are stored in `settings.json` in the installation folder. Restart Codex and Claude after changing them.

| Setting | Meaning | Default |
| --- | --- | --- |
| `allow_write` | Whether sessions explicitly created as write may change project files | `false` |
| `auto_desktop` | Which desktop apps new sessions appear in; `[]` turns this off | `["codex", "claude"]` |
| `parallel` | Number of tasks that run at the same time, up to 8 | `3` |
| `timeout_seconds` | Time limit for one task, in seconds | `1800` |

## Update

Wait for running tasks to finish, then quit Codex and Claude.

- **If you downloaded with Git:**

  ```powershell
  git -C "$env:LOCALAPPDATA\TeamDispatch" pull
  ```

- **If you downloaded the ZIP:** overwrite the old files with the new ones, and keep `settings.json`, `state`, `client-config` and `.venv`.

If `requirements.txt` changed, run `install.cmd` again. If a repeat run says "未能新增 Claude Code 配置" (could not add the Claude Code configuration), it is usually because Claude Code is already connected. Confirm with:

```powershell
claude.cmd mcp get team_dispatch
```

## Move the installation

Do not simply drag an installed folder somewhere else. Quit the clients, double-click `relocate.cmd` in the installation folder and enter a new location that does not exist yet. It copies the program, keeps your settings and task history, and updates the client configuration. Delete the old folder only after you have confirmed that the new location works.

## Uninstall

1. Wait for all tasks to finish or cancel them, then remove the registrations:

   ```powershell
   claude.cmd mcp remove --scope user team_dispatch
   ```

   ```powershell
   codex.cmd mcp remove team_dispatch
   ```

2. Quit Codex and Claude and delete the installation folder. The task history is in its `state` folder; back it up first if you need it.

## Troubleshooting

**The self-test fails during installation with `None is not a valid string in this context`**

Older versions of `worker.py` are incompatible with pywin32 312. This repository already contains the fix; download it again.

**Downloading the dependencies times out**

Open PowerShell in the installation folder and retry with a longer timeout:

```powershell
$env:PIP_DEFAULT_TIMEOUT = '90'; $env:PIP_RETRIES = '5'; .\install.cmd
```

**codex or claude cannot be found**

Make sure both commands print a version number, then run `install.cmd` again:

```powershell
codex.cmd --version
```

```powershell
claude.cmd --version
```

**team_dispatch does not appear in a session**

Quit the client completely, open it again and start a new session. If it is still missing, check the registration with `claude.cmd mcp get team_dispatch` or `codex.cmd mcp get team_dispatch`.

**A task failed or its status is unclear**

Ask the client to "list the recent tasks" and read the error first. Do not resubmit right away, or the task may run and be billed twice.

## Cost and privacy

- Every dispatched task uses the account that Codex or Claude Code is signed in to on this computer. If you signed in with an API key, usage is billed per use. Check how you are signed in with `claude.cmd auth status`.
- Task text, replies and errors are stored unencrypted in `state\tasks.sqlite3` on this computer. Do not put passwords or keys in a task.
- Dispatching a task sends the task text, and the project content the other side reads, to that side's model provider.
- Use it only in projects you trust. The project folder check is not operating-system-level isolation.
- `settings.json`, `state` and `client-config` contain information about your computer. They are already excluded in `.gitignore`; do not commit them by hand.

## Development and self-test

Run in the installation folder:

```powershell
.\.venv\Scripts\python.exe -I check.py
```

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

| File | Purpose |
| --- | --- |
| `server.py` | MCP entry point and tool definitions |
| `backend.py` | Settings, project detection and the task queue |
| `worker.py` | Runs one task in the background |
| `desktop.py` | Desktop app handoff |
| `live.html` | Live task panel |
| `install.py`, `relocate.py` | Installation and relocation |
| `check.py`, `test_dispatch.py` | End-to-end self-test and unit tests |

## License

This project is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). **Commercial use is not allowed.**

| Allowed | Not allowed |
| --- | --- |
| Personal study, research, experiments and hobby projects | Selling this software or including it in a paid product or service |
| Use by schools, charities, public research organizations and government institutions | Using it in the business of a for-profit company |
| Changing and sharing it for the purposes above | Sharing it without the license or the copyright notice |

When you share this software or a modified version, include the full license text or a link to it, and keep the `Required Notice` line at the top of `LICENSE.md`. Commercial use requires separate permission from the author.

This section is only a summary. The terms in [LICENSE.md](LICENSE.md) are the ones that apply. Third-party packages this project depends on are covered by their own licenses.

Required Notice: Copyright 2026 ZzzymFr (https://github.com/ZzzymFr)
