"""Optional, local desktop integration using vendor CLI interfaces only."""
from contextlib import contextmanager, closing
import json
import os
import re
import sqlite3
import subprocess
import threading
import uuid
from backend import child_env


def _process_args(path):
    return dict(cwd=path, env=child_env(path), creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)


@contextmanager
def _app_server(store, path):
    """Start a private stdio client against the installed Codex's own local store."""
    if not store.ready('codex'):
        raise ValueError('未找到 Codex CLI。')
    command = [*store.commands['codex'], 'app-server', '-c',
               'mcp_servers.team_dispatch={command="unused",enabled=false}']
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, **_process_args(path))
    sequence = 0

    def send(message):
        proc.stdin.write((json.dumps(message) + '\n').encode())
        proc.stdin.flush()

    def rpc(method, params):
        nonlocal sequence
        sequence += 1
        send(dict(id=sequence, method=method, params=params))
        for line in proc.stdout:
            event = json.loads(line)
            if 'method' in event:
                if 'id' in event:
                    send(dict(id=event['id'], error={'code': -32601, 'message': 'No interactive requests'}))
                continue
            if event.get('id') != sequence:
                continue
            if 'error' in event:
                raise RuntimeError(f"{method}: {event['error'].get('message', '请求失败')}")
            return event['result']
        raise RuntimeError(f"Codex App Server 中断或超时，请检查 CLI 版本和登录。调用 {method}")

    timer = threading.Timer(18, proc.kill)
    timer.daemon = True
    timer.start()
    try:
        rpc('initialize', {'clientInfo': {'name': 'team_dispatch', 'version': '3.0'},
                           'capabilities': {'experimentalApi': True}})
        send({'method': 'initialized'})
        yield rpc
    finally:
        timer.cancel()
        try:
            proc.stdin.close()
            proc.wait(timeout=2)
        except (BrokenPipeError, subprocess.TimeoutExpired):
            proc.kill()
            proc.wait(timeout=3)
        finally:
            proc.stdout.close()


def _items(rpc, method, **params):
    cursor = None
    while True:
        result = rpc(method, dict(params, limit=100, cursor=cursor))
        yield from result['data']
        cursor = result.get('nextCursor')
        if not cursor:
            return


def models(store, path):
    with _app_server(store, path) as rpc:
        rows = [dict(id=m['id'], name=m.get('displayName'), default=m.get('isDefault', False),
                     default_effort=m.get('defaultReasoningEffort'),
                     efforts=[e['reasoningEffort'] for e in m.get('supportedReasoningEfforts', [])])
                for m in _items(rpc, 'model/list', includeHidden=False) if not m.get('hidden')]
    return dict(models=rows, note='本机 Codex 返回的可选目录，可能包含缓存。实际权限以请求结果为准。')


def _section(store, rpc):
    # Separate mutex so concurrent first runs cannot create duplicate sections.
    with closing(sqlite3.connect(store.db.with_name('section-lock.sqlite3'), timeout=5)) as mutex:
        mutex.execute('BEGIN IMMEDIATE')
        section = next((s for s in _items(rpc, 'threadSection/list') if s['name'] == 'Team Dispatch'), None)
        if section is None:
            section = rpc('threadSection/create', {'name': 'Team Dispatch'})['section']
        return section['id']


def codex_thread(store, path, project, name, access, original=None, copy_existing=False):
    """Create a resumable interactive thread. Old exec-only threads need a fork."""
    title = f'{project} · {name}'
    with _app_server(store, path) as rpc:
        args = dict(cwd=str(path), sandbox='workspace-write' if access == 'write' and store.write else 'read-only',
                    approvalPolicy='never', ephemeral=False)
        thread = None
        copied = False
        if original:
            original = str(uuid.UUID(original))
            old = rpc('thread/read', dict(threadId=original, includeTurns=False))['thread']
            if old.get('source') == 'exec':
                if not copy_existing:
                    raise ValueError('此旧会话仅在 exec 历史中。用户同意复制时传 copy_existing=true，原会话不会改变。')
                thread = rpc('thread/fork', dict(args, threadId=original))['thread']
                copied = True
                title += ' · 副本'
            else:
                thread = old
        if thread is None:
            thread = rpc('thread/start', args)['thread']
        tid = str(uuid.UUID(thread['id']))
        # Reuse a manually renamed interactive thread without changing its title.
        if not original or copied:
            rpc('thread/name/set', dict(threadId=tid, name=title))
        try:
            section = _section(store, rpc)
            rpc('thread/section/move', dict(threadId=tid, sectionId=section))
            note = '已请求加入 Codex 的 Team Dispatch 分组'
        except (RuntimeError, KeyError, sqlite3.Error, OSError) as exc:
            note = '已创建或找到 Codex 交互会话，但分组操作失败：' + str(exc)[:240]
    return dict(thread_id=tid, copied=copied, status=note)


def claude_desktop(store, path, thread_id):
    if not store.ready('claude'):
        raise ValueError('未找到 Claude Code。')
    tid = str(uuid.UUID(thread_id))
    cmd = store.commands['claude']
    opts = dict(stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **_process_args(path))
    # A newly launched desktop may inherit the environment and start its own MCP clients.
    opts['env'].pop('TEAM_DISPATCH_CHILD', None)
    ver = subprocess.run([*cmd, '--version'], timeout=8, **opts)
    match = re.search(rb'(\d+)\.(\d+)\.(\d+)', ver.stdout)
    if ver.returncode or not match or tuple(map(int, match.groups())) < (2, 1, 285):
        raise RuntimeError('请升级至 Claude Code 2.1.285 或更高版本，也可在交互会话中使用 /desktop。')
    opened = subprocess.run([*cmd, '--desktop', '--resume', tid], timeout=20, **opts)
    if opened.returncode:
        detail = (opened.stderr or opened.stdout).decode('utf-8', 'replace')[-350:].strip()
        raise RuntimeError('Claude Desktop 接续未完成。请检查桌面版安装及账号。' + detail)
    return dict(thread_id=tid, status='已向 Claude Desktop 提交接续请求，请在 Code 界面查看并按提示确认。')
