"""Local end-to-end smoke test. Never launches a real model or reads user data."""
import asyncio
from contextlib import AsyncExitStack
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent


def fake_cli(provider, args):
    def flag(key):
        return args[args.index(key) + 1]

    if provider == 'codex' and args[0] == 'app-server':
        for line in sys.stdin.buffer:
            req = json.loads(line)
            if 'id' not in req:
                continue
            method = req['method']
            replies = {
                'initialize': {},
                'model/list': {'data': [{'id': 'mock-codex', 'isDefault': True,
                                         'supportedReasoningEfforts': [{'reasoningEffort': 'high'}]}]},
                'thread/start': {'thread': {'id': str(uuid.uuid4())}},
                'thread/name/set': {},
                'threadSection/list': {'data': [{'id': 'abc', 'name': 'Team Dispatch'}]},
                'thread/section/move': {},
            }
            print(json.dumps(dict(id=req['id'], result=replies[method])), flush=True)
        return
    if provider == 'claude' and args == ['--version']:
        print('2.1.285 (Claude Code)')
        return
    if provider == 'claude' and args[:2] == ['--desktop', '--resume']:
        assert str(uuid.UUID(args[2])) == args[2]
        assert len(args) == 3
        return
    body = sys.stdin.buffer.read().decode('utf-8')
    assert Path.cwd().name in ('示例 A', '示例 B')
    if 'WAIT_FOR_CANCEL' in body:
        time.sleep(45)
    if 'LIVE_PREVIEW' in body:
        for kind, content in [('thinking_delta', {'thinking':'private'}), ('text_delta', {'text':'公开片段'})]:
            print(json.dumps({'type':'stream_event','event':{
                'type':'content_block_delta','delta':{'type':kind, **content}}}),flush=True)
        time.sleep(2)
    if 'TEST_FAILURE' in body and 'JSON' not in body:
        sys.exit('mock failure')
    if 'SLOW_TASK' in body:
        time.sleep(1)
    if provider == 'codex':
        assert args[0] == 'exec' and '--json' in args and args[-1] == '-'
        assert flag('-s') == ('workspace-write' if 'WRITE_TEST' in body else 'read-only')
        assert 'mcp_servers.team_dispatch={command="unused",enabled=false}' in args
        resume = 'resume' in args
        thread = args[-2] if resume else str(uuid.uuid4())
    else:
        assert '-p' in args and flag('--output-format') == 'stream-json' and '--strict-mcp-config' in args
        assert '--verbose' in args and '--include-partial-messages' in args
        assert 'Bash' not in flag('--tools')
        resume = '--resume' in args
        thread = flag('--resume' if resume else '--session-id')
    answer = ('续聊' if resume else '首次') + f' {provider} {thread} ' + body
    if 'CHECK_DIR' in body:
        answer += ' CWD=' + str(Path.cwd())
    if '--model' in args:
        answer += ' MODEL=' + flag('--model')
    if '--effort' in args:
        answer += ' EFFORT=' + flag('--effort')
    for arg in args:
        if arg.startswith('model_reasoning_effort='):
            answer += ' EFFORT=' + json.loads(arg.split('=', 1)[1])
    if 'LONG_TEST' in body:
        answer += '好' * 15000
    if provider == 'codex':
        print(json.dumps({'type': 'thread.started', 'thread_id': thread}))
        print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': answer}}))
        print(json.dumps({'type': 'turn.completed'}))
    else:
        print(json.dumps({'type': 'result', 'subtype': 'success', 'session_id': thread, 'result': answer}))


async def connect(stack, home, *, cwd=None, roots=None, client_name='codex-mcp-client'):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import Implementation, ListRootsResult, Root

    async def list_roots(context):
        return ListRootsResult(roots=[Root(uri=p.as_uri()) for p in roots])

    params = StdioServerParameters(command=sys.executable,
                                  args=['-I', str(HERE / 'server.py'), str(home)], cwd=cwd)
    r, w = await stack.enter_async_context(stdio_client(params))
    client = await stack.enter_async_context(ClientSession(
        r, w, list_roots_callback=list_roots if roots is not None else None,
        client_info=Implementation(name=client_name, version='1.0')))
    connected = await client.initialize()
    assert '优先使用 team_dispatch' in connected.instructions
    assert 'dispatch_to_peer' in connected.instructions
    tools = await client.list_tools()
    assert {'dispatch_to_peer', 'create_session', 'run_tasks', 'summarize_tasks',
            'collect_results'} <= {t.name for t in tools.tools}
    watch = next(tool for tool in tools.tools if tool.name == 'watch_project')
    resource = await client.read_resource(watch.meta['ui']['resourceUri'])
    assert resource.contents[0].mimeType == 'text/html;profile=mcp-app'
    assert 'ui/initialize' in resource.contents[0].text

    async def call(tool, fail=False, **kwargs):
        if cwd is None and tool not in ('list_projects', 'list_codex_models'):
            kwargs.setdefault('project', '项目一')
        res = await client.call_tool(tool, kwargs)
        if res.isError != fail:
            raise AssertionError((tool, res.content))
        if not fail:
            return res.structuredContent or json.loads(res.content[0].text)
    return call


async def session_smoke(home, projs, settings):
    first, second = projs / '示例 A', projs / '示例 B'
    settings.update(project_mode='session', roots=[str(projs / '已移走')])
    (home / 'settings.json').write_text(json.dumps(settings), encoding='utf-8')
    async with AsyncExitStack() as stack:
        a = await connect(stack, home, cwd=first)
        roots = [second]
        b = await connect(stack, home, cwd=first, roots=roots, client_name='claude-code')
        aa, bb = await asyncio.gather(a('list_projects'), b('list_projects'))
        assert aa['source'] == 'startup_cwd' and aa['current_project'] == '项目一'
        assert bb['source'] == 'mcp_roots' and bb['current_project'] == '项目二'
        assert aa['default_peer'] == 'claude' and bb['default_peer'] == 'codex'
        assert aa['preferred_dispatch'] == bb['preferred_dispatch'] == 'team_dispatch'
        for info, folder in [(aa, first), (bb, second)]:
            assert info['current_path'] == str(folder) and info['roots'] == [str(folder)]
            assert info['projects'] == [dict(name=info['current_project'], path=str(folder))]
        await a('register_project', project='其他', path=str(second), fail=True)
        await a('read_history', project='项目二', fail=True)
        await b('list_sessions', project='项目一', fail=True)
        await b('create_session', session='同名会话', provider='codex')
        await a('create_session', session='同名会话', provider='claude')
        jobs = [dict(session='同名会话', prompt='CHECK_DIR')]
        task_a, task_b = await asyncio.gather(a('run_tasks', assignments=jobs), b('run_tasks', assignments=jobs))
        id_a, id_b = task_a['tasks'][0]['id'], task_b['tasks'][0]['id']
        roots[:] = [first]
        await b('read_result', task_id=id_b, fail=True)
        result = (await b('collect_results', task_ids=[id_a], wait_seconds=15))['tasks'][0]
        assert result['provider'] == 'claude' and 'CWD=' + str(first) in result['result'], result
        roots[:] = [second]
        result = (await b('collect_results', task_ids=[id_b], wait_seconds=15))['tasks'][0]
        assert result['provider'] == 'codex' and 'CWD=' + str(second) in result['result'], result
        roots[:] = [first]
        before = await a('list_sessions')
        await a('dispatch_to_peer', prompt='   ', fail=True)
        await b('dispatch_to_peer', prompt='test', session='写入', fail=True)
        await a('dispatch_to_peer', prompt='test', session='开发', fail=True)
        await a('dispatch_to_peer', prompt='test', project='项目二', fail=True)
        await b('dispatch_to_peer', prompt='test', model='--other', fail=True)
        assert before == await b('list_sessions')
        to_claude, to_codex = await asyncio.gather(
            a('dispatch_to_peer', prompt='请 Claude 复核', model='opus', effort='high'),
            b('dispatch_to_peer', prompt='请 Codex 复核'))
        assert to_claude['provider'] == 'claude' and to_codex['provider'] == 'codex'
        assert to_claude['via'] == to_codex['via'] == 'team_dispatch'
        assert to_claude['client'] == 'codex-mcp-client' and to_codex['client'] == 'claude-code'
        ids = [to_claude['task_id'], to_codex['task_id']]
        rows = (await a('collect_results', task_ids=ids, wait_seconds=15))['tasks']
        assert all(t['status'] == 'succeeded' for t in rows), rows
        assert 'MODEL=opus EFFORT=high' in rows[0]['result']
        for caller, job in [(b, to_claude), (a, to_codex)]:
            history = (await caller('read_history', session=job['session']))['turns']
            assert len(history) == 1 and history[0]['id'] == job['task_id']
            assert history[0]['provider'] == job['provider']
        again = await a('dispatch_to_peer', prompt='继续', session=to_claude['session'])
        row = (await b('collect_results', task_ids=[again['task_id']], wait_seconds=15))['tasks'][0]
        assert '续聊 claude' in row['result'] and row['effort'] is None and row['model'] is None
        print('PASS  preferred peer dispatch in both directions, shared history, read-only resume and overrides')
        roots[:] = [first, second]
        await b('list_projects', fail=True)
        roots.clear()
        await b('list_projects', fail=True)
        roots[:] = [home]
        await b('list_projects', fail=True)
        unknown = await connect(stack, home, cwd=first, client_name='other-desktop')
        await unknown('list_projects', fail=True)
        other = await connect(stack, home, cwd=first, roots=[first], client_name='other-desktop')
        assert (await other('list_projects'))['default_peer'] is None
        await other('dispatch_to_peer', prompt='no guessing', fail=True)
        print('PASS  session folders from MCP roots and cwd, isolation, switching, queued paths and missing roots')


async def smoke():
    with tempfile.TemporaryDirectory(prefix='dispatch checks ') as temp:
        root = Path(temp).resolve()
        home = root / '配置'
        home.mkdir()
        projs = root / 'projects'
        for folder in ('示例 A', '示例 B'):
            (projs / folder).mkdir(parents=True)
        settings = dict(roots=[str(projs)], allow_write=True, timeout_seconds=35, auto_desktop=[])
        for p in ('codex', 'claude'):
            settings[p] = [sys.executable, '-I', str(HERE / 'check.py'), '--stub', p]
        (home / 'settings.json').write_text(json.dumps(settings), encoding='utf-8')
        async with AsyncExitStack() as stack:
            a = await connect(stack, home)
            b = await connect(stack, home)
            await a('register_project', path=str(root), fail=True)
            await a('register_project', path=str(projs / '示例 A'))
            await a('register_project', project='项目二', path=str(projs / '示例 B'))
            assert len((await b('list_projects'))['projects']) == 2
            assert (await a('list_codex_models'))['models'][0]['efforts'] == ['high']
            await a('create_session', session='开发', provider='codex', role='开发者',
                    model='mock-codex', effort='high')
            await b('create_session', session='评审', provider='claude', model='opus', effort='high')
            await b('create_session', session='写入', provider='codex', access='write')
            await b('create_session', session='开发', provider='claude', fail=True)
            await b('create_session', project='项目二', session='开发', provider='codex')
            await a('run_tasks', assignments=[dict(session='开发', prompt='rollback'),
                                             dict(session='未知', prompt='rollback')], fail=True)
            assert not (await a('list_tasks'))['tasks']

            async def submit(client, *pairs):
                group = await client('run_tasks', assignments=[dict(session=s, prompt=p) for s, p in pairs])
                return [t['id'] for t in group['tasks']]

            async def wait(ids):
                data = await b('collect_results', task_ids=ids, wait_seconds=20)
                assert data['done'], data
                return data['tasks']

            special = "中文 & echo %PATH% | $x ; '引号'\n下一行"
            ids = await submit(a, ('开发', special), ('评审', '请评审'))
            first = await wait(ids)
            assert all(t['status'] == 'succeeded' for t in first), first
            assert special in first[0]['result'] and '首次 claude' in first[1]['result']
            assert 'MODEL=mock-codex EFFORT=high' in first[0]['result']
            assert 'MODEL=opus EFFORT=high' in first[1]['result']
            await a('configure_session', session='评审', effort='minimal', fail=True)
            await b('configure_session', session='开发', model='--other', fail=True)
            await a('configure_session', session='评审', effort='medium')
            await a('read_result', project='项目二', task_id=ids[0], fail=True)
            await b('summarize_tasks', session='写入', task_ids=ids, fail=True)
            threads = {s['name']: s['thread_id'] for s in (await b('list_sessions'))['sessions']}
            assert threads['开发'] and threads['评审'] and threads['开发'] != threads['评审']
            override = await b('run_tasks', assignments=[
                dict(session='开发', prompt='跟进', effort='xhigh'),
                dict(session='评审', prompt='复核', model='sonnet', effort='low')])
            second = await wait([t['id'] for t in override['tasks']])
            assert 'MODEL=mock-codex EFFORT=xhigh' in second[0]['result']
            assert 'MODEL=sonnet EFFORT=low' in second[1]['result']
            page = await a('read_history', limit=2)
            assert [(r['provider'], r['prompt']) for r in page['turns']] == [('codex', '跟进'), ('claude', '复核')]
            older = await b('read_history', before=page['next_before'])
            assert older['turns'][0]['prompt'] == special and older['turns'][1]['effort'] == 'high'
            assert not (await a('read_history', project='项目二'))['turns']
            assert len((await b('read_history', session='评审'))['turns']) == 2
            for item in second:
                assert item['status'] == 'succeeded' and '续聊' in item['result'], item
                assert threads[item['session']] in item['result']
            summary = await a('summarize_tasks', session='评审', task_ids=ids)
            report = (await wait([summary['tasks'][0]['id']]))[0]
            assert all(i in report['result'] for i in ids)
            assert 'MODEL=opus EFFORT=medium' in report['result']
            assert 'MODEL=sonnet' not in report['result']
            print("PASS  model and effort defaults, per-task overrides, shared history with source labels")
            print("PASS  two MCP clients, project isolation, real subprocesses with mock CLIs, resume and summary")

            await a('create_session', session='侧栏', provider='codex', desktop=True)
            await b('create_session', session='接续', provider='claude', desktop=True)
            sidebar = await wait(await submit(a, ('侧栏', 'test'), ('接续', 'test')))
            assert 'Team Dispatch' in sidebar[0]['desktop_status'], sidebar
            assert 'Claude Desktop' in sidebar[1]['desktop_status'], sidebar
            assert '续聊 codex' in sidebar[0]['result']
            opened = await a('show_on_desktop', session='接续')
            assert opened['thread_id'] in sidebar[1]['result']
            print("PASS  local model discovery, sidebar setup and Claude handoff with simulated clients")

            ids = await submit(a, ('评审', 'LIVE_PREVIEW'))
            for _ in range(80):
                snap = await b('read_live', session='评审')
                if snap['active'] and snap['tasks'][0]['reply']:
                    break
                await asyncio.sleep(.1)
            assert snap['tasks'][0]['status'] == 'running' and snap['tasks'][0]['reply'] == '公开片段'
            assert not (await b('watch_project', project='项目二'))['tasks']
            final = (await wait(ids))[0]
            assert final['status'] == 'succeeded' and '公开片段' not in final['result']
            assert (await b('watch_project', session='评审'))['tasks'][0]['reply'] == final['result']
            print('PASS  live MCP app, cross-client streaming, filtering and final response')

            ids = await submit(b, ('开发', 'SLOW_TASK'), ('写入', 'WRITE_TEST'), ('评审', 'SLOW_TASK'))
            rows = await wait(ids)
            assert all(t['status'] == 'succeeded' for t in rows), rows
            assert rows[0]['finished'] <= rows[1]['started'] <= rows[1]['finished'] <= rows[2]['started']
            ids = await submit(a, ('开发', 'TEST_FAILURE'), ('评审', 'LONG_TEST'))
            bad, good = await wait(ids)
            assert bad['status'] == 'failed' and 'mock failure' in bad['error']
            assert good['status'] == 'succeeded' and good['next_offset'] == 12000
            tail = await a('read_result', task_id=ids[1], offset=good['next_offset'])
            assert len(tail['result']) + 12000 == good['characters']
            ids = await submit(a, ('开发', 'WAIT_FOR_CANCEL'), ('开发', '排队'))
            for _ in range(100):
                pending = await b('collect_results', task_ids=ids)
                if pending['tasks'][0]['status'] == 'running':
                    break
                await asyncio.sleep(.1)
            assert pending['counts'] == {'running': 1, 'queued': 1}
            await b('cancel_task', task_id=ids[1])
            await b('cancel_task', task_id=ids[0])
            assert all(t['status'] == 'cancelled' for t in await wait(ids))
            print("PASS  write serialization, partial failure, paging and cancellation")
            # The cancelled queued supervisor exits on its next poll.
            await asyncio.sleep(1)
        await session_smoke(home, projs, settings)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--stub']:
        fake_cli(sys.argv[2], sys.argv[3:])
    else:
        asyncio.run(smoke())
