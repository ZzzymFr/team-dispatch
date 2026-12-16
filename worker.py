"""One short-lived background supervisor per submitted task. No client handles."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend import Store, child_env, options  # noqa: E402
import desktop  # noqa: E402

MAX_OUTPUT = 64 * 1024 * 1024


def invocation(store, job):
    cmd = store.commands[job['provider']].copy()
    write = job['access'] == 'write'
    if write and not store.write:
        raise ValueError("写权限已关闭。")
    thread = job['thread_id']
    model, effort = options(job['provider'], job.get('model'), job.get('effort'))
    if job['provider'] == 'codex':
        mode = 'workspace-write' if write else 'read-only'
        # Supply a complete disabled table, even when only Claude has the MCP installed.
        cmd += ['exec', '-s', mode, '-c', 'approval_policy="never"',
                '-c', 'mcp_servers.team_dispatch={command="unused",enabled=false}']
        if thread:
            cmd += ['resume']
        if model:
            cmd += ['--model', model]
        if effort:
            cmd += ['-c', f'model_reasoning_effort="{effort}"']
        cmd += ['--skip-git-repo-check', '--json']
        if thread:
            cmd.append(thread)
        cmd.append('-')
    else:
        tools = 'Read,Glob,Grep' + (',Edit,Write' if write else '')
        cmd += ['-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
                '--strict-mcp-config',
                '--permission-mode', 'acceptEdits' if write else 'dontAsk',
                '--tools', tools, '--allowedTools', 'Read,Glob,Grep']
        if model:
            cmd += ['--model', model]
        if effort:
            cmd += ['--effort', effort]
        cmd += ['--resume', thread] if thread else ['--session-id', str(uuid.uuid4())]
    return cmd


class ReplyPreview:
    """Read complete JSON lines, retaining only public assistant text."""

    def __init__(self, provider):
        self.provider = provider
        self.pending = b''
        self.text = ''

    def feed(self, data):
        if not data:
            return None
        lines = (self.pending + data).split(b'\n')
        self.pending = lines.pop()
        previous = self.text
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get('parent_tool_use_id'):
                continue
            kind = event.get('type')
            if self.provider == 'codex':
                item = event.get('item') or {}
                if kind == 'item.completed' and item.get('type') == 'agent_message':
                    self.text = (item.get('text') or '')[-2400:]
            elif kind == 'stream_event':
                chunk = event.get('event') or {}
                delta = chunk.get('delta') or {}
                if chunk.get('type') == 'message_start':
                    self.text = ''
                if chunk.get('type') == 'content_block_delta' and delta.get('type') == 'text_delta':
                    self.text = (self.text + delta.get('text', ''))[-2400:]
            elif kind == 'assistant':
                blocks = (event.get('message') or {}).get('content') or []
                public = [b.get('text', '') for b in blocks if isinstance(b, dict) and b.get('type') == 'text']
                if public:
                    self.text = '\n'.join(public)[-2400:]
        return self.text if self.text != previous else None


def parse_result(provider, output, previous):
    if provider == 'claude':
        event = None
        for line in reversed(output.splitlines()):
            if not line.strip():
                continue
            candidate = json.loads(line)
            if candidate.get('type') == 'result' or ('result' in candidate and 'type' not in candidate):
                event = candidate
                break
        if event is None:
            raise ValueError('Claude 未返回最终结果。')
        if event.get('is_error') or event.get('subtype') not in (None, 'success'):
            raise ValueError(str(event.get('result') or event.get('errors') or 'Claude 调用失败')[:1200])
        answer, thread = event.get('result'), event.get('session_id')
    else:
        answer, thread = None, previous
        for line in output.splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            kind = event.get('type')
            if kind == 'thread.started':
                thread = event.get('thread_id')
            elif kind == 'item.completed' and event['item'].get('type') == 'agent_message':
                answer = event['item'].get('text')
            elif kind == 'turn.failed':
                raise ValueError(str(event.get('error', 'Codex 调用失败'))[:1200])
    if not isinstance(answer, str) or not answer.strip() or not thread:
        raise ValueError('CLI 未返回有效文本或会话 ID，请检查版本、登录状态与任务权限。')
    thread = str(uuid.UUID(thread))
    if previous and previous != thread:
        raise ValueError('CLI 返回了不同的会话 ID，已停止以防串话。')
    return answer, thread


def windows_job():
    # The process and its descendants die if this supervisor loses its last handle.
    import win32job
    group = win32job.CreateJobObject(None, "")
    kind = win32job.JobObjectExtendedLimitInformation
    limits = win32job.QueryInformationJobObject(group, kind)
    limits['BasicLimitInformation']['LimitFlags'] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(group, kind, limits)
    return group


def attach_windows(group, pid):
    import win32api
    import win32con
    import win32job
    process = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
    try:
        win32job.AssignProcessToJobObject(group, process)
    finally:
        process.Close()


@contextmanager
def output_folder(wait=5):
    """Temporary CLI output. A killed process can hold its files for a moment on Windows,
    so retry the cleanup and never let it replace the task's own result or error."""
    folder = Path(tempfile.mkdtemp(prefix='td-output-'))
    try:
        yield folder
    finally:
        deadline = time.monotonic() + wait
        while True:
            shutil.rmtree(folder, ignore_errors=True)
            if not folder.exists() or time.monotonic() >= deadline:
                break
            time.sleep(0.05)


def run(store, job):
    with store.connect() as db:
        path = store.project(db, job['project'])
    if not store.heartbeat(job['id']):
        return
    if job['desktop'] and not job['thread_id'] and job['provider'] == 'codex':
        try:
            launched = desktop.codex_thread(store, path, job['project'], job['session'], job['access'])
        except Exception as exc:
            store.desktop_status(job, '桌面接入失败，改用普通 CLI：' + str(exc)[:350])
        else:
            job['thread_id'] = launched['thread_id']
            store.desktop_status(job, launched['status'], job['thread_id'])
        if not store.heartbeat(job['id']):
            return
    cmd = invocation(store, job)
    env = child_env(path)
    prompt = ("你是后台任务执行者。不要再启动其他 AI 或调度任务。"
              "只在指定项目内工作，在最终回复中说明结论、验证和未完成项。\n"
              + ("允许在该项目内编辑文件。" if job['access'] == 'write' else "仅可读取，不得修改文件。")
              + "\n角色：" + job['role'] + "\n任务：" + job['prompt'] + "\n")
    group = windows_job() if os.name == 'nt' else None
    opts = dict(creationflags=subprocess.CREATE_NO_WINDOW) if group is not None else dict(start_new_session=True)
    # Independent file handles avoid moving the child writer's cursor on Windows.
    with (output_folder() as tmp,
          (tmp / 'events').open('wb') as out,
          (tmp / 'events').open('rb') as reader,
          tempfile.TemporaryFile() as err):
        preview = ReplyPreview(job['provider'])
        proc = subprocess.Popen(cmd, cwd=path, env=env, stdin=subprocess.PIPE, stdout=out,
                                stderr=err, close_fds=True, **opts)
        try:
            if group is not None:
                attach_windows(group, proc.pid)
            deadline = time.monotonic() + store.timeout
            # communicate() with repeated timeouts cannot safely re-send stdin on Windows.
            # A dedicated writer keeps cancellation responsive even before CLI startup.
            def feed():
                try:
                    with proc.stdin:
                        proc.stdin.write(prompt.encode('utf-8'))
                except (OSError, ValueError):
                    pass

            writer = threading.Thread(target=feed, daemon=True)
            writer.start()
            while proc.poll() is None:
                if not store.heartbeat(job['id'], preview.feed(reader.read(1024 * 1024))):
                    return
                if time.monotonic() >= deadline:
                    raise TimeoutError(f'任务超过 {store.timeout} 秒，已停止。')
                if os.fstat(out.fileno()).st_size + os.fstat(err.fileno()).st_size > MAX_OUTPUT:
                    raise ValueError('CLI 日志超过 64 MiB，已停止。')
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if group is not None:
                group.Close()
            if proc.poll() is None:
                if os.name != 'nt':
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    proc.kill()
                proc.wait(timeout=10)
        writer.join(timeout=1)
        reader.seek(0)
        output = reader.read(MAX_OUTPUT + 1)
        if len(output) > MAX_OUTPUT:
            raise ValueError("CLI 输出超过 64 MiB。")
        if proc.returncode:
            err.seek(max(0, os.fstat(err.fileno()).st_size - 1400))
            msg = err.read(1400).decode('utf-8', 'replace').strip()
            # Never include a tool's captured command output as the final reply.
            if not msg:
                for line in output.splitlines()[-8:]:
                    try:
                        ev = json.loads(line)
                        if ev.get('type') in ('result', 'error', 'turn.failed'):
                            msg = str(ev.get('result') or ev.get('error') or ev.get('message') or '')[:1000]
                    except (ValueError, AttributeError):
                        pass
            raise RuntimeError(f"{job['provider']} 退出码 {proc.returncode}。{msg or '请检查 CLI 版本及登录状态。'}")
        result = parse_result(job['provider'], output.decode('utf-8'), job['thread_id'])
        if (job['desktop'] and not job['thread_id'] and job['provider'] == 'claude'
                and store.heartbeat(job['id'], result[0][-2400:])):
            # A failed UI handoff must not discard or re-run paid model work.
            try:
                status = desktop.claude_desktop(store, path, result[1])['status']
            except Exception as exc:
                status = 'Claude Desktop 接续失败，已保留 CLI 结果：' + str(exc)[:350]
            store.desktop_status(job, status)
        return result


def main():
    home, task, *workspace = sys.argv[1:]
    store = Store(home)
    try:
        while True:
            job = store.claim(task)
            if job is None:
                return
            if job:
                break
            time.sleep(0.5)
        if workspace:
            store = store.for_workspace(workspace[0], 'queued', expected_project=job['project'])
        elif store.mode == 'session':
            raise ValueError('任务未绑定当前目录，请重启客户端后重新派发。')
        result = run(store, job)
        if result is None:
            store.finish(task, 'cancelled')
        else:
            store.finish(task, 'succeeded', result=result[0], thread=result[1])
    except Exception as exc:
        store.finish(task, 'failed', error=f'{type(exc).__name__}: {exc}'[:1600])


if __name__ == '__main__':
    main()
