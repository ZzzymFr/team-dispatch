# Team Dispatch 使用手册

下载、安装、更新和卸载见 [README](../README.md)。本手册说明各项功能的细节。

在 Codex 或 Claude Code 打开项目，直接在聊天框里分配任务。V5 默认跟随当前会话的项目文件夹。切换项目时无需再编辑目录清单。两个客户端可以在同一项目查看调度记录、继续命名会话、分配任务和汇总结果。无需打开端口、配置 WSL 或常驻 PowerShell。

> 使用 team_dispatch 调用 list_projects，告诉我 current_path、source 和检测到的 CLI，先不派发任务。

先核对返回的路径是否和当前项目一致。确认后可以这样说。

> 让 Claude 在当前项目新建一个只读会话“评审”，找出最重要的三个测试缺口。你也独立检查，等 Claude 完成后，分别标出你和 Claude 的结论，再给我一份合并清单。

## 双向优先调度

在 Codex 里说“让 Claude 独立复核这次修改”，或在 Claude Code 里说“请 Codex 帮我检查这个函数的边界条件”。客户端加载 MCP 时会收到优先使用 `team_dispatch` 的说明。日常对话无需派发。仅提到对方、查询记录或讨论模型时也无需派发。明确指定其他方式的请求按用户选择处理。

**不消耗对方模型额度的检查**　分别在两端输入“只调用 team_dispatch 的 list_projects，告诉我 current_path、preferred_dispatch、client 和 default_peer，不要派发任务”。确认路径一致，`preferred_dispatch` 均为 `team_dispatch`。Codex 一侧的 `default_peer` 应为 `claude`，Claude Code 一侧应为 `codex`。该字段表示服务识别出的目标，实际是否经过调度可用任务 ID 和 `read_history` 核对。

**派发与续聊**　`dispatch_to_peer` 根据当前客户端选择对方，默认新建独立只读会话。指定已有的对方只读会话名即可续聊。返回的 `task_id` 可用于 `collect_results`，两端都能在当前项目查询 `read_history`。写入、命名新会话及批量任务依然用 `create_session` 和 `run_tasks`。未识别的客户端需要明确指定执行方。遇到不确定的提交结果时先查 `list_tasks`，避免重复计费。

优先规则通过 MCP 服务说明提供，客户端仍决定调用哪个工具。服务无法拦截终端命令或补录绕开服务的历史。未加载此 MCP 的会话看不到规则。若还想在 Codex 个人偏好中强调，可在“设置 → 个性化 → 自定义指令 → Codex”添加“我明确要求联系 Claude 时，优先通过 team_dispatch 调度。若工具不可用，请先告诉我，避免重复提交。”

## 安装时 pip 下载失败

安装需要从 pip 配置的软件源下载依赖。若只是超时，可在安装目录打开 PowerShell，执行下面三行。超时和重试次数只在当前窗口生效。遇到证书校验失败请检查本机时间、证书和代理设置。若提示 Python 版本过旧，运行 `py -0p` 查看已有版本。

```powershell
$env:PIP_DEFAULT_TIMEOUT = '90'
$env:PIP_RETRIES = '5'
.\install.cmd
```

## 从 V4 升级

1. 等待任务结束，退出相关客户端。备份原安装目录的 `settings.json` 和 `state` 文件夹。忘记安装位置时，在 PowerShell 输入 `codex mcp get team_dispatch` 或 `claude mcp get team_dispatch`，查看参数中 `server.py` 所在的文件夹。
2. 把本仓库的文件复制到**原来的安装目录**并覆盖同名程序文件。保留 `.venv`、`settings.json`、`state` 和 `client-config`。在原目录双击 **follow-session.cmd**。脚本会备份设置，并只把 `project_mode` 改为 `session`。原来的写权限、侧栏偏好、会话和历史保留。只覆盖程序文件会沿用 V4 固定目录模式。
3. 如果 V4 只接入了 Claude Desktop，打开安装目录的 `client-config\powershell.txt`，在 PowerShell 中执行第二行以接入 Claude Code。可用 `claude mcp get team_dispatch` 检查。也可以重新运行安装向导，项目处输入 `auto`，客户端选 5。
4. 重新启动客户端，在项目中新建本地会话，用上面的第一条提示核对目录。若希望恢复原来的固定目录，确认 `roots` 中的旧目录仍然存在，将 `project_mode` 改为 `fixed` 后重启所有客户端。

## 第一次安装

1. 在 Windows 本机安装 [Python](https://www.python.org/downloads/windows/) 3.11 或更新版本，推荐 3.12 x64。安装并登录 [Codex CLI](https://developers.openai.com/codex/cli/) 和 [Claude Code](https://code.claude.com/docs/en/setup)。可在 PowerShell 中分别启动一次 `codex` 和 `claude` 完成登录。只装桌面版可能没有这两个命令。Claude Code 在 Windows 上还可能需要 Git for Windows。
2. 解压到一个固定的个人目录，例如 `C:\Users\你的用户名\TeamDispatch`。请放在项目目录之外，避免项目任务误改服务文件。不要直接在 ZIP 中运行。
3. 完全退出需要配置的客户端，双击 **install.cmd**。项目目录一项**直接按回车**或输入 `auto`。首次写入默认关闭。若要允许明确指定为 write 的会话修改代码，可输入 y。新会话桌面接续留空默认开启两端，选 4 关闭。
4. **客户端选 5**，给当前 Windows 用户配置 Codex 和 Claude Code。选项 1 接入 Codex 和 Claude Desktop，2 仅 Codex，3 仅 Claude Desktop，4 仅生成配置。Claude Desktop 与 Claude Code 的 MCP 配置彼此独立。
5. 依赖从 pip 配置的软件源下载。安装程序在临时目录使用真实 MCP 连接和模拟 CLI 自测，不调用收费模型。客户端配置有同名冲突时会保留旧项。安装后重新打开项目，核对上面的提示词返回的路径。如果客户端要求允许本地 MCP，先核对程序路径和权限。

## 当前项目如何确定

- **跟随会话**　`project_mode` 为 `session` 时，若客户端支持 MCP Roots，每次调用都会读取唯一的本机项目目录，`source` 显示 `mcp_roots`。Claude Code 支持此方式。若返回空列表、多个目录或网络路径，会停止调用。请只打开一个本地项目。
- **使用启动目录**　若 Codex 或 Claude Code 没有提供 Roots 接口，则使用它启动 MCP 服务时的工作目录，显示 `startup_cwd`。不要在 MCP 配置中固定 `cwd`。若客户端沿用后台进程，切换项目后请重新连接 MCP 或在新目录打开新会话。桌面版能否跟随取决于其传入的路径。路径不符时请停止派发，改在项目文件夹打开 PowerShell 并运行 `codex` 或 `claude`。普通 Claude Desktop Chat 可能没有本地项目目录，这种情况可用固定目录模式。
- **项目范围**　跟随会话时，工具会自动登记当前目录，省略 `project` 参数即可，无法通过 `register_project` 指向其他目录。同一目录沿用已登记的别名，不同目录即使同名也分开保存。父目录和子目录有各自的记录。已提交的任务按提交时的目录执行，切换项目不会改变旧任务。两个客户端需指向同一个安装目录，才会共享该项目的调度记录。
- **继承的内容**　后台 CLI 使用当前文件夹和磁盘上已有的文件，按自身规则加载项目配置。不会自动复制聊天上下文、未保存的内容、终端临时状态、账号或审批权限。需要共享的背景请写在任务中。服务接收到的是客户端提供的路径，无法读取桌面界面来验证选中了哪个项目。仅用于受信任的客户端与项目。默认新建只读会话，系统级文件访问还取决于 CLI 和操作系统权限。
- **固定目录**　需要从一个聊天调度多个项目时，重新运行向导，目录一项输入现有路径，例如 `D:\Projects`。该模式使用 `roots` 限定可登记目录，需要指定项目别名。接入同一安装的聊天都可访问范围内的调度记录。跟随会话模式会忽略旧的 `roots`。两种模式均不需要输入 `*` 或盘符根目录。

### 同时派发两项任务

> 使用 team_dispatch 在当前项目新建只读会话“架构”，用 Codex 分析模块边界。新建只读会话“评审”，用 Claude 独立查找最重要的三个测试缺口。用 run_tasks 一次提交两项任务，重复调用 collect_results 等到两项结束。在当前聊天中分别列出各方证据、分歧、建议和未验证项。不修改文件，不再启动汇总模型。

下文以 demo 为例。跟随会话模式下直接说“当前项目”即可。固定目录模式下首次使用可先说“将 D:\Projects\demo 登记为 demo，已登记则复用”。

## Claude 客户端中的任务动态

在支持 [MCP Apps](https://github.com/modelcontextprotocol/ext-apps#supported-clients) 及本地工具交互的 Claude 聊天中输入下面的提示。两个客户端需指向同一个 Team Dispatch 安装目录。

> 调用 team_dispatch 的 watch_project，显示 demo 项目的实时任务面板。我想看到 Codex 和 Claude 的回复进度。

要单独关注某个会话，可加上“只看评审会话”。视图最多显示 8 项任务，优先显示执行中和排队中的任务。点击 Claude 或 Codex 可以筛选，暂停更新只影响视图，不会停掉任务。面板可见时，有活动任务约每 1.5 秒检查一次，空闲时约每 5 秒检查一次。软件可能要求允许读取 read_live，或限制后台更新。

- Claude Code 用 stream-json 流式输出公开回复。Codex 在 CLI 交付完整公开消息时更新。正文预览最多 2400 字，会排除思考事件、内部工具参数及日志。暂存的片段可能变化，终态使用最终答复。可调用 read_history 和 read_result 查看完整的调度记录。
- 视图只通过宿主的只读 MCP 工具刷新，不开网络端口，不调用新模型。仅对允许授权的客户端打开，工具返回内容可能由宿主保存或传给当前聊天模型。
- 面板显示本服务派发的任务。它不会把消息逐条写入 Claude 原生聊天记录，也不会采集你在其他聊天窗口手动输入的内容。Claude Desktop 的 Code 接续和聊天内的实时面板是两个独立功能。
- 如果客户端不显示面板，或只显示一次结果，可输入“调用 read_live 查看 demo 的当前回复片段”。若希望等到最终结果，请让主控使用 collect_results。关闭会话后不会自动推送通知。

## 自动显示在对方的桌面客户端

无需修改配置即可对单个新会话使用，直接在聊天中输入下面的提示。

> 使用 team_dispatch 在 demo 项目创建两个只读会话“方案”和“审查”，分别使用 Codex 和 Claude，创建时都设置 desktop=true。保持各自默认模型。分别分配一个任务分析项目依赖，完成后提取两方原文，分别报告任务状态和 desktop_status。

首次安装时，“新会话默认接续到”步骤留空或选 1 即可。也可在 `settings.json` 顶层设置 `"auto_desktop": ["codex", "claude"]` 并重启所有客户端。仅需一方时只保留对应名称。全局设置只影响新建会话，创建时明确指定 desktop=false 可单独关闭。首次派发任务时才启动接续流程。

- **Claude 调度 Codex**　要求 Codex CLI 和桌面版使用相同的 Windows 用户、本地环境、账号及 CODEX_HOME。调度器通过 [Codex App Server](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md) 创建交互会话，命名为「项目 · 会话」，请求加入 Team Dispatch 分组，使用同一个 ID 执行和续聊。分组接口仍在演进。旧版可能只能创建普通交互会话或回退到后台 CLI。客户端未刷新时请重开窗口，按标题搜索。调度器不直接改写 Codex 内部数据库。
- **Codex 调度 Claude**　要求本机有 Claude Desktop、已登录且支持 Code 的环境，以及 [Claude Code 2.1.285 或更高版本](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md#21285)。首轮成功后仅调用一次 `claude --desktop --resume <ID>`。根据版本、客户端和账号，可能需要确认，可能在 Code 界面打开副本。普通 Chat 聊天侧栏并不保证新增会话，也不保证后续 CLI 更新会实时同步。若需再次打开，可明确请求调用 show_on_desktop。
- **历史会话**　可要求“将 demo 下的某个已完成会话通过 show_on_desktop 在桌面显示”。旧 Codex exec 会话会被默认交互列表过滤。明确允许 copy_existing=true 时可用官方 thread/fork 复制历史到独立的交互会话。副本有新的 ID，创建后不会随原会话更新，重复复制会产生多份。新建时使用 desktop=true 没有此限制。
- **状态解释**　list_sessions 和 collect_results 的 desktop_status 显示自动接续步骤的结果，无法确认屏幕上是否已经显示。show_on_desktop 单独返回手动请求的状态。接续失败后先查 read_history，避免重复调用模型。不要同时在桌面和调度器中给同一条进行中的会话输入指令。桌面手动发送的消息可能进入 CLI 上下文，但不会自动写入本服务的任务表。

## 指定模型和思考强度

> 先用 list_codex_models 查询 demo 的模型列表。在 demo 项目创建 Codex 会话“开发”，使用本机默认模型。如果支持 high，设置思考强度 high。创建 Claude 会话“复核”，默认用 opus，强度 high。分别分析相同的模块，按执行器和会话分别展示反馈，再汇总分歧。

> 继续“复核”会话，只在这一轮改用 sonnet 和 medium，审查最新提交。保留会话默认设置。

> 以后让“开发”会话默认使用 xhigh。调用 configure_session 修改设置，告诉我当前配置。

| 执行器 | model 示例 | 调度服务接受的 effort |
| --- | --- | --- |
| Codex CLI | 省略或使用 list_codex_models 返回的 ID | none、minimal、low、medium、high、xhigh、max、ultra |
| Claude Code | opus、sonnet 或具体模型 ID | low、medium、high、xhigh、max |

具体支持取决于本机 CLI 版本、模型和账号。list_codex_models 调用 model/list 读取本机模型目录，不发起模型推理。目录可能使用缓存，并不保证账号可实际调用每一项。部分版本的 Claude Code 不支持 xhigh。任务明确指定的字段优先，其余继承会话设置。未设置的参数交给 CLI 处理，续聊时 CLI 可能沿用历史选项。configure_session 的 reset=true 可清除调度器记录的两个默认值。修改默认值不会更改已提交任务。强度可能影响耗时和用量。

调度器将参数传给 Codex 的 `--model`、`-c model_reasoning_effort=...` 或 Claude 的 `--model`、`--effort`。任务记录里的 model、effort 是实际传给 CLI 的请求参数，无法用于证明模型服务最终采用的档位或别名指向的具体版本。任务失败时请查看 error，不会由本服务静默重试其他模型。

**在另一个客户端阅读历史**

> 调用 read_history，按时间列出 demo 项目最近五轮任务，分别标出 Codex 和 Claude 的会话、指定模型、思考强度、任务原文和回复原文。若内容截断，调用 read_result 继续读取。

也可以指定只看“评审”这一个会话。历史包括本服务派发的任务文本、CLI 最终回复、错误及状态。桌面客户端原始对话、未派发的消息、工具调用详情和内部思考过程不包含在此记录中。对于已在本机保存历史的会话，也可用 list_sessions 查 thread_id，在项目目录使用 `codex resume <ID>` 或 `claude --resume <ID>` 打开对应 CLI 历史。避免手动操作正在执行任务的同一会话。

**跨客户端查看和续聊**

> 列出 demo 下的会话和最近任务。继续“评审”会话，针对它上次提到的第一项风险，给出能复现问题的最小测试方案，等到完成并告诉我结论。

**交给指定模型重新汇总**

> 找到 demo 项目刚才“架构”和“评审”两项已完成的任务。创建名为“总审”的 Claude 只读会话，调用 summarize_tasks 把这两份结果交给它，按优先级列出行动项。等待新任务完成，把报告给我。

**允许修改代码后**

> 在 demo 新建 Codex 会话“实现”，access 为 write。只实现刚确认的第一个测试并运行相关验证。完成后让只读的“评审”会话检查项目改动。不要提交或推送，最后按文件列出变更和验证结果。

若安装时没有启用写入，重新运行向导或将 `settings.json` 的 `allow_write` 改为 true，并重启所有关联客户端。已有 read 会话不会自动升级，另建 write 会话即可。取消任务不会回滚已经写入的文件。

## 配置位置

| 客户端 | 接入方式 |
| --- | --- |
| Codex 桌面版及使用相同配置的 CLI | 默认合并到 `%USERPROFILE%\.codex\config.toml`，设置了 `CODEX_HOME` 时优先使用该目录。可以用 `codex mcp get team_dispatch` 检查。 |
| Claude Desktop | 默认合并到 `%APPDATA%\Claude\claude_desktop_config.json`。若客户端使用其他位置，请从设置 → 开发者 → 编辑配置打开实际文件，合并 `client-config\claude-desktop.json` 内的 team_dispatch 项。 |
| Claude Code CLI | 向导选 5 可自动配置。手动配置时，在安装目录打开 `client-config\powershell.txt`，复制第二行到 PowerShell 执行，通过 `claude mcp get team_dispatch` 检查。桌面版与 CLI 的注册各自独立。 |

`client-config` 中还有 `codex.toml` 和两条 PowerShell 注册命令。手动配置时保留原有其他服务，避免重复加入同名项。客户端都必须指向同一个 `server.py`。仅支持能够启动本机 stdio MCP 的客户端，浏览器、云端任务和独立 WSL 环境无法直接使用 Windows 本地路径。

也可在解压目录内用 PowerShell 安装。下列命令只生成配置文件，不修改两个客户端的配置。把 manual 换成 coding 即可接入 Codex 和 Claude Code。也可选 both、codex 或 claude。第一条命令适用于首次安装，第二条用于指定固定目录，任选其一。重复传入 --root 可允许多个根目录。可选 --allow-write 或 --no-allow-write。

```powershell
py -3 -I install.py --follow-session --clients manual
py -3 -I install.py --root "D:\Projects" --root "E:\Work" --clients manual
```

## 使用规则与排查

- **后台任务与通知**　任务提交后立即返回 ID。调用方可每次等最多 20 秒，重复读取直到 done=true。已结束的聊天不会被自动唤醒。客户端停止等待后，可在任一客户端要求“列出 demo 最近任务，取回结果并汇总”。请勿重复提交原任务。关闭客户端、休眠或重启可能中断工作，超过 120 秒无心跳的任务在下一次检查时标为失败，不自动重试。检查项目改动后再决定是否重跑。
- **任务顺序**　一次 1–8 项，最多 24 项等待或执行。默认最多同时运行 3 个 CLI，每项执行限时 1800 秒。可在 `settings.json` 调整 parallel 和 timeout_seconds。不同只读会话可以并行，同一会话按顺序执行。写入任务与同一目录及其父、子目录中的任务互斥。队列按顺序执行，前项失败不会阻止已排队的后项。需要以成功为条件时，先取回前项结果再分派下一项。
- **项目与权限**　固定目录模式下不能手动登记相互包含的项目路径。Codex 使用 read-only 或 workspace-write 沙箱。Claude 只开放 Read、Glob、Grep，写入时再开放 Edit、Write，不提供 Bash。要运行构建或测试请分配给具备所需权限的 Codex 会话。CLI 的授权、其他插件、项目钩子及可读路径受本机设置影响。项目登记不提供操作系统级隔离，只对自己信任的项目启用。不要让其他应用同时写入相同文件。
- **费用和数据**　真正的任务会使用本机 CLI 账号及额度。当前客户端可直接根据 collect_results 汇总。summarize_tasks 会额外发起一次模型调用，并把所选输出传给指定会话，总计最多 40000 字，截断时标注 next_offset。不要向无权接收数据的服务分派任务。同一安装的客户端共享已允许项目的任务和结果。提示词、结果和错误明文保存在 `state\tasks.sqlite3`。CLI 也会保留自己的历史。请勿把密钥写入任务或配置。
- **找不到 CLI**　检查 PowerShell 中的 `codex --version` 和 `claude --version`。程序支持原生 exe 和常见 npm 安装。安装 CLI 后重跑向导。也可手动编辑 `settings.json`，例如 `"claude": ["C:/Users/me/.local/bin/claude.exe"]` 或 `"codex": ["C:/Program Files/nodejs/node.exe", "C:/Users/me/AppData/Roaming/npm/node_modules/@openai/codex/bin/codex.js"]`。不能将 .cmd 或 .ps1 当成 exe。修改后重启所有客户端。
- **会话无法恢复**　查看任务 error，检查本机登录、工作目录和 CLI 历史是否还在。不会静默切换到最近一次聊天。若记录已删除，可用新名字建立独立会话。
- **自测与卸载**　在安装目录运行 `.\.venv\Scripts\python.exe -I check.py` 复测 MCP，或用 `py -3 -m unittest -v` 做附加单元测试。卸载前等待或取消任务，移除两个客户端配置中的 team_dispatch 项。若另行配置了 Claude Code，执行 `claude mcp remove --scope user team_dispatch`。退出客户端并自行备份需要保留的历史后，即可清理独立安装目录。

## MCP 工具速查

跟随会话时可省略下表中的 project。指定时必须与当前项目别名一致。

| 工具 | 主要参数及返回内容 |
| --- | --- |
| list_projects | 项目目录和来源、client、default_peer、preferred_dispatch、写入开关和 CLI 检测结果 |
| dispatch_to_peer | prompt，自动交给对方只读处理。可选 project、已有 session、本轮 model 和 effort，返回 task_id 和会话名 |
| list_codex_models | 可选 project，本机模型及各自支持的强度 |
| register_project | 仅 fixed 模式，project、path，登记已有目录 |
| create_session | project、session、provider，可选 role、access、model、effort、desktop |
| show_on_desktop | project、session，手动请求桌面接续。旧 Codex exec 会话须明确授权 copy_existing 才复制 |
| configure_session | project、session，可选 model、effort、reset，调整后续任务 |
| list_sessions | project，返回名称、权限和首次执行后绑定的 CLI 会话 ID |
| run_tasks | project、assignments，每项包含 session 和 prompt，可临时指定 model、effort，返回任务 ID |
| watch_project | project、可选 session，在支持 MCP Apps 的聊天中显示自动刷新的任务视图 |
| read_live | project、可选 session，读取状态和当前公开回复片段 |
| list_tasks | project，可选 session、limit、before，返回状态和提示摘要 |
| collect_results | project、task_ids、wait_seconds，返回完成情况、输出和错误 |
| read_history | project，可选 session、limit、before，查看任务和回复。更早记录用 next_before 翻页 |
| read_result | project、task_id、offset，可选 part 为 prompt 或 result。长内容根据 next_offset 续读 |
| summarize_tasks | project、task_ids、session，可选 focus、model、effort，返回汇总任务 ID |
| cancel_task | project、task_id，再用 collect_results 确认终态 |
