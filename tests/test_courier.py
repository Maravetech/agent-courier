"""Offline tests: a fake CODEX_HOME with hand-written session logs. Never touches a real ~/.codex or the UI."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import importlib.util
import glob
import fcntl
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "skills", "courier", "scripts", "courier.py")
spec = importlib.util.spec_from_file_location("courier_under_test", SCRIPT)
courier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(courier)
OVERLAY_SCRIPT = os.path.join(os.path.dirname(__file__), "..", "skills", "courier", "scripts", "overlay_controller.py")
overlay_spec = importlib.util.spec_from_file_location("overlay_under_test", OVERLAY_SCRIPT)
overlay = importlib.util.module_from_spec(overlay_spec)
overlay_spec.loader.exec_module(overlay)

TID = "01aaaaaa-0000-7000-8000-000000000001"
TID2 = "01aaaaaa-0000-7000-8000-000000000002"


def line(ts, typ, payload):
    return json.dumps({"timestamp": ts, "type": typ, "payload": payload}, ensure_ascii=False)


def msg(ts, role, text):
    return line(ts, "response_item", {"type": "message", "role": role,
                                      "content": [{"type": "input_text" if role == "user" else "output_text", "text": text}]})


class CourierTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        home = self.tmp.name
        day = os.path.join(home, "sessions", "2026", "01", "02")
        os.makedirs(day)
        os.makedirs(os.path.join(home, "archived_sessions"))
        with open(os.path.join(home, "session_index.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"id": TID, "thread_name": "00159 test target"}) + "\n")
            f.write(json.dumps({"id": TID2, "thread_name": "00160 archived one"}) + "\n")
        header = "【投递】Claude Code·0007 → Codex·00159"
        rows = [
            msg("2026-01-02T00:00:00.000Z", "user", "<environment_context>ignored</environment_context>"),
            line("2026-01-02T00:00:01.000Z", "event_msg", {"type": "task_started"}),
            msg("2026-01-02T00:00:01.500Z", "user", header + "\n\nhello marker-42\n"),
            msg("2026-01-02T00:00:02.000Z", "assistant", "【回复】Codex·00159 → Claude Code·0007\n收到"),
            line("2026-01-02T00:00:03.000Z", "event_msg", {"type": "task_complete"}),
        ]
        with open(os.path.join(day, f"rollout-2026-01-02T00-00-00-{TID}.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(rows) + "\n")
        with open(os.path.join(home, "archived_sessions", f"rollout-2026-01-01T00-00-00-{TID2}.jsonl"), "w", encoding="utf-8") as f:
            f.write(msg("2026-01-01T00:00:00.000Z", "user", "archived marker-77") + "\n")
        self.env = dict(os.environ, HOME=home, CODEX_HOME=home, COURIER_STATE_DIR=os.path.join(home, "state"))
        self.env.pop("COURIER_AGENTS", None)
        self.env["COURIER_OVERLAY"] = "0"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, env=None):
        r = subprocess.run([sys.executable, "-I", SCRIPT, *args], capture_output=True, text=True, env=env or self.env)
        return r.returncode, r.stdout + r.stderr

    def write(self, name, text):
        p = os.path.join(self.tmp.name, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def test_find_by_number_and_id(self):
        self.assertEqual(self.run_cli("find", "00159")[0], 0)
        self.assertEqual(self.run_cli("find", TID)[0], 0)
        self.assertEqual(self.run_cli("find", "nope")[0], 1)
        self.assertEqual(courier.session_number("codex191 Test", TID), "191")

    def test_ambiguous(self):
        code, out = self.run_cli("status", "00")
        self.assertEqual(code, 2, out)

    def test_status_idle(self):
        code, out = self.run_cli("status", "00159")
        self.assertEqual(code, 0)
        self.assertIn("空闲", out)

    def test_verify(self):
        self.assertEqual(self.run_cli("verify", TID, "--text", "marker-42")[0], 0)
        self.assertEqual(self.run_cli("verify", TID, "--text", "marker-42", "--since", "2026-01-03T00:00:00Z")[0], 1)
        self.assertEqual(self.run_cli("verify", TID, "--text", "ignored")[0], 1)  # environment context is not a user message

    def test_wait_and_reply_header(self):
        code, out = self.run_cli("wait", TID, "--text", "marker-42", "--timeout", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("回复抬头：✅", out)
        self.assertIn("收到", out)

    def test_wait_timeout(self):
        code, _ = self.run_cli("wait", TID, "--text", "missing-marker", "--timeout", "1", "--interval", "0.2")
        self.assertEqual(code, 3)

    def test_wait_uses_delivery_anchor_even_if_started_late(self):
        code, out = self.run_cli("wait", TID, "--text", "marker-42", "--since", "2026-01-03T00:00:00Z", "--timeout", "1")
        self.assertEqual(code, 0, out)
        self.assertIn("收到", out)

    def test_wait_fails_on_abort_or_wrong_reply_header(self):
        path = glob.glob(os.path.join(self.tmp.name, "sessions", "*", "*", "*", "rollout-*.jsonl"))[0]
        original = Path(path).read_text(encoding="utf-8")
        with open(path, "w", encoding="utf-8") as f:
            f.write(original.replace('"type": "task_complete"', '"type": "turn_aborted"'))
        code, out = self.run_cli("wait", TID, "--text", "marker-42", "--timeout", "1")
        self.assertNotEqual(code, 0, out)
        with open(path, "w", encoding="utf-8") as f:
            f.write(original.replace("【回复】Codex·00159 → Claude Code·0007", "【回复】Codex·00160 → Claude Code·0007"))
        code, out = self.run_cli("wait", TID, "--text", "marker-42", "--timeout", "1")
        self.assertNotEqual(code, 0, out)
        self.assertIsNone(courier.parse_header("【投递】伪造 → Codex·00159\n正文"))

    def test_wait_rejects_delivery_header_for_another_session(self):
        path = glob.glob(os.path.join(self.tmp.name, "sessions", "*", "*", "*", "rollout-*.jsonl"))[0]
        with open(path, encoding="utf-8") as f:
            original = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(original.replace("Codex·00159", "Codex·00160"))
        code, out = self.run_cli("wait", TID, "--text", "marker-42", "--timeout", "1")
        self.assertNotEqual(code, 0, out)

    def test_watch_emits_only_status_transitions(self):
        path = glob.glob(os.path.join(self.tmp.name, "sessions", "*", "*", "*", "rollout-*.jsonl"))[0]
        with open(path, "a", encoding="utf-8") as f:
            f.write(line("2026-01-02T00:00:04.000Z", "event_msg", {"type": "task_started"}) + "\n")
            f.write(line("2026-01-02T00:00:05.000Z", "response_item", {"type": "function_call", "name": "request_user_input"}) + "\n")
            f.write(line("2026-01-02T00:00:06.000Z", "event_msg", {"type": "turn_aborted"}) + "\n")
        code, out = self.run_cli("watch", TID, "--timeout", "0")
        self.assertEqual(code, 0, out)
        self.assertEqual([line.split(" ", 1)[1] for line in out.strip().splitlines()], ["开工", "完成", "开工", "等待确认", "中止"])

    def test_locate_includes_archived(self):
        code, out = self.run_cli("locate", "--text", "marker-77", "--hours", "1000000")
        self.assertEqual(code, 0, out)
        self.assertIn(TID2, out)
        self.assertEqual(self.run_cli("status", TID2)[0], 0)

    def test_compose(self):
        body = self.write("b.txt", "action: do\ntarget: Codex\nparams: thing\nevidence_required: rollout")
        out_file = os.path.join(self.tmp.name, "o.txt")
        code, out = self.run_cli("compose", "--from-agent", "Claude Code", "--source-token", "Sun-Claude-Code", "--from-session", "0007",
                                 "--to", TID, "--file", body, "--out", out_file)
        self.assertEqual(code, 0, out)
        text = Path(out_file).read_text(encoding="utf-8")
        self.assertTrue(text.startswith("【投递】Claude Code·0007 → Codex·00159"))
        self.assertIn("【回复】Codex·00159 → Claude Code·0007", text)
        self.assertEqual(self.run_cli("compose", "--from-agent", "Claude Code", "--source-token", "wrong", "--from-session", "0007", "--to", TID, "--file", body)[0], 2)
        code, out = self.run_cli("compose", "--from-agent", "Hermes", "--from-session", "12", "--new", "--file", body)
        self.assertEqual(code, 2)  # session number must be 3+ digits
        code, out = self.run_cli("compose", "--from-agent", "bad|name", "--from-session", "0007", "--new", "--file", body)
        self.assertEqual(code, 2)
        code, out = self.run_cli("compose", "--from-agent", "Codex", "--from-session", "0007", "--new", "--file", out_file)
        self.assertEqual(code, 2)  # already has a header

    def test_agent_allowlist(self):
        body = self.write("b.txt", "action: x\ntarget: y\nparams: z\nevidence_required: log")
        env = dict(self.env, COURIER_AGENTS="Claude Code,Codex")
        self.assertEqual(self.run_cli("compose", "--from-agent", "Hermes", "--from-session", "0007", "--new", "--file", body, env=env)[0], 2)
        self.assertEqual(self.run_cli("compose", "--from-agent", "Codex", "--from-session", "0007", "--new", "--file", body, env=env)[0], 0)

    def test_send_refuses_without_header(self):
        body = self.write("b.txt", "no header here")
        self.assertEqual(self.run_cli("send", "--new", "--file", body)[0], 2)
        self.assertEqual(self.run_cli("ui-send", "--file", body, "--expect-tab", "00159")[0], 2)

    def test_send_sandbox_inheritance_and_resume_trust(self):
        body = self.write("delivery.txt", "【投递】Claude Code·0007 → Codex·新建\n\nprobe")
        for sandbox in (None, "read-only"):
            args = SimpleNamespace(file=body, new=True, key=None, sandbox=sandbox, cwd=None)
            calls = []
            with patch.object(courier, "LOGDIR", os.path.join(self.tmp.name, "state")), \
                 patch.object(courier, "overlay_check", return_value=0), \
                 patch.object(courier.subprocess, "Popen", side_effect=lambda argv, **kw: calls.append(argv)), \
                 patch.object(courier.time, "sleep"), patch.object(courier.time, "time", side_effect=[0, 0, 31]):
                courier.cmd_send(args)
            self.assertEqual("-s" in calls[0], sandbox is not None)
            self.assertIn("--skip-git-repo-check", calls[0])
        body = self.write("resume.txt", "【投递】Claude Code·0007 → Codex·00159\n\nprobe")
        args = SimpleNamespace(file=body, new=False, key=TID, sandbox=None, cwd=None)
        calls = []
        with patch.object(courier, "LOGDIR", os.path.join(self.tmp.name, "state")), \
             patch.object(courier, "CODEX", self.tmp.name), patch.object(courier, "INDEX", os.path.join(self.tmp.name, "session_index.jsonl")), \
             patch.object(courier, "overlay_check", return_value=0), \
             patch.object(courier.subprocess, "Popen", side_effect=lambda argv, **kw: calls.append(argv)), \
             patch.object(courier.time, "sleep"), patch.object(courier.time, "time", side_effect=[0, 0, 31]):
            courier.cmd_send(args)
        self.assertIn("--skip-git-repo-check", calls[0])
        self.assertNotIn("-s", calls[0])

    def test_number_binding_rejects_reused_number_but_id_works(self):
        env = dict(self.env)
        state = Path(env["COURIER_STATE_DIR"])
        state.mkdir(parents=True, exist_ok=True)
        (state / "bindings.json").write_text(json.dumps({"00159": [TID2]}))
        self.assertEqual(self.run_cli("status", "00159", env=env)[0], 2)
        self.assertEqual(self.run_cli("status", TID, env=env)[0], 0)

    def test_unindexed_archived_number_conflict(self):
        archived = Path(self.tmp.name) / "archived_sessions" / f"rollout-2026-01-01T00-00-00-{TID2}.jsonl"
        archived.write_text(msg("2026-01-01T00:00:00Z", "user", "【投递】Claude Code·0007 → Codex·00159\nwork") + "\n")
        code, out = self.run_cli("status", "00159")
        self.assertNotEqual(code, 0)
        self.assertIn(TID, out)
        self.assertIn(TID2, out)

    def test_old_index_revision_conflict(self):
        index = Path(self.tmp.name) / "session_index.jsonl"
        with index.open("a") as target:
            target.write(json.dumps({"id": TID2, "thread_name": "00159 old title"}) + "\n")
            target.write(json.dumps({"id": TID2, "thread_name": "00160 current title"}) + "\n")
        code, out = self.run_cli("status", "00159")
        self.assertNotEqual(code, 0)
        self.assertIn(TID, out)
        self.assertIn(TID2, out)
        body = self.write("conflict.txt", "action: x\ntarget: y\nparams: z\nevidence_required: log")
        code, out = self.run_cli("compose", "--from-agent", "Codex", "--from-session", "0007", "--to", TID, "--file", body)
        self.assertNotEqual(code, 0)
        self.assertIn(TID2, out)

    def test_concurrent_bindings_are_atomic_and_idempotent(self):
        state = Path(self.env["COURIER_STATE_DIR"])
        state.mkdir()
        lock = state / "bindings.json.lock"
        script = """import importlib.util,sys
s=importlib.util.spec_from_file_location('courier',sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
m.remember_binding({'id':sys.argv[2], 'thread_name':sys.argv[3]})
"""
        with open(lock, "a+b") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            procs = [subprocess.Popen([sys.executable, "-c", script, SCRIPT, tid, title], env=self.env,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                     for tid, title in ((TID, "00159 first"), (TID2, "00160 second"))]
            time.sleep(0.2)
            self.assertTrue(all(p.poll() is None for p in procs), "both writers must wait on the same held lock")
            fcntl.flock(held, fcntl.LOCK_UN)
        for p in procs:
            _, err = p.communicate(timeout=10)
            self.assertEqual(p.returncode, 0, err)
        data = json.loads((state / "bindings.json").read_text())
        self.assertEqual(data["00159"], [TID])
        self.assertEqual(data["00160"], [TID2])
        before = (state / "bindings.json").read_bytes()
        with patch.object(courier, "CODEX", self.tmp.name), patch.object(courier, "INDEX", os.path.join(self.tmp.name, "session_index.jsonl")), patch.dict(os.environ, self.env):
            courier.remember_binding({"id": TID, "thread_name": "00159 first"})
        self.assertEqual((state / "bindings.json").read_bytes(), before)

    def test_binding_lock_timeout(self):
        state = Path(self.env["COURIER_STATE_DIR"])
        state.mkdir()
        with open(state / "bindings.json.lock", "a+b") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            env = dict(self.env, COURIER_BINDING_LOCK_TIMEOUT="0.1")
            code = "import importlib.util,sys; s=importlib.util.spec_from_file_location('m',sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.remember_binding({'id':sys.argv[2],'thread_name':'00159 x'})"
            result = subprocess.run([sys.executable, "-c", code, SCRIPT, TID], env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("文件锁超时", result.stderr)
        self.assertFalse((state / "bindings.json").exists())

    def test_remote_send_requires_full_id_and_header(self):
        body = self.write("remote.txt", "【投递】Claude Code·001 → Codex·00159\n\nprobe")
        args = SimpleNamespace(file=body, new=False, key="00159", host="mac3", sandbox=None)
        with patch.object(courier.subprocess, "run", side_effect=AssertionError("SSH must not run")):
            self.assertEqual(courier.remote_send(args), 2)
        args.key = TID
        Path(body).write_text("invalid")
        with patch.object(courier.subprocess, "run", side_effect=AssertionError("SSH must not run")):
            self.assertEqual(courier.remote_send(args), 2)

    def test_remote_probe_preserves_dispatcher_and_normal_send_claims(self):
        home = Path(self.tmp.name) / "remote-home"
        binary = home / ".local/bin/codex"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\necho 'session id: 01aaaaaa-0000-7000-8000-000000000001'\n")
        binary.chmod(0o755)
        state = home / ".local/state/courier"
        state.mkdir(parents=True)
        owner = state / "dispatcher.json"
        original = b'{ "sender" : "Claude Code\u00b7003" }\n'
        owner.write_bytes(original)
        payload = {"new": True, "key": None, "body": "【投递】Codex·0007 → Codex·新建\n\n探测", "sender": "Codex·0007", "sandbox": None, "probe": True}
        env = dict(os.environ, HOME=str(home))
        result = subprocess.run([sys.executable, "-c", courier.REMOTE_SEND], input=json.dumps(payload), text=True, capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(owner.read_bytes(), original)
        payload["probe"] = False
        result = subprocess.run([sys.executable, "-c", courier.REMOTE_SEND], input=json.dumps(payload), text=True, capture_output=True, env=env)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(owner.read_bytes(), original)
        owner.unlink()
        result = subprocess.run([sys.executable, "-c", courier.REMOTE_SEND], input=json.dumps(payload), text=True, capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(owner.read_text())["sender"], "Codex·0007")

    def test_host_probe_payload_and_header_validation(self):
        body = self.write("host-probe.txt", "【投递】Codex·0007 → Codex·新建\n\n探测")
        args = SimpleNamespace(file=body, new=True, key=None, host="mac3", sandbox=None, probe=True)
        captured = []
        def fake_ssh(argv, **kwargs):
            if "verify" in argv[-1]:
                return SimpleNamespace(returncode=0, stdout="已送达\n", stderr="")
            captured.append(json.loads(kwargs["input"]))
            return SimpleNamespace(returncode=0, stdout="SESSION_ID=" + TID + "\n", stderr="")
        with patch.object(courier.subprocess, "run", side_effect=fake_ssh):
            self.assertEqual(courier.remote_send(args), 0)
        self.assertTrue(captured[0]["probe"])
        self.assertEqual(captured[0]["body"], Path(body).read_text())
        args.probe = False
        with patch.object(courier.subprocess, "run", side_effect=AssertionError("SSH must not run")):
            self.assertEqual(courier.remote_send(args), 2)


    def test_ui_send_requires_exact_target_and_rechecks_before_click(self):
        body = self.write("delivery.txt", "【投递】Claude Code·0007 → Codex·00159\n\nhello")
        args = SimpleNamespace(file=body, expect_tab=None, session_id=None)
        with patch.object(courier, "cua_target", side_effect=RuntimeError("must not call UI")):
            self.assertEqual(courier.cmd_ui_send(args), 2)
        args.expect_tab = "00159 test target"
        args.session_id = TID
        calls = []
        tabs = iter([args.expect_tab, "00160 archived one"])
        with patch.object(courier, "CODEX", self.tmp.name), patch.object(courier, "INDEX", os.path.join(self.tmp.name, "session_index.jsonl")), \
             patch.object(courier, "cua_target", return_value=(42, 1)), patch.object(courier, "cua_tab", side_effect=lambda *_: next(tabs)), \
             patch.object(courier, "cua_textarea", side_effect=[(3, "Message", ""), (3, "Message", Path(body).read_text(encoding="utf-8").rstrip())]), \
             patch.object(courier, "cua_tree", return_value='[9] AXButton "发送"'), patch.object(courier, "cua_front", return_value=[]), \
             patch.object(courier, "cua", side_effect=lambda tool, data: calls.append(tool) or "{}"), patch.object(courier.time, "sleep"):
            self.assertEqual(courier.cmd_ui_send(args), 2)
        self.assertNotIn("click", calls)

    def test_ui_send_rejects_duplicate_titles_before_accessing_ui(self):
        body = self.write("delivery.txt", "【投递】Claude Code·0007 → Codex·00159\n\nhello")
        index = os.path.join(self.tmp.name, "session_index.jsonl")
        with open(index, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": TID2, "thread_name": "00159 test target"}) + "\n")
        args = SimpleNamespace(file=body, expect_tab="00159 test target", session_id=TID)
        with patch.object(courier, "CODEX", self.tmp.name), patch.object(courier, "INDEX", index), \
             patch.object(courier, "cua_target", side_effect=RuntimeError("must not access UI")):
            self.assertEqual(courier.cmd_ui_send(args), 2)

    def test_ax_textarea_decodes_escaped_newlines_for_draft_check(self):
        with patch.object(courier, "cua_tree", return_value='[3] AXTextArea "Message" = "第一行\\n第二行"'):
            self.assertEqual(courier.cua_textarea(42, 1), (3, "Message", "第一行\n第二行"))

    def test_ci_permissions_and_action_pins(self):
        workflow = Path(os.path.join(os.path.dirname(__file__), '..', '.github', 'workflows', 'ci.yml')).read_text(encoding='utf-8')
        self.assertRegex(workflow, r'permissions:\s*\n\s+contents: read')
        self.assertNotIn('actions/checkout@v4', workflow)
        self.assertNotIn('actions/setup-python@v5', workflow)

    def test_docs_describe_exact_target_and_anchored_wait(self):
        for name in ('README.md', 'README.zh-CN.md'):
            doc = Path(os.path.join(os.path.dirname(__file__), '..', name)).read_text(encoding='utf-8')
            self.assertIn('--session-id <ID>', doc)
            self.assertIn('wait <ID> --text', doc)
            self.assertIn('watch <ID>', doc)

    def test_overlay_disabled_has_no_state_or_process(self):
        code, out = self.run_cli("overlay", "pair", "--from", "0102", "--to", TID,
                                 "--state", "sending")
        self.assertEqual(code, 0, out)
        self.assertFalse(Path(self.env["COURIER_STATE_DIR"], "overlay").exists())

    def test_overlay_pair_state_and_archive(self):
        state = Path(self.tmp.name, "overlay")
        with patch.object(overlay, "STATE_DIR", state), patch.object(overlay, "STATE_FILE", state / "pairs.json"):
            overlay.update_pair("Claude Code·0102", "Codex·00172", "sending")
            overlay.update_pair("Claude Code·0102", "Codex·00172", "working")
            overlay.update_pair("Codex·00172", "Codex·00165", "sending")
            pairs = overlay.read_pairs()
            self.assertEqual(len(pairs), 2)
            self.assertEqual(pairs[0]["state"], "working")
            overlay.update_pair("Claude Code·0102", "Codex·00172", "archived_source")
            self.assertEqual(len(overlay.read_pairs()), 1)
            with self.assertRaises(ValueError):
                overlay.update_pair("not-a-number", "Codex·00172", "sending")

    def test_overlay_link_disconnect_blocks_send_and_reconnects(self):
        state = Path(self.tmp.name, "overlay")
        sender, recipient = "Claude Code·0102", "Codex·00172"
        with patch.object(overlay, "STATE_DIR", state), patch.object(overlay, "STATE_FILE", state / "pairs.json"), \
             patch.object(overlay, "LINKS_FILE", state / "links.json"):
            with self.assertRaises(ValueError):
                overlay.set_link(sender, recipient, False)
            overlay.update_pair(sender, recipient, "idle")
            overlay.set_link(sender, recipient, False)
            self.assertTrue(overlay.is_disconnected(sender, recipient))
            with self.assertRaises(PermissionError):
                overlay.update_pair(sender, recipient, "sending")
            overlay.set_link(sender, recipient, True)
            self.assertFalse(overlay.is_disconnected(sender, recipient))
            overlay.update_pair(sender, recipient, "sending")
            self.assertEqual(overlay.read_pairs()[0]["state"], "sending")
            overlay.set_link(sender, recipient, False)
            overlay.update_pair(sender, recipient, "archived_source")
            self.assertFalse(overlay.is_disconnected(sender, recipient))

    def test_disconnected_link_refuses_send_before_process_spawn(self):
        body = Path(self.tmp.name, "body.txt")
        body.write_text("【投递】Claude Code·0007 → Codex·00159\nfixture", encoding="utf-8")
        args = SimpleNamespace(file=str(body), new=False, key=TID, sandbox="workspace-write", cwd=None)
        with patch.object(courier, "overlay_check", return_value=5), patch.object(courier.subprocess, "Popen") as start:
            self.assertEqual(courier.cmd_send(args), 5)
        start.assert_not_called()

    def test_disconnected_link_refuses_ui_send_before_ui_touch(self):
        body = Path(self.tmp.name, "body-ui.txt")
        body.write_text("【投递】Claude Code·0007 → Codex·00159\nfixture", encoding="utf-8")
        args = SimpleNamespace(file=str(body), session_id=TID, expect_tab="00159 test target")
        with patch.object(courier, "CODEX", self.tmp.name), patch.object(courier, "INDEX", os.path.join(self.tmp.name, "session_index.jsonl")), \
             patch.object(courier, "overlay_check", return_value=5), patch.object(courier, "cua_target") as target:
            self.assertEqual(courier.cmd_ui_send(args), 5)
        target.assert_not_called()

    def test_overlay_existing_app_is_not_started_twice(self):
        app = Path(self.tmp.name, "courier-overlay")
        app.write_text("")
        with patch.object(overlay, "app_path", return_value=app), \
             patch.object(overlay, "STATE_DIR", Path(self.tmp.name, "overlay")), \
             patch.object(overlay.subprocess, "run", return_value=SimpleNamespace(stdout=f"{app} /tmp/pairs.json\n")) as run, \
             patch.object(overlay.subprocess, "Popen") as start:
            overlay.ensure_app()
        self.assertIn("-awwxo", run.call_args.args[0])
        start.assert_not_called()

    def test_overlay_emits_codex_to_codex(self):
        with patch.dict(os.environ, {"COURIER_OVERLAY": "1"}), patch.object(courier.subprocess, "run") as run:
            courier.overlay_emit("sending", "【投递】Codex·00159 → Codex·00160\nfixture")
            arguments = run.call_args.args[0]
            self.assertIn("Codex·00159", arguments)
            self.assertIn("Codex·00160", arguments)

    def test_watch_completion_updates_overlay_from_verified_reply(self):
        path = glob.glob(os.path.join(self.tmp.name, "sessions", "*", "*", "*", "rollout-*.jsonl"))[0]
        seen = []
        with patch.object(courier, "CODEX", self.tmp.name), patch.object(courier, "INDEX", os.path.join(self.tmp.name, "session_index.jsonl")), \
             patch.object(courier, "APP", "codex"), patch.object(courier, "overlay_emit", side_effect=lambda *args: seen.append(args)):
            args = SimpleNamespace(keys=[TID], since="2026-01-02T00:00:00Z", timeout=1, interval=0.01)
            self.assertEqual(courier.cmd_watch_once(args), 0)
        self.assertTrue(any(item[0] == "replied" for item in seen), seen)
        with open(path, "r+", encoding="utf-8") as f:
            content = f.read().replace("【回复】Codex·00159 → Claude Code·0007", "wrong header")
            f.seek(0); f.write(content); f.truncate()
        seen.clear()
        with patch.object(courier, "CODEX", self.tmp.name), patch.object(courier, "INDEX", os.path.join(self.tmp.name, "session_index.jsonl")), \
             patch.object(courier, "APP", "codex"), patch.object(courier, "overlay_emit", side_effect=lambda *args: seen.append(args)):
            self.assertEqual(courier.cmd_watch_once(args), 0)
        self.assertTrue(any(item[0] == "wrong_header" for item in seen), seen)


CID = "aaaaaaaa-1111-4222-8333-444444444444"


class ClaudeBackendTest(unittest.TestCase):
    """Claude side is read-only: find / status / verify / wait / watch against a fake ~/.claude."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        h = self.tmp.name
        meta = os.path.join(h, "sessions", "acct", "org")
        os.makedirs(meta)
        for i, (title, t) in enumerate([("0009 old title", 1), ("0009 review", 5)]):
            with open(os.path.join(meta, f"local_{i}.json"), "w") as f:
                json.dump({"cliSessionId": CID, "title": title, "lastActivityAt": t}, f)
        proj = os.path.join(h, "claude", "projects", "-tmp-proj")
        os.makedirs(proj)
        rows = [
            {"type": "user", "timestamp": "2026-01-02T00:00:01.000Z",
             "message": {"role": "user", "content": "【投递】Codex·00159 → Claude Code·0009\n\nreview marker-9"}},
            {"type": "assistant", "timestamp": "2026-01-02T00:00:02.000Z",
             "message": {"role": "assistant", "stop_reason": "tool_use", "content": [{"type": "tool_use"}]}},
            {"type": "user", "timestamp": "2026-01-02T00:00:03.000Z",
             "message": {"role": "user", "content": [{"type": "tool_result", "content": "x"}]}},
            {"type": "assistant", "timestamp": "2026-01-02T00:00:04.000Z",
             "message": {"role": "assistant", "stop_reason": "end_turn",
                         "content": [{"type": "text", "text": "【回复】Claude Code·0009 → Codex·00159\nok"}]}},
        ]
        with open(os.path.join(proj, f"{CID}.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=os.path.join(h, "claude"),
                        COURIER_CLAUDE_SESSIONS=os.path.join(h, "sessions"), CODEX_HOME=os.path.join(h, "none"))

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        r = subprocess.run([sys.executable, "-I", SCRIPT, "--app", "claude", *args],
                           capture_output=True, text=True, env=self.env)
        return r.returncode, r.stdout + r.stderr

    def test_find_uses_latest_title(self):
        code, out = self.cli("find", "0009")
        self.assertEqual(code, 0, out)
        self.assertIn("0009 review", out)

    def test_status_verify_wait(self):
        code, out = self.cli("status", CID)
        self.assertIn("空闲", out)
        self.assertEqual(self.cli("verify", CID, "--text", "marker-9")[0], 0)
        code, out = self.cli("wait", CID, "--since", "2026-01-02T00:00:00Z", "--timeout", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("回复抬头：✅", out)

    def test_anchor_wait_and_stream_watch_on_claude_backend(self):
        code, out = self.cli("wait", CID, "--text", "marker-9", "--since", "2026-01-03T00:00:00Z", "--timeout", "1")
        self.assertEqual(code, 0, out)
        self.assertIn("回复抬头：✅", out)
        code, out = self.cli("watch", CID, "--stream", "--timeout", "0")
        self.assertEqual(code, 0, out)
        self.assertEqual([line.split(" ", 1)[1] for line in out.strip().splitlines()], ["开工", "完成"])

    def test_watch_returns_on_turn_end(self):
        code, out = self.cli("watch", CID, "--since", "2026-01-02T00:00:00Z", "--timeout", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("状态恢复", out)
        code, _ = self.cli("watch", CID, "--since", "2026-01-03T00:00:00Z", "--timeout", "1", "--interval", "0.2")
        self.assertEqual(code, 3)

    def test_front_end_refused_for_claude(self):
        self.assertEqual(self.cli("ui-tab")[0], 2)



if __name__ == "__main__":
    unittest.main()
