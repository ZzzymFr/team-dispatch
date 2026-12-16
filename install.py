"""Interactive Windows setup or reproducible CLI setup. No admin rights required."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

if sys.version_info < (3, 11):
    raise SystemExit("Please install Python 3.11+ (3.12 recommended).")
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend import DEFAULT_DESKTOP, HERE, Store, find_cli, local_dir  # noqa: E402

NAME = 'team_dispatch'


def pretty(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + '\n'


def snippets(python, script):
    args = ['-I', str(script)]
    entry = dict(command=str(python), args=args)
    toml = (f"[mcp_servers.{NAME}]\n"
            f"command = {json.dumps(str(python), ensure_ascii=False)}\n"
            f"args = {json.dumps(args, ensure_ascii=False)}\n")
    def quote(s):
        return "'" + str(s).replace("'", "''") + "'"
    launch = ' '.join(quote(token) for token in [python, *args])
    cli = (f"codex mcp add {NAME} '--' {launch}\n"
           f"claude mcp add --scope user --transport stdio {NAME} '--' {launch}\n")
    return {'codex.toml': toml, 'claude-desktop.json': pretty({'mcpServers': {NAME: entry}}),
            'powershell.txt': cli}


def save(path, text, backup=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and path.exists():
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        copy = path.with_name(f'{path.name}.{stamp}.bak')
        shutil.copy2(path, copy)
        print('已备份', copy)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as tmp:
        tmp.write(text)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def merge(path, key, fragment):
    is_toml = key == 'mcp_servers'
    loads = tomllib.loads if is_toml else json.loads
    before = path.read_text(encoding='utf-8-sig') if path.exists() else ''
    existing = loads(before) if before.strip() else {}
    section = existing.setdefault(key, {})
    desired = loads(fragment)[key][NAME]
    if not isinstance(section, dict) or (NAME in section and not isinstance(section[NAME], dict)):
        raise ValueError(f'不支持当前配置格式，未写入 {path}')
    if NAME in section:
        if all(section[NAME].get(k) == v for k, v in desired.items()):
            print('已有相同配置', path)
            return
        raise ValueError(f'{path} 存在不同的 {NAME} 项，已保留。请按 client-config 手动核对。')
    section[NAME] = desired
    text = before.rstrip() + '\n\n' + fragment if is_toml else pretty(existing)
    if loads(text) != existing:
        raise ValueError(f'合并校验失败，未写入 {path}')
    save(path, text, backup=True)
    print('已配置', path)


def desktop_configs():
    codex = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    claude = Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming')
    return codex / 'config.toml', claude / 'Claude' / 'claude_desktop_config.json'


def update_preference(path, key, value):
    cfg = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(cfg, dict) or not (cfg.get('roots') or cfg.get('project_mode') == 'session'):
        raise ValueError("请从已安装的 Team Dispatch 目录运行此工具。")
    if cfg.get(key) != value:
        cfg[key] = value
        save(path, pretty(cfg), backup=True)
    if json.loads(path.read_text(encoding='utf-8-sig')) != cfg:
        raise ValueError("配置校验失败。请检查 settings.json。")


def enable_sidebar(path):
    update_preference(path, 'auto_desktop', list(DEFAULT_DESKTOP))
    print("已为新会话启用 Codex 和 Claude 桌面接续。请完全退出并重新打开两个客户端。")


def follow_session(path):
    update_preference(path, 'project_mode', 'session')
    print('已切换到跟随会话。请重启客户端，在项目文件夹打开新会话并调用 list_projects 核对当前目录。')
    print('如尚未接入 Claude Code，请在 PowerShell 执行 client-config\\powershell.txt 的第二行。')


def connect_claude_code(cfg, python, script):
    if cfg.get('claude'):
        command = [*cfg['claude'], 'mcp', 'add', '--scope', 'user', '--transport', 'stdio',
                   NAME, '--', str(python), '-I', str(script)]
        result = subprocess.run(command, cwd=HERE)
        if result.returncode == 0:
            print('已为当前 Windows 用户接入 Claude Code。')
            return
    print('未能新增 Claude Code 配置。用 claude mcp get team_dispatch 检查是否已经接入。')
    print('如未接入，请在安装 Claude Code 后在 PowerShell 执行 client-config\\powershell.txt 第二行。')


def configure(args):
    path = HERE / 'settings.json'
    cfg = json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
    roots = args.root or cfg.get('roots', [])
    mode = 'fixed' if args.root else cfg.get('project_mode', 'fixed' if roots else 'session')
    if args.follow_session:
        mode = 'session'
    if args.wizard:
        print('请将本工具放在项目目录之外。跟随会话时，使用 Codex 或 Claude Code 当前打开的项目。')
        print('当前选择', '跟随会话' if mode == 'session' else roots)
        new = input('输入 auto 跟随会话，或输入固定项目目录。留空保留当前选择 > ').strip().strip('"')
        if new.lower() == 'auto':
            mode = 'session'
        elif new:
            mode, roots = 'fixed', [new]
        choice = input('允许明确指定为 write 的会话修改项目吗？[y/n，留空保留，首次关闭] ').strip().lower()
        if choice:
            args.allow_write = choice == 'y'
        print('桌面接续可将新会话加入 Codex 分组或请求 Claude Desktop 打开 Code 会话。')
        print('当前自动接续', cfg.get('auto_desktop', list(DEFAULT_DESKTOP)))
        choice = input('新会话默认接续到 1 两者  2 Codex  3 Claude  4 关闭 [留空保留，首次两者] > ').strip()
        if choice:
            cfg['auto_desktop'] = {'1': ['codex', 'claude'], '2': ['codex'], '3': ['claude'], '4': []}[choice]
        print('请先退出所选客户端。修改已有桌面配置文件前会备份，Claude Code 通过自身命令注册。')
        print('1 Codex 和 Claude Desktop  2 仅 Codex  3 仅 Claude Desktop  4 仅生成配置')
        default = '5' if mode == 'session' else '1'
        choice = input(f'5 Codex 和 Claude Code（当前用户所有项目）。请选择 [{default}] > ').strip()
        args.clients = {'1': 'both', '2': 'codex', '3': 'claude', '4': 'manual', '5': 'coding'}[choice or default]
    cfg['project_mode'] = mode
    if mode == 'fixed':
        if not roots:
            raise ValueError('请指定固定项目目录，或输入 auto 跟随会话。')
        cfg['roots'] = [str(local_dir(p)) for p in roots]
        for value in cfg['roots']:
            d = Path(value)
            if not d.name or d.is_relative_to(HERE) or HERE.is_relative_to(d):
                raise ValueError('请勿允许磁盘根目录，调度工具和项目目录须彼此独立。')
    elif mode != 'session':
        raise ValueError('未知项目模式。请在安装向导中输入 auto 或固定目录。')
    if args.allow_write is not None:
        cfg['allow_write'] = args.allow_write
    cfg.setdefault('allow_write', False)
    cfg.setdefault('auto_desktop', list(DEFAULT_DESKTOP))
    cfg.setdefault('timeout_seconds', 1800)
    cfg.setdefault('parallel', 3)
    for p in ('codex', 'claude'):
        if (not cfg.get(p) or not Path(cfg[p][0]).is_file() or
                (len(cfg[p]) > 1 and Path(cfg[p][0]).name.lower() == 'node.exe' and not Path(cfg[p][1]).is_file())):
            cfg[p] = find_cli(p)
        print(f"{p} CLI", cfg[p] or '未找到。请先安装并登录对应 CLI，再重新运行安装。')
    return cfg


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--enable-sidebar', action='store_true')
    parser.add_argument('--wizard', action='store_true')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--root', action='append')
    mode.add_argument('--follow-session', action='store_true')
    parser.add_argument('--clients', choices=['manual', 'both', 'codex', 'claude', 'coding'], default='manual')
    parser.add_argument('--allow-write', action=argparse.BooleanOptionalAction, default=None)
    args = parser.parse_args()
    if args.enable_sidebar:
        enable_sidebar(HERE / 'settings.json')
        return
    if args.follow_session and not args.wizard and (HERE / 'settings.json').exists() and (
            args.clients == 'manual' and args.allow_write is None):
        follow_session(HERE / 'settings.json')
        return
    cfg = configure(args)
    env = HERE / '.venv'
    python = env / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not python.is_file():
        venv.create(env, with_pip=True)
    subprocess.run([str(python), '-I', '-m', 'pip', 'install', '--disable-pip-version-check',
                    '-r', str(HERE / 'requirements.txt')], check=True)
    subprocess.run([str(python), '-I', str(HERE / 'check.py')], check=True)
    save(HERE / 'settings.json', pretty(cfg), backup=True)
    Store(HERE).init()
    files = snippets(python, HERE / 'server.py')
    for name, text in files.items():
        save(HERE / 'client-config' / name, text)
    print('手动配置示例', HERE / 'client-config')
    codex, claude = desktop_configs()
    if args.clients in ('both', 'codex', 'coding'):
        merge(codex, 'mcp_servers', files['codex.toml'])
    if args.clients == 'coding':
        connect_claude_code(cfg, python, HERE / 'server.py')
    if args.clients in ('both', 'claude'):
        merge(claude, 'mcpServers', files['claude-desktop.json'])
    print('安装完成。重启客户端，输入「调用 team_dispatch 列出可用项目和 CLI」。')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f'安装未完成，请检查上述输出和路径。{exc}')
