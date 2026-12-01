Version 0.5.0 (worktree candidate). `doctor [--host mac1|mac2|mac3]` checks CLI path/version, App process, courier cache and configured sandbox. `--host` supports find/status/verify/wait/watch and `send` via the target Codex CLI. Cross-host send writes a dispatcher claim under the target's courier state directory. Omitted `--sandbox` inherits target Codex config.

<img src=".claude-plugin/icon.png" width="96" alt="agent-courier icon">

# agent-courier

[中文说明](README.zh-CN.md)

**Courier (投递)** lets one AI agent deliver a message into a chosen session of the **Codex desktop app** on macOS, confirm delivery from the session log, read the reply, and keep the task going, all **without stealing your keyboard or mouse focus**.

> Unofficial community project. Not affiliated with, endorsed by, or supported by OpenAI or Anthropic. "Codex", "ChatGPT" and "Claude" are trademarks of their respective owners.

## How it works

- **Front end sends.** The agent switches to the target session in the Codex app, writes the message into the input box and presses send, through background macOS Accessibility actions. It works for any session, including a new one.
- **Back end confirms.** The agent reads `~/.codex` session logs directly (read-only), so checking delivery and reading replies costs a few lines of text, not screenshots.
- **Identity tokens.** Every message starts with `【投递】<sender>·<session> → Codex·<session>` and every reply with `【回复】Codex·<session> → <sender>·<session>`, so it is always clear who sent what to whom.

| Channel | Tool | Reaches | Screenshots |
| --- | --- | --- | --- |
| Front end, primary | Claude Computer use (background `app_*` tools) | Any session in the Codex app, including new ones | One tiny 0.1-scale capture before a write or click |
| Front end, fallback | [cua-driver](https://github.com/trycua/cua) accessibility calls (`ui-*` commands) | Same | None |
| CLI, last resort | `codex exec` | New sessions, and sessions the app never loaded | None |

## Safety

- Never overwrites a draft: if the input box holds anything but its placeholder, it stops and asks.
- The cua-driver helper requires the full session ID and exact tab title, then checks the tab and draft again before clicking Send. It refuses messages without an identity header.
- Background only: no full-screen control, no clipboard, never clicks links.
- Stops and hands back to you on anything about money, credentials, rule changes, irreversible actions, or no progress.

## Optional bird overlay (macOS)

Build with `sh overlay/build.sh`. The resident process hosts Core Animation layers in SkyLight windows and does not link AppKit. The transparent 18 × 14 pt bird is made entirely from Core Graphics rectangle paths; Core Animation switches its two wing poses and mirrors it for leftward flight. No bird image asset is loaded. A stable Accessibility grant needs a signed install at `~/Applications/courier-overlay.app` with bundle ID `tech.marave.courier-overlay`; this machine has no signing identity, so installation is unverified. Without Accessibility, the bird hides without prompting. The process runs only while pairs exist and exits about three seconds after the last pair disappears. It draws its icon in the same process and opens a separate AppKit pair panel on demand. Icon clicks currently require preexisting Input Monitoring access; without it, no permission is requested and the icon is not clickable. The panel has a visibility switch, Connect/Disconnect controls, and Quit. Launch at Login uses `SMAppService.mainApp` and defaults off; registration is unverified without a signing identity. Disconnect persists in `$COURIER_STATE_DIR/overlay/links.json` and blocks delivery with exit code 5.

Each pair uses one transparent CA window covering the route and its two rings. Its empty event region passes clicks through, and the renderer never moves the pointer; physical click-through and key-window behavior still need desktop acceptance. The AX reader locates sidebar rows: Codex matches five-digit `AXButton` titles under `AXList`; Claude matches four-digit titles under `AXWebArea`, within 320 pt of the left edge and at most 320 pt wide. It deduplicates frames, selects a visible row, then uses the title `AXStaticText` frame to place the bird before the first digit, clamping the ring center inside the window when its left edge would cross the border. Each pair has a straight dashed line, two rings, and a bird in its own color; up to ten visible pairs get ten distinct colors. The bird flies for 2.5 seconds with Core Animation position, wing, and emitter animations. Reduce Motion disables particles. The ten most recently active pairs, including disconnected gray birds, are displayed while other pairs remain listed. AXObserver drives relocation and writes `$COURIER_STATE_DIR/overlay/locate.log`; a pair hides whenever either row is not visible. The visibility switch persists in `$COURIER_STATE_DIR/overlay/config.json`. DSH support is a later phase.

For Claude Computer use, first call `python3 -I skills/courier/scripts/courier.py overlay check --from 'Claude Code·0064' --to 'Codex·00165'`; exit code 5 means stop without sending. Then call `overlay pair --from ... --to ... --state sending` immediately before sending. Codex-to-Codex pairs use `Codex·NNNNN` on both sides. The native App watches Codex rollout files and advances delivery states; `verify`, `wait`, and `watch` also report progress. The Python overlay controller is a one-shot command. `COURIER_OVERLAY=0` turns the visual off but does not bypass a disconnected link.

## Install

**Claude Code** (plugin):

```bash
claude plugin marketplace add Maravetech/agent-courier
claude plugin install agent-courier@courier-marketplace
```

**Any agent via [skills.sh](https://skills.sh)** (Vercel `skills` CLI, Node 22.20+):

```bash
npx skills add Maravetech/agent-courier --skill courier -g          # pick agents interactively
npx skills add Maravetech/agent-courier --skill courier -g -a codex -y
```

**Other agents** (Codex, OpenClaw, Hermes, …) that read skill folders:

```bash
git clone https://github.com/Maravetech/agent-courier
cd agent-courier && ./install.sh          # links skills/courier into ~/.agents/skills etc.
./install.sh --check                      # verify only
```

Then go through **[PREREQUISITES.md](skills/courier/PREREQUISITES.md)** item by item: macOS permissions, turning on Computer use, approving Codex access, the CLI sign-in, and a self-check. Don't skip it.

## Quick example

```bash
C=skills/courier/scripts/courier.py
python3 -I $C find 00159                                  # get the session ID
python3 -I $C compose --from-agent "Claude Code" --from-session 0007 \
  --to <ID> --file body.txt --out msg.txt                 # add identity header
# send msg.txt via Computer use, or the fallback:
python3 -I $C ui-switch "<exact title>" && python3 -I $C ui-send --file msg.txt --session-id <ID> --expect-tab "<exact title>"
python3 -I $C verify <ID> --text "<snippet>" --since <UTC time>
python3 -I $C wait <ID> --text "<unique delivery snippet>"
python3 -I $C watch <ID>             # stream start / complete / abort / waiting for approval
```

`ui-send` is for existing indexed sessions. Use Computer use or `send --new` to create a session. `wait` anchors to the matching delivery message, even if you start waiting after its turn has ended. A failed or mismatched reply exits nonzero. The offline tests do not prove real Codex UI delivery.

## Requirements

macOS, the Codex desktop app, Python 3.8+ (standard library only). Optional: Claude desktop app with Computer use, cua-driver, Codex CLI. Tested versions are listed in [PREREQUISITES.md](skills/courier/PREREQUISITES.md).

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `CODEX_HOME` | `~/.codex` | Where Codex keeps session logs |
| `COURIER_STATE_DIR` | `~/.local/state/courier` | CLI-channel logs |
| `COURIER_AGENTS` | (any valid name) | Comma-separated allowlist of sender names |
| `COURIER_SEND_LABELS` | `发送,Send,送信,Senden,Envoyer,Enviar` | Send-button labels for the cua-driver channel |

## Development

```bash
python3 -m unittest discover -s tests -v   # offline tests with a fake CODEX_HOME
claude plugin validate --strict .
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request, and follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
