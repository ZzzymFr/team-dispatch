"""Configuration, CLI discovery and the local durable task queue (stdlib only)."""
from contextlib import closing, contextmanager
from copy import copy
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
BUSY = ("queued", "running")
LEASE = 120
MAX_GROUP = 8
DEFAULT_DESKTOP = ('codex', 'claude')
EFFORTS = {
    'codex': ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra'),
    'claude': ('low', 'medium', 'high', 'xhigh', 'max'),
}


class Request(NamedTuple):
    session: str
    prompt: str
    model: str | None = None
    effort: str | None = None


def options(provider, model, effort):
    """Only forward a model identifier and a single known effort token."""
    if model is not None and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._:/@+\[\]-]{0,159}', model):
        raise ValueError("请使用模型 ID 或别名，不能包含空格、参数或命令。")
    if effort is not None:
        effort = effort.lower()
        if effort not in EFFORTS[provider]:
            raise ValueError(f"{provider} 可选思考强度：{', '.join(EFFORTS[provider])}。还需所选模型支持。")
    return model, effort


def find_cli(provider):
    """Resolve Windows npm shims to an actual program, without invoking cmd.exe."""
    if os.name != "nt":
        exe = shutil.which(provider)
        return [exe] if exe else []
    dirs = [Path(d) for d in os.get_exec_path() if d and Path(d).is_absolute()]
    dirs += [Path.home() / ".local" / "bin",
             Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "npm"]
    return windows_cli(provider, dirs)


def windows_cli(provider, dirs):
    for folder in dirs:
        exe = folder / (provider + ".exe")
        if exe.is_file():
            return [str(exe)]
        base = folder / "node_modules"
        package = base / ("@openai/codex" if provider == "codex" else "@anthropic-ai/claude-code")
        native = package / "bin" / (provider + ".exe")
        if native.is_file():
            return [str(native)]
        entry = package / ("bin/codex.js" if provider == "codex" else "cli.js")
        if entry.is_file():
            for d in [folder, *dirs]:
                node = d / "node.exe"
                if node.is_file():
                    return [str(node), str(entry)]
    return []


def label(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 80 or value != value.strip():
        raise ValueError("名称应为 1–80 个字符，首尾不留空格。")
    if any(not (c.isalnum() or c in ' ._-') for c in value):
        raise ValueError("名称只能含文字、数字、空格、点、下划线或短横线。")
    return value


def local_dir(value):
    path = Path(value)
    if not path.is_absolute() or (os.name == 'nt' and len(path.drive) != 2):
        raise ValueError("请提供已有本机目录的绝对路径。")
    path = path.resolve(strict=True)
    if not path.is_dir() or (os.name == 'nt' and len(path.drive) != 2):
        raise ValueError("只接受本机目录。")
    return path


def root_from_uri(uri, *, windows=os.name == 'nt'):
    """Decode a single local file URI, including Windows drive letters encoded as %3A."""
    parts = urlsplit(str(uri))
    if parts.scheme != 'file' or parts.netloc.lower() not in ('', 'localhost') or parts.query or parts.fragment:
        raise ValueError('客户端必须提供本机 file 项目目录。')
    path = unquote(parts.path, errors='strict')
    if windows and re.match(r'^/[a-zA-Z]:/', path):
        path = path[1:]
    if path.startswith('//') or '\x00' in path:
        raise ValueError('不支持网络或无效项目路径。')
    return path


def child_env(path):
    """Keep CLI login/configuration, but don't inherit a parent chat ID or stale cwd."""
    env = os.environ.copy()
    for key in ('CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CODEX_THREAD_ID', 'CODEX_INTERNAL_ORIGINATOR_OVERRIDE'):
        env.pop(key, None)
    for key in ('PWD', 'CLAUDE_PROJECT_DIR'):
        if key in env:
            env[key] = str(path)
    env['TEAM_DISPATCH_CHILD'] = '1'
    return env


def required(row, description):
    if row is None:
        raise ValueError(f"找不到{description}，请先列出可用记录。")
    return row


class Store:
    def __init__(self, home):
        self.home = Path(home).resolve()
        settings = self.home / 'settings.json'
        if not settings.is_file():
            raise ValueError("未找到 settings.json，请先运行安装程序。")
        cfg = json.loads(settings.read_text(encoding='utf-8-sig'))
        self.mode = cfg.get('project_mode', 'fixed')
        if self.mode not in ('fixed', 'session'):
            raise ValueError('project_mode 须为 fixed 或 session。')
        self.current_project = self.source = None
        self.roots = [] if self.mode == 'session' else [local_dir(r) for r in cfg.get('roots', [])]
        if self.mode == 'fixed' and (not self.roots or any(not r.name for r in self.roots)):
            raise ValueError('请允许一个具体项目或项目父目录，不能开放整个磁盘。')
        self.write = cfg.get("allow_write") is True
        self.auto_desktop = cfg.get("auto_desktop", list(DEFAULT_DESKTOP))
        if not isinstance(self.auto_desktop, list) or any(p not in EFFORTS for p in self.auto_desktop):
            raise ValueError("auto_desktop 须为由 codex、claude 组成的列表。")
        self.parallel = min(8, max(1, int(cfg.get("parallel", 3))))
        self.timeout = min(86400, max(1, int(cfg.get("timeout_seconds", 1800))))
        self.commands = {}
        for provider in ('codex', 'claude'):
            cmd = cfg.get(provider) or find_cli(provider)
            if cmd and (not isinstance(cmd, list) or not all(isinstance(i, str) for i in cmd)
                        or not Path(cmd[0]).is_absolute()
                        or (os.name == "nt" and Path(cmd[0]).suffix.lower() != '.exe')):
                raise ValueError(f"{provider} 需要用绝对路径指定程序，Windows 仅允许 exe。")
            self.commands[provider] = cmd
        state = self.home / "state"
        state.mkdir(exist_ok=True)
        self.db = state / 'tasks.sqlite3'

    def init(self):
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects(
                    name TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(
                    project TEXT REFERENCES projects(name), name TEXT, provider TEXT NOT NULL,
                    access TEXT NOT NULL, role TEXT NOT NULL, thread_id TEXT,
                    PRIMARY KEY(project, name));
                CREATE TABLE IF NOT EXISTS tasks(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
                    project TEXT NOT NULL, session TEXT NOT NULL, prompt TEXT NOT NULL,
                    status TEXT NOT NULL, created REAL NOT NULL, heartbeat REAL NOT NULL,
                    started REAL, finished REAL, cancel INTEGER NOT NULL DEFAULT 0,
                    result TEXT, error TEXT,
                    FOREIGN KEY(project, session) REFERENCES sessions(project, name));
                CREATE INDEX IF NOT EXISTS task_state ON tasks(status,seq);
                CREATE INDEX IF NOT EXISTS task_project ON tasks(project,seq);
            """)
        # Old installations have neither column. Lock before inspecting the schema
        # because both desktop clients may start and migrate at the same time.
        with self.connect(True) as db:
            for table in ('sessions', 'tasks'):
                columns = {r['name'] for r in db.execute(f'PRAGMA table_info({table})')}
                for field in ('model', 'effort'):
                    if field not in columns:
                        db.execute(f'ALTER TABLE {table} ADD COLUMN {field} TEXT')
                if table == 'sessions':
                    if 'desktop' not in columns:
                        db.execute('ALTER TABLE sessions ADD COLUMN desktop INTEGER NOT NULL DEFAULT 0')
                    if 'desktop_status' not in columns:
                        db.execute('ALTER TABLE sessions ADD COLUMN desktop_status TEXT')
                elif 'live_text' not in columns:
                    db.execute('ALTER TABLE tasks ADD COLUMN live_text TEXT')

    @contextmanager
    def connect(self, write=False):
        with closing(sqlite3.connect(self.db, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                if write:
                    db.execute('BEGIN IMMEDIATE')
                yield db

    def for_workspace(self, value, source, *, expected_project=None):
        """Bind one request or worker to one client-selected folder, never the whole process."""
        if self.mode != 'session':
            raise ValueError('项目模式已变更，请重启客户端。')
        path = local_dir(value)
        if not path.name or path == Path.home().resolve():
            raise ValueError('请在具体项目文件夹打开会话，不能使用磁盘根目录或用户主目录。')
        if os.name == 'nt':
            system = Path(os.environ.get('SystemRoot', 'C:/Windows')).resolve()
            if path.is_relative_to(system):
                raise ValueError('请在项目文件夹启动会话，不能使用 Windows 系统目录。')
        scoped = copy(self)
        scoped.roots = [path]
        scoped.source = source
        scoped.check_path(path)
        if expected_project is not None:
            # Workers must match an existing mapping, never register a replacement.
            scoped.current_project = expected_project
            with scoped.connect() as db:
                scoped.project(db, expected_project)
            return scoped
        with scoped.connect(True) as db:
            row = db.execute('SELECT name FROM projects WHERE path=?', (str(path),)).fetchone()
            if row is None and os.name == 'nt':
                row = next((r for r in db.execute('SELECT * FROM projects') if Path(r['path']) == path), None)
            if row is not None:
                scoped.current_project = row['name']
            else:
                base = ''.join(c if c.isalnum() or c in ' ._-' else '_' for c in path.name).strip()
                base = base[:80].rstrip() or 'project'
                name = base
                index = 0
                while db.execute('SELECT 1 FROM projects WHERE name=?', (name,)).fetchone():
                    key = f'{os.path.normcase(str(path))}:{index}'.encode('utf-8')
                    name = base[:69] + '-' + hashlib.sha256(key).hexdigest()[:10]
                    index += 1
                db.execute('INSERT INTO projects VALUES(?,?)', (label(name), str(path)))
                scoped.current_project = name
        return scoped

    def check_path(self, value):
        path = local_dir(value)
        if self.mode == 'session':
            if path not in self.roots:
                raise ValueError('只能使用客户端当前选中的项目目录。')
        elif not any(path.is_relative_to(root) for root in self.roots):
            raise ValueError('项目不在 settings.json 允许的目录中。')
        if self.home.is_relative_to(path) or path.is_relative_to(self.home):
            raise ValueError('请将调度服务安装在目标项目之外。')
        return path

    def project(self, db, name):
        if self.mode == 'session' and (not self.current_project or name != self.current_project):
            raise ValueError('项目与当前会话不匹配，请调用 list_projects 核对。')
        row = required(db.execute('SELECT path FROM projects WHERE name=?', (name,)).fetchone(), '项目')
        path = self.check_path(row['path'])
        if path != Path(row['path']):
            raise ValueError("项目路径已变化，请核对本机目录。")
        return path

    def projects(self):
        visible = []
        with self.connect() as db:
            if self.mode == 'session':
                path = self.project(db, self.current_project)
                return [dict(name=self.current_project, path=str(path))]
            for row in db.execute('SELECT * FROM projects ORDER BY name'):
                try:
                    self.project(db, row['name'])
                except (OSError, ValueError):
                    continue
                visible.append(dict(row))
        return visible

    def register(self, name, path):
        if self.mode == 'session':
            raise ValueError('当前项目由客户端自动选择，无需 register_project。请在目标文件夹打开新会话。')
        path = self.check_path(path)
        with self.connect(True) as db:
            for row in db.execute("SELECT * FROM projects"):
                other = Path(row["path"])
                if name == row['name'] and path == other:
                    return dict(row)
                if name == row['name'] or path.is_relative_to(other) or other.is_relative_to(path):
                    raise ValueError("项目名称重复或路径与已有项目重叠：" + row['name'])
            db.execute('INSERT INTO projects VALUES(?,?)', (label(name), str(path)))
        return {"name": name, "path": str(path)}

    def create(self, project, name, provider, access, role, model=None, effort=None, desktop=None):
        if provider not in self.commands or access not in ('read', 'write'):
            raise ValueError("未知执行器或权限。")
        if access == 'write' and not self.write:
            raise ValueError("此安装未开放写入，可在本地 settings.json 开启 allow_write 后重启客户端。")
        if len(role) > 2000:
            raise ValueError("角色说明最多 2000 字。")
        model, effort = options(provider, model, effort)
        if desktop is None:
            desktop = provider in self.auto_desktop
        with self.connect(True) as db:
            self.project(db, project)
            if db.execute('SELECT 1 FROM sessions WHERE project=? AND name=?', (project, name)).fetchone():
                raise ValueError("该项目已有同名会话。继续任务请直接调用 run_tasks。")
            db.execute("""INSERT INTO sessions(project,name,provider,access,role,model,effort,desktop)
                          VALUES(?,?,?,?,?,?,?,?)""", (project, label(name), provider, access, role, model, effort, desktop))
        return dict(project=project, session=name, provider=provider, access=access,
                    ready=self.ready(provider), model=model, effort=effort, desktop=desktop)

    def configure(self, project, name, model=None, effort=None, reset=False):
        with self.connect(True) as db:
            self.project(db, project)
            row = required(db.execute("SELECT * FROM sessions WHERE project=? AND name=?",
                                      (project, name)).fetchone(), "会话")
            if not reset:
                model = row["model"] if model is None else model
                effort = row["effort"] if effort is None else effort
            model, effort = options(row['provider'], model, effort)
            db.execute('UPDATE sessions SET model=?,effort=? WHERE project=? AND name=?',
                       (model, effort, project, name))
        return dict(project=project, session=name, provider=row['provider'], model=model, effort=effort)

    def ready(self, provider):
        cmd = self.commands[provider]
        if not cmd or not Path(cmd[0]).is_file():
            return False
        if len(cmd) > 1 and Path(cmd[0]).name.lower() == 'node.exe':
            return Path(cmd[1]).is_file()
        return True

    @staticmethod
    def expire(db):
        now = time.time()
        db.execute("""UPDATE tasks SET status='failed', finished=?, live_text=NULL,
                   error='工作进程失联，未自动重试。请检查本机进程及项目改动。'
                   WHERE status IN ('queued','running') AND heartbeat<?""", (now, now - LEASE))

    def submit(self, project, assignments):
        if not 1 <= len(assignments) <= MAX_GROUP:
            raise ValueError("每次提交 1–8 项任务。")
        jobs = []
        with self.connect(True) as db:
            self.project(db, project)
            self.expire(db)
            count = db.execute("SELECT count(*) FROM tasks WHERE status IN ('queued','running')").fetchone()[0]
            if count + len(assignments) > 24:
                raise ValueError("当前队列已满，请等待后再提交。")
            for assignment in assignments:
                session, prompt, model, effort = Request(*assignment)
                if not prompt.strip() or len(prompt) > 80000:
                    raise ValueError("任务不能为空或超过 80000 字。")
                row = required(db.execute('SELECT * FROM sessions WHERE project=? AND name=?',
                                          (project, session)).fetchone(), '会话 ' + session)
                if not self.ready(row['provider']):
                    raise ValueError(row['provider'] + " CLI 未找到，请安装、登录并重新运行安装程序。")
                if row['access'] == 'write' and not self.write:
                    raise ValueError("此安装已关闭写入。")
                # Freeze each request at submission, including queued follow-ups.
                model, effort = options(row['provider'], row['model'] if model is None else model,
                                        row['effort'] if effort is None else effort)
                now = time.time()
                task = uuid.uuid4().hex
                db.execute("""INSERT INTO tasks(id,project,session,prompt,status,created,heartbeat,model,effort)
                              VALUES(?,?,?,?,'queued',?,?,?,?)""",
                           (task, project, session, prompt, now, now, model, effort))
                jobs.append(dict(id=task, session=session, provider=row['provider'], model=model, effort=effort))
        for job in jobs:
            try:
                spawn(self.home, job['id'], self.roots[0] if self.mode == 'session' else None)
            except OSError as exc:
                self.finish(job['id'], 'failed', error=f'启动工作进程失败：{exc}')
        return {'project': project, 'tasks': jobs}

    def claim(self, task):
        """One transaction across all MCP clients. Writers form an exclusive barrier."""
        with self.connect(True) as db:
            self.expire(db)
            rows = db.execute("""SELECT t.id,t.project,t.session,t.status,s.access,p.path
                FROM tasks t JOIN sessions s ON s.project=t.project AND s.name=t.session
                JOIN projects p ON p.name=t.project
                WHERE t.status IN ('queued','running') ORDER BY t.seq""").fetchall()
            current = next((r for r in rows if r['id'] == task), None)
            if not current or current['status'] != 'queued':
                return None
            now = time.time()
            db.execute("UPDATE tasks SET heartbeat=? WHERE id=?", (now, task))
            if sum(row['status'] == 'running' for row in rows) >= self.parallel:
                return False
            for row in rows:
                if row['id'] == task:
                    break
                if row['project'] == current['project'] and row['session'] == current['session']:
                    return False
                if 'write' in (row['access'], current['access']):
                    other, here = Path(row['path']), Path(current['path'])
                    if other.is_relative_to(here) or here.is_relative_to(other):
                        return False
            db.execute("UPDATE tasks SET status='running',started=? WHERE id=?", (now, task))
            return dict(db.execute("""SELECT t.*,s.provider,s.role,s.thread_id,s.access,s.desktop
                FROM tasks t JOIN sessions s ON s.project=t.project AND s.name=t.session
                WHERE t.id=?""", (task,)).fetchone())

    def heartbeat(self, task, live_text=None):
        with self.connect(True) as db:
            return db.execute("""UPDATE tasks SET heartbeat=?, live_text=coalesce(?,live_text)
                               WHERE id=? AND cancel=0 AND status='running'""",
                              (time.time(), live_text, task)).rowcount == 1

    def desktop_status(self, job, status, thread=None):
        with self.connect(True) as db:
            db.execute("""UPDATE sessions SET desktop_status=?,thread_id=coalesce(thread_id,?)
                          WHERE project=? AND name=?""", (status, thread, job['project'], job['session']))

    def finish(self, task, status, result=None, error=None, thread=None):
        with self.connect(True) as db:
            row = db.execute('SELECT * FROM tasks WHERE id=?', (task,)).fetchone()
            if not row or row['status'] not in BUSY:
                return
            if row['cancel']:
                status, result, error = 'cancelled', None, None
            if thread and status == 'succeeded':
                db.execute("UPDATE sessions SET thread_id=? WHERE project=? AND name=?",
                           (thread, row['project'], row['session']))
            db.execute("UPDATE tasks SET status=?,result=?,error=?,finished=?,live_text=NULL WHERE id=?",
                       (status, result, error, time.time(), task))

    def live(self, project, session=None):
        """Bounded read-only feed. Never expose raw CLI stream events to the UI."""
        with self.connect() as db:
            self.project(db, project)
            if session is not None:
                required(db.execute("SELECT 1 FROM sessions WHERE project=? AND name=?",
                                    (project, session)).fetchone(), "会话")
            rows = db.execute("""SELECT t.id,t.seq,t.session,s.provider,t.model,t.effort,t.status,
                         t.created,t.started,t.finished,t.heartbeat,t.cancel AS cancel_requested,
                         substr(t.prompt,1,300) AS prompt, length(t.prompt) AS prompt_length,
                         CASE WHEN t.status='running' THEN t.live_text
                              WHEN t.status='succeeded' THEN substr(t.result,1,2400) END AS reply,
                         length(t.result) AS result_length
                         FROM tasks t JOIN sessions s ON s.project=t.project AND s.name=t.session
                         WHERE t.project=? AND (? IS NULL OR t.session=?)
                         ORDER BY (t.status='running') DESC,(t.status='queued') DESC,t.seq DESC
                         LIMIT 8""", (project, session, session))
            tasks = [dict(r) for r in rows]
        for row in tasks:
            if row['status'] in BUSY and row['heartbeat'] < time.time() - LEASE:
                row['status'] = 'offline'
        return dict(project=project, session=session, tasks=tasks,
                    active=any(t['status'] in BUSY for t in tasks), updated=time.time())

    def cancel(self, project, task):
        with self.connect(True) as db:
            self.project(db, project)
            self.expire(db)
            row = required(db.execute('SELECT status FROM tasks WHERE project=? AND id=?',
                                      (project, task)).fetchone(), '任务')
            if row['status'] == 'queued':
                db.execute("UPDATE tasks SET status='cancelled',finished=? WHERE id=?", (time.time(), task))
            elif row['status'] == 'running':
                db.execute('UPDATE tasks SET cancel=1 WHERE id=?', (task,))
        return self.results(project, [task], 0)['tasks'][0]

    def results(self, project, ids, size, offset=0, part='result'):
        if not 1 <= len(ids) <= MAX_GROUP or len(ids) != len(set(ids)):
            raise ValueError("请给出 1–8 个不重复的任务 ID。")
        if part not in ('prompt', 'result'):
            raise ValueError("只能读取 prompt 或 result。")
        with self.connect(True) as db:
            self.project(db, project)
            self.expire(db)
            tasks = []
            for task in ids:
                row = required(db.execute(f"""SELECT t.id,t.session,s.provider,t.model,t.effort,t.status,
                        s.desktop_status,
                        t.cancel AS cancel_requested,t.error,t.created,t.started,t.finished,
                        length(t.{part}) AS characters,substr(t.{part},?,?) AS {part}
                        FROM tasks t JOIN sessions s ON s.project=t.project AND s.name=t.session
                        WHERE t.project=? AND t.id=?""", (offset+1, size, project, task)).fetchone(), '任务')
                item = dict(row)
                if (item['characters'] or 0) > size + offset:
                    item['next_offset'] = size + offset
                tasks.append(item)
        counts = {s: sum(t['status'] == s for t in tasks) for s in sorted({t['status'] for t in tasks})}
        return dict(project=project, done=not any(s in counts for s in BUSY), counts=counts, tasks=tasks)


# Keep Python's process handles until polled. Stdio must never leak into a child.
_workers = []


def spawn(home, task, workspace=None):
    _workers[:] = [p for p in _workers if p.poll() is None]
    opts = (dict(creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
            if os.name == 'nt' else dict(start_new_session=True))
    cmd = [sys.executable, '-I', str(HERE / 'worker.py'), str(home), task]
    if workspace is not None:
        cmd.append(str(workspace))
    _workers.append(subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        cwd=HERE, close_fds=True, **opts))
