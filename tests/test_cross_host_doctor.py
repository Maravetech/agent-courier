"""Cross-host contracts with mocked SSH and synthetic rollout records."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/courier/scripts/courier.py'
spec = importlib.util.spec_from_file_location('courier_cross_host_test', SCRIPT)
courier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(courier)


class CrossHostTest(TestCase):
    def remote(self, command, returncode=0):
        args = SimpleNamespace(cmd=command, app='codex', host='mac2', timeout=1)
        result = SimpleNamespace(returncode=returncode, stdout='remote output\n', stderr='remote error\n')
        out, err = io.StringIO(), io.StringIO()
        with patch.object(courier, 'machine_alias', return_value='mac2'), \
             patch.object(courier.subprocess, 'run', return_value=result) as ssh, \
             patch.object(courier.sys, 'argv', ['courier.py', '--host', 'mac2', command, 'key']), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = courier.remote_dispatch(args)
        self.assertEqual(ssh.call_count, 1)
        argv = ssh.call_args.args[0]
        self.assertEqual(argv[0], 'ssh')
        self.assertEqual(argv[5], 'mac2')
        self.assertIn(command, argv[6])
        self.assertEqual(ssh.call_args.kwargs['input'], SCRIPT.read_text(encoding='utf-8'))
        return code, out.getvalue(), err.getvalue()

    def test_remote_read_success_each_command(self):
        for command in ('find', 'status', 'verify', 'wait', 'watch'):
            with self.subTest(command=command):
                code, out, err = self.remote(command)
                self.assertEqual((code, out, err), (0, 'remote output\n', 'remote error\n'))

    def test_remote_read_ssh_failure_each_command(self):
        for command in ('find', 'status', 'verify', 'wait', 'watch'):
            with self.subTest(command=command):
                code, _, err = self.remote(command, 255)
                self.assertEqual(code, 6)
                self.assertIn('SSH 连接失败', err)

    def test_remote_read_missing_courier_equivalent(self):
        # Remote python/script execution fails; its exit status is preserved.
        code, _, err = self.remote('find', 1)
        self.assertEqual(code, 1)
        self.assertIn('remote error', err)

    def doctor(self, info=None, probe_code=0, probe_stdout=None):
        info = info or {'codex': '/bin/codex', 'app': True, 'cua': True,
                        'sessions': True, 'sandbox': 'workspace-write', 'courier': [('0.5.0', '0.5.0')]}
        probe = SimpleNamespace(returncode=probe_code,
                                stdout=json.dumps(info) if probe_stdout is None else probe_stdout,
                                stderr='probe failed')
        version = SimpleNamespace(returncode=0, stdout='codex 1.0\n', stderr='')
        out = io.StringIO()
        with patch.object(courier, 'machine_alias', return_value='mac2'), \
             patch.object(courier.subprocess, 'run', side_effect=[probe, version] if info['codex'] and probe_code == 0 and probe_stdout is None else [probe]) as ssh, \
             contextlib.redirect_stdout(out):
            code = courier.cmd_doctor(SimpleNamespace(host='mac2'))
        self.assertEqual(ssh.call_args_list[0].args[0][0], 'ssh')
        return code, out.getvalue()

    def test_doctor_all_pass_and_exit_zero(self):
        code, out = self.doctor()
        self.assertEqual(code, 0)
        for label in ('ssh', 'codex 路径', 'Codex App 运行', 'cua-driver', '会话目录可读', 'sandbox 配置', 'codex 版本', 'courier 缓存'):
            self.assertIn('PASS ' + label, out)

    def test_doctor_each_failed_or_warned_check(self):
        for key, label, expected_code, level in (
            ('codex', 'codex 路径', 1, 'FAIL'), ('app', 'Codex App 运行', 0, 'WARN'),
            ('cua', 'cua-driver', 0, 'WARN'), ('sessions', '会话目录可读', 1, 'FAIL'),
            ('courier', 'courier 缓存', 0, 'WARN')):
            with self.subTest(key=key):
                info = {'codex': '/bin/codex', 'app': True, 'cua': True,
                        'sessions': True, 'sandbox': 'workspace-write', 'courier': [('0.5.0', '0.5.0')]}
                info[key] = [] if key == 'courier' else ('' if key == 'codex' else False)
                code, out = self.doctor(info)
                self.assertEqual(code, expected_code)
                self.assertIn(level + ' ' + label, out)

    def test_doctor_ssh_and_invalid_response_exit_six(self):
        for kwargs in ({'probe_code': 255}, {'probe_stdout': 'not json'}):
            with self.subTest(kwargs=kwargs):
                code, out = self.doctor(**kwargs)
                self.assertEqual(code, 6)
                self.assertIn('FAIL ssh', out)


class WaitValidationTest(TestCase):
    def wait(self, mode, issue):
        sent = '【投递】Claude Code·0007 → Codex·00159\n\naction: x'
        reply = '【回复】Codex·00159 → Claude Code·0007\n方法：x\n证据链：y\n因果链：z'
        if issue == 'token':
            sent = sent.replace('Codex·00159', 'Codex·00160')
        elif issue == 'sections':
            reply = reply.split('\n')[0] + '\n正文'
        elif issue == 'header':
            reply = reply.replace('Codex·00159', 'Codex·00160')
        rows = [('2026-01-01', 'user', sent), ('2026-01-02', 'assistant', reply)]
        done = ('2026-01-03', 'task_complete')
        out, err = io.StringIO(), io.StringIO()
        args = SimpleNamespace(key='00159', text='action: x', since=None, timeout=0, interval=0, sections=mode)
        with patch.object(courier, 'one', return_value=({'id': 'fake-id', 'thread_name': '00159 test'}, 'fake.jsonl')), \
             patch.object(courier, 'delivery_turn', return_value=(1, rows, done, False)), \
             patch.object(courier, 'overlay_from_log'), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = courier.cmd_wait(args)
        return code, out.getvalue() + err.getvalue()

    def test_wait_three_checks_in_each_mode(self):
        for mode in ('warn', 'fail', 'off'):
            for issue in ('token', 'sections', 'header'):
                with self.subTest(mode=mode, issue=issue):
                    code, out = self.wait(mode, issue)
                    expected = 1 if issue != 'sections' or mode == 'fail' else 0
                    self.assertEqual(code, expected, out)
                    if issue == 'token':
                        self.assertIn('投递收件令牌与目标会话不符', out)
                    elif issue == 'header':
                        self.assertIn('回复抬头：❌', out)
                    elif mode == 'off':
                        self.assertNotIn('回复段落：', out)
                    else:
                        self.assertIn('回复段落：❌', out)
