"""Additional stdlib-only checks, runnable via python -m unittest -v."""
from contextlib import redirect_stdout
from argparse import Namespace
from io import StringIO
import json
import subprocess
import uuid
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import time
import tomllib
import unittest
from unittest.mock import patch

import backend
import desktop
import install
import worker


class DispatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='test local ')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / 'service'
        self.home.mkdir()
        self.allowed = self.root / '允许'
        self.allowed.mkdir()
        self.project = self.allowed / '项目'
        self.project.mkdir()
        self.cfg = {'roots': [str(self.allowed)], 'auto_desktop': [], 'codex': [sys.executable], 'claude': [sys.executable]}
        self.settings = self.home / 'settings.json'
        self.settings.write_text(json.dumps(self.cfg))
        self.s = backend.Store(self.home)
        self.s.init()
        self.s.register('a', self.project)
        self.s.create('a', 'writer', 'codex', 'read', '')

    def test_config_backup_idempotent_and_conflict(self):
        win = PureWindowsPath("C:/Users/张 三/it's mine")
        files = install.snippets(win / 'python.exe', win / 'server.py')
        self.assertIn("it''s mine", files['powershell.txt'])
        for kind, filename, old, parse in [
            ('mcpServers', 'claude-desktop.json', '{"mcpServers":{"old":{"command":"x"}}}', json.loads),
            ('mcp_servers', 'codex.toml', '[mcp_servers.old]\ncommand = "x"\n', tomllib.loads),
        ]:
            config = self.root / filename
            config.write_text(old)
            with redirect_stdout(StringIO()):
                install.merge(config, kind, files[filename])
                install.merge(config, kind, files[filename])
            backup, = self.root.glob(filename + '.*.bak')
            self.assertEqual(backup.read_text(), old)
            text = config.read_text(encoding='utf-8')
            data = parse(text)[kind]
            self.assertEqual(data['old']['command'], 'x')
            self.assertEqual(data['team_dispatch']['args'], ['-I', str(win / 'server.py')])
            with self.assertRaises(ValueError):
                install.merge(config, kind, files[filename].replace('server.py', 'new.py'))
            self.assertEqual(config.read_text(encoding='utf-8'), text)

    def test_npm_and_native_discovery(self):
        node = self.root / 'node.exe'
        node.touch()
        shim = self.root / 'codex.cmd'
        shim.touch()
        self.assertEqual(backend.windows_cli("codex", [self.root]), [])
        js = self.root / 'node_modules/@openai/codex/bin/codex.js'
        js.parent.mkdir(parents=True)
        js.touch()
        self.assertEqual(backend.windows_cli("codex", [self.root]), [str(node), str(js)])
        native = self.root / 'claude.exe'
        native.touch()
        self.assertEqual(backend.windows_cli('claude', [self.root]), [str(native)])

    def test_boundaries(self):
        with self.assertRaises(ValueError):
            self.s.create('a', 'other', 'codex', 'write', '')
        with self.assertRaises(ValueError):
            self.s.register('b', self.allowed / '..' / 'service')
        with self.assertRaises(ValueError):
            self.s.register('b', self.allowed)
        try:
            link = self.allowed / 'escape'
            link.symlink_to(self.home, target_is_directory=True)
        except OSError:
            return
        with self.assertRaises(ValueError):
            self.s.register('c', link)

    def test_follow_session_upgrade_and_new_wizard(self):
        before = self.settings.read_bytes()
        args = Namespace(root=None, follow_session=False, wizard=True, allow_write=None)
        with patch.object(install, 'HERE', self.home), redirect_stdout(StringIO()):
            with patch('builtins.input', side_effect=['', '', '', '']):
                self.assertEqual(install.configure(args)['project_mode'], 'fixed')
            with patch('builtins.input', side_effect=['auto', '', '', '']):
                self.assertEqual(install.configure(args)['project_mode'], 'session')
                self.assertEqual(args.clients, 'coding')
            install.follow_session(self.settings)
            install.follow_session(self.settings)
            backup, = self.home.glob('settings.json.*.bak')
            self.assertEqual(backup.read_bytes(), before)
            self.assertEqual(json.loads(self.settings.read_text(encoding='utf-8')),
                             dict(self.cfg, project_mode='session'))
            with patch.object(install, 'HERE', self.root / 'fresh'), patch('builtins.input', side_effect=['']*4):
                cfg = install.configure(args)
                self.assertEqual(cfg['project_mode'], 'session')
                self.assertFalse(cfg['allow_write'])
                self.assertEqual(args.clients, 'coding')
            with patch('builtins.input', side_effect=[str(self.allowed), '', '', '']):
                self.assertEqual(install.configure(args)['project_mode'], 'fixed')

    def test_workspace_mapping_and_task_binding(self):
        self.settings.write_text(json.dumps(dict(self.cfg, project_mode='session', roots=['missing'])))
        base = backend.Store(self.home)
        with self.assertRaises(ValueError):
            base.projects()
        for invalid in [Path(self.project.anchor), self.home, self.root, Path.home()]:
            with self.assertRaises(ValueError):
                base.for_workspace(invalid, 'startup_cwd')
        a = base.for_workspace(self.project, 'startup_cwd')
        self.assertEqual(a.current_project, 'a')
        self.assertEqual(a.projects(), [dict(name='a', path=str(self.project))])
        with self.assertRaises(ValueError):
            a.register('other', self.allowed)
        with self.assertRaises(ValueError):
            base.for_workspace(self.allowed, 'queued', expected_project='a')
        for i in (1, 2):
            path = self.root / str(i) / '同名+项目'
            path.mkdir(parents=True)
        b = base.for_workspace(self.root / '1' / '同名+项目', 'mcp_roots')
        c = base.for_workspace(self.root / '2' / '同名+项目', 'mcp_roots')
        self.assertNotEqual(b.current_project, c.current_project)
        self.assertEqual(base.for_workspace(c.roots[0], 'startup_cwd').current_project, c.current_project)
        self.assertEqual(base.roots, [])
        with self.assertRaises(ValueError):
            b.live(c.current_project)
        with patch.object(backend, 'spawn') as spawn:
            task = a.submit('a', [('writer', 'x')])['tasks'][0]['id']
            spawn.assert_called_once_with(self.home, task, self.project)

    def test_nested_projects_serialize_writers(self):
        self.settings.write_text(json.dumps(dict(self.cfg, project_mode='session', allow_write=True)))
        base = backend.Store(self.home)
        a = base.for_workspace(self.project, 'startup_cwd')
        parent = base.for_workspace(self.allowed, 'mcp_roots')
        parent.create(parent.current_project, 'edit', 'codex', 'write', '')
        with patch.object(backend, 'spawn'):
            first = a.submit('a', [('writer', 'read')])['tasks'][0]['id']
            second = parent.submit(parent.current_project, [('edit', 'edit')])['tasks'][0]['id']
            last = a.submit('a', [('writer', 'read')])['tasks'][0]['id']
        self.assertTrue(a.claim(first))
        self.assertFalse(parent.claim(second))
        a.finish(first, 'succeeded')
        self.assertTrue(parent.claim(second))
        self.assertFalse(a.claim(last))
        parent.finish(second, 'succeeded')
        self.assertTrue(a.claim(last))

    def test_root_uris(self):
        for drive in ['D:', 'D%3A']:
            self.assertEqual(backend.root_from_uri(f'file:///{drive}/A%20B/%E9%A1%B9%E7%9B%AE%23', windows=True),
                             'D:/A B/项目#')
        for bad in ['file://other/share/path', 'file:////other/share', 'https://example.org/', 'file:///D:/p?x']:
            with self.assertRaises(ValueError):
                backend.root_from_uri(bad, windows=True)

    def test_child_project_environment(self):
        old = dict(CODEX_THREAD_ID='old', CLAUDE_PROJECT_DIR='elsewhere', PWD='elsewhere')
        with patch.dict('os.environ', old):
            env = desktop._process_args(self.project)['env']
            self.assertNotIn('CODEX_THREAD_ID', env)
            self.assertEqual(env['PWD'], str(self.project))
            self.assertEqual(env['CLAUDE_PROJECT_DIR'], str(self.project))

    def test_lease_no_auto_retry(self):
        with patch.object(backend, 'spawn'):
            task = self.s.submit('a', [('writer', 'x')])['tasks'][0]['id']
        self.s.claim(task)
        with self.s.connect(True) as db:
            db.execute('UPDATE tasks SET heartbeat=0')
        self.assertEqual(self.s.results('a', [task], 1)['counts'], {'failed': 1})
        self.assertFalse(self.s.heartbeat(task))
        self.assertIsNone(self.s.claim(task))

    def test_legacy_upgrade_and_queued_options(self):
        with patch.object(backend, 'spawn'):
            old = self.s.submit('a', [('writer', '旧任务')])['tasks'][0]['id']
            self.s.finish(old, 'succeeded', result='旧回复')
            with self.s.connect(True) as db:
                for table in ('sessions', 'tasks'):
                    for column in ('model', 'effort'):
                        db.execute(f'ALTER TABLE {table} DROP COLUMN {column}')
                db.execute('ALTER TABLE sessions DROP COLUMN desktop')
                db.execute('ALTER TABLE sessions DROP COLUMN desktop_status')
            self.s.init()
            self.s.init()
            original = self.s.results('a', [old], 100)['tasks'][0]
            self.assertEqual(original['result'], '旧回复')
            self.assertIsNone(original['model'])
            self.s.configure('a', 'writer', model='mock-codex', effort='high')
            task = self.s.submit('a', [('writer', 'x')])['tasks'][0]['id']
            self.s.configure('a', 'writer', reset=True)
            job = self.s.claim(task)
            self.assertEqual((job['model'], job['effort']), ('mock-codex', 'high'))
            current = self.s.submit('a', [('writer', 'y')])['tasks'][0]
            self.assertEqual((current['model'], current['effort']), (None, None))

    def test_claude_handoff_version_and_args(self):
        tid = str(uuid.uuid4())
        with patch('desktop.subprocess.run') as run:
            run.return_value = subprocess.CompletedProcess([], 0, b'2.1.284 (Claude Code)', b'')
            with self.assertRaisesRegex(RuntimeError, '2.1.285'):
                desktop.claude_desktop(self.s, self.project, tid)
            self.assertEqual(run.call_count, 1)
            run.return_value = subprocess.CompletedProcess([], 0, b'2.1.347 (Claude Code)', b'')
            desktop.claude_desktop(self.s, self.project, tid)
            self.assertEqual(run.call_args.args[0][1:], ['--desktop', '--resume', tid])
            self.assertEqual(run.call_args.kwargs['cwd'], self.project)

    def test_codex_snapshot_is_opt_in(self):
        original, fork = str(uuid.uuid4()), str(uuid.uuid4())
        def reply(method, args):
            return {'thread/read': {'thread': {'id': original, 'source': 'exec'}},
                    'thread/fork': {'thread': {'id': fork}},
                    'threadSection/list': {'data': [{'name': 'Team Dispatch', 'id': 'group'}]},
                    'thread/name/set': {}, 'thread/section/move': {}}[method]
        with patch('desktop._app_server') as context:
            rpc = context.return_value.__enter__.return_value
            rpc.side_effect = reply
            args = self.s, self.project, 'a', 'writer', 'read', original
            with self.assertRaisesRegex(ValueError, 'copy_existing'):
                desktop.codex_thread(*args)
            self.assertEqual(rpc.call_count, 1)
            copied = desktop.codex_thread(*args, copy_existing=True)
            self.assertTrue(copied['copied'])
            self.assertEqual(copied['thread_id'], fork)

    def test_automatic_desktop_defaults(self):
        self.cfg.pop('auto_desktop', None)
        self.settings.write_text(json.dumps(self.cfg))
        defaults = backend.Store(self.home)
        self.assertTrue(defaults.create('a','new A','codex','read','')['desktop'])
        self.assertTrue(defaults.create('a','new B','claude','read','')['desktop'])
        self.cfg['auto_desktop'] = ['codex']
        self.settings.write_text(json.dumps(self.cfg))
        store = backend.Store(self.home)
        self.assertTrue(store.create('a','one','codex','read','')['desktop'])
        self.assertFalse(store.create('a','two','codex','read','',desktop=False)['desktop'])
        self.assertFalse(store.create('a','three','claude','read','')['desktop'])

    def test_sidebar_upgrade_preserves_other_preferences(self):
        before = self.settings.read_bytes()
        with redirect_stdout(StringIO()):
            install.enable_sidebar(self.settings)
            install.enable_sidebar(self.settings)
        backup, = self.home.glob('settings.json.*.bak')
        self.assertEqual(backup.read_bytes(), before)
        self.assertEqual(json.loads(self.settings.read_text(encoding='utf-8')),
                         dict(self.cfg, auto_desktop=['codex', 'claude']))

    def test_live_preview_only_public_text(self):
        preview = worker.ReplyPreview('claude')
        rows = [
            {'type': 'stream_event', 'event': {'type': 'content_block_delta',
                'delta': {'type': 'thinking_delta', 'thinking': 'PRIVATE'}}},
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'text': 'PRIVATE'}]}},
            {'type': 'assistant', 'parent_tool_use_id': 'nested', 'message': {
                'content': [{'type': 'text', 'text': 'PRIVATE'}]}},
        ]
        self.assertIsNone(preview.feed(b''.join(json.dumps(r).encode() + b'\n' for r in rows)))
        raw = json.dumps({'type':'stream_event', 'event':{'type':'content_block_delta',
            'delta':{'type':'text_delta','text':'你好'}}}, ensure_ascii=False).encode() + b'\n'
        self.assertIsNone(preview.feed(raw[:raw.index(b'\xe4')+1]))
        self.assertEqual(preview.feed(raw[raw.index(b'\xe4')+1:]), '你好')
        codex = worker.ReplyPreview('codex')
        self.assertIsNone(codex.feed(b'{"type":"item.completed","item":{"type":"reasoning","text":"PRIVATE"}}\n'))
        self.assertEqual(codex.feed(b'{"type":"item.completed","item":{"type":"agent_message","text":"OK"}}\n'), 'OK')

    def test_revoked_project_not_visible(self):
        with patch.object(backend, 'spawn'):
            task = self.s.submit('a', [('writer', '旧项目')])['tasks'][0]['id']
        other = self.root / 'other'
        other.mkdir()
        self.cfg['roots'] = [str(other)]
        self.settings.write_text(json.dumps(self.cfg))
        restricted = backend.Store(self.home)
        self.assertEqual(restricted.projects(), [])
        with self.assertRaises(ValueError):
            restricted.results('a', [task], 200)
        with self.assertRaises(ValueError):
            restricted.submit('a', [('writer', 'test')])

    def test_fail_closed_on_invalid_thread(self):
        with self.assertRaises(ValueError):
            worker.parse_result('claude', '{"result":"unexpected","session_id":"--last"}', None)
        with self.assertRaises(ValueError):
            worker.parse_result('codex', '{"type":"turn.failed","error":"bad"}', None)

    def test_timeout(self):
        self.cfg['timeout_seconds'] = 1
        self.cfg['codex'] = [sys.executable, '-I', str(backend.HERE / 'check.py'), '--stub', 'codex']
        self.settings.write_text(json.dumps(self.cfg))
        folder = self.allowed / '示例 B'
        folder.mkdir()
        self.s.register('timeout', folder)
        self.s.create('timeout', 'x', 'codex', 'read', '')
        task = self.s.submit('timeout', [('x', 'WAIT_FOR_CANCEL')])['tasks'][0]['id']
        for i in range(100):
            data = self.s.results('timeout', [task], 1)
            if data['done']:
                break
            time.sleep(.1)
        self.assertEqual(data['counts'], {'failed': 1})
        self.assertIn('TimeoutError', data['tasks'][0]['error'])
        for proc in backend._workers:
            proc.wait(timeout=5)
