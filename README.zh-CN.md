Version 0.5.0（工作副本）。`doctor [--host mac1|mac2|mac3]` 检查 CLI 路径与版本、App 进程、courier 缓存和配置中的 sandbox。`--host` 支持 find/status/verify/wait/watch，也支持经目标机 Codex CLI 执行 send。跨机 send 会在目标机 courier 状态目录写入派单方登记；未传 `--sandbox` 时继承目标机 Codex 配置。

<img src=".claude-plugin/icon.png" width="96" alt="agent-courier icon">

# agent-courier

[English](README.md)

**Courier（投递）**：让一个 AI Agent 往 macOS 上 **Codex 桌面 App** 的指定会话里投递消息，再读会话记录确认送达、读取回复，然后接着推进任务。整个过程**不抢你的键盘和鼠标焦点**。

> 这是非官方的社区项目，和 OpenAI、Anthropic 没有关联，也没有得到它们的认可或支持。「Codex」「ChatGPT」「Claude」是各自所有者的商标。

## 原理

- **前端发送**：Agent 通过 macOS 的辅助功能接口在后台操作：切到 Codex App 里的目标会话，写入输入框，再点发送。任意会话都能投，包括新建会话。
- **后端核对**：直接只读 `~/.codex` 里的会话记录。核对送达、读回复都只要几行文字，不用截图。
- **身份令牌**：发送时第一行写 `【投递】<发送方>·<编号> → Codex·<编号>`，回复时第一行写 `【回复】Codex·<编号> → <发送方>·<编号>`，谁发给谁一眼就能看清。

| 通道 | 工具 | 能投到哪里 | 截图 |
| --- | --- | --- | --- |
| 前端主通道 | Claude Computer use（后台 `app_*` 工具） | Codex App 里的任意会话，包括新建会话 | 写入或点击前截一张 0.1 倍的小图 |
| 前端备用通道 | [cua-driver](https://github.com/trycua/cua) 的辅助功能调用（`ui-*` 命令） | 同上 | 不截图 |
| 命令行兜底 | `codex exec` | 新建会话，以及 App 从没加载过的会话 | 不截图 |

## 安全设计

- 不覆盖草稿：输入框里只要不是占位文字，就停下来问你。
- cua-driver 备用通道要求完整会话 ID 和精确标签标题，点击发送前再核对标签与草稿；没有身份抬头的消息直接拒发。
- 只在后台操作：不接管全屏、不碰剪贴板、不点链接。
- 碰到资金、凭据、改规则、不可逆操作，或者迟迟没有进展，就停下来交还给你。

## 可选投递小鸟浮层（macOS）

运行 `sh overlay/build.sh` 构建 SkyLight/Core Animation 浮层。绘制进程不链接 AppKit；18 × 14 pt 的透明小鸟完全由 Swift 方格路径生成，展翅、收翅和左右镜像交给 Core Animation，不加载鸟的图片文件。稳定安装需签名身份，并将 `tech.marave.courier-overlay` 固定安装到 `~/Applications/courier-overlay.app` 后由 fenn 开启辅助功能；本机尚无签名身份，安装未验收。未授权时小鸟隐藏且不弹窗。进程只在有配对时运行，空配对约 3 秒退出；同一进程自绘小鸟图标，点击时按需启动独立 AppKit 配对面板。当前图标点击依赖系统已有的输入监控授权，未获授权时不会请求新权限，图标不可点击。面板提供显示开关、逐对关联/断开和退出；登录时启动使用 `SMAppService.mainApp`，默认关闭；无签名身份时无法实机验证注册。断开状态写入 `$COURIER_STATE_DIR/overlay/links.json`，投递退出码 5。

每对使用一个覆盖连线与两端圆圈的透明 CA 窗口，通过空事件区域设置点击穿透；没有移动鼠标的调用。物理点击与 key window 仍需桌面实测。浮层进程通过 AX 定位侧栏会话行。查找规则：Codex 在 `AXList` 下找五位编号开头的 `AXButton`；Claude 在 `AXWebArea` 下找四位编号开头且位于左侧 320 pt 内的 `AXButton`。重复 frame 去重，只取屏幕与滚动区可见行，再用行内标题 `AXStaticText` 的 frame 把鸟停在编号首字左侧；如果圆圈会越过窗口左边缘，就把圆心移到窗口内。每对画虚线、两个圈；同时显示的最多 10 对获得 10 种不同的线色，实心鸟身体和空心鸟描边与其圈线同色，断开时鸟变灰。飞行 2.5 秒，翅膀在展开和收起两态切换，飞行与落点使用 CAEmitterLayer 粒子，减弱动态效果时不发粒子。最多显示最近活跃的 10 对，其他配对保留在面板。AXObserver 驱动重定位，结果记入 `$COURIER_STATE_DIR/overlay/locate.log`；任一端看不到就隐藏。菜单开关写入 `$COURIER_STATE_DIR/overlay/config.json`。

Claude Computer use 发送前先运行 `python3 -I skills/courier/scripts/courier.py overlay check --from 'Claude Code·0064' --to 'Codex·00165'`；退出码 5 时停止投递，再运行 `overlay pair --from ... --to ... --state sending`。Codex→Codex 也支持。原生 App 监听 Codex rollout 文件并推进状态，Python 控制命令一次性退出；`watch`、`verify`、`wait` 也会更新。`COURIER_OVERLAY=0` 关闭浮层但不绕过断开门禁。DSH 属于第二期。

## 安装

**Claude Code**（插件）：

```bash
claude plugin marketplace add Maravetech/agent-courier
claude plugin install agent-courier@courier-marketplace
```

**任意 Agent，通过 [skills.sh](https://skills.sh)**（Vercel 的 `skills` 命令行，要求 Node 22.20 及以上）：

```bash
npx skills add Maravetech/agent-courier --skill courier -g          # 交互选择装到哪些 Agent
npx skills add Maravetech/agent-courier --skill courier -g -a codex -y
```

**其他 Agent**（Codex、OpenClaw、Hermes 等读技能目录的 Agent）：

```bash
git clone https://github.com/Maravetech/agent-courier
cd agent-courier && ./install.sh          # 把 skills/courier 软链到 ~/.agents/skills 等目录
./install.sh --check                      # 只检查，不改动
```

然后对照 **[PREREQUISITES.md](skills/courier/PREREQUISITES.md)** 逐项检查：macOS 授权、打开 Computer use、批准 Codex 访问、命令行登录、自检。不要跳过。

## 快速示例

```bash
C=skills/courier/scripts/courier.py
python3 -I $C find 00159                                  # 查会话 ID
python3 -I $C compose --from-agent "Claude Code" --from-session 0007 \
  --to <ID> --file body.txt --out msg.txt                 # 加身份抬头
# 用 Computer use 发送 msg.txt，或走备用通道：
python3 -I $C ui-switch "<完整标题>" && python3 -I $C ui-send --file msg.txt --session-id <ID> --expect-tab "<完整标题>"
python3 -I $C verify <ID> --text "<片段>" --since <UTC 时间>
python3 -I $C wait <ID> --text "<唯一投递片段>"
python3 -I $C watch <ID>             # 持续输出开工、完成、中止、等待确认
```

`ui-send` 只用于索引中已有的会话；新建会话用 Computer use 或 `send --new`。`wait` 以匹配到的投递消息为锚，即使回合已结束也能返回；中止或抬头不符会返回非零。离线测试不代表真实 Codex 界面已经送达。

## 环境要求

macOS、Codex 桌面 App、Python 3.8 及以上（只用标准库）。可选：带 Computer use 的 Claude 桌面 App、cua-driver、Codex 命令行。实测过的版本见 [PREREQUISITES.md](skills/courier/PREREQUISITES.md)。

## 配置

| 变量 | 默认值 | 含义 |
| --- | --- | --- |
| `CODEX_HOME` | `~/.codex` | Codex 会话记录所在目录 |
| `COURIER_STATE_DIR` | `~/.local/state/courier` | 命令行通道的日志目录 |
| `COURIER_AGENTS` | 任意合规名称 | 发送方白名单，逗号分隔 |
| `COURIER_SEND_LABELS` | `发送,Send,送信,Senden,Envoyer,Enviar` | cua-driver 通道识别「发送」按钮用的文字 |

## 开发

```bash
python3 -m unittest discover -s tests -v   # 离线测试，用假的 CODEX_HOME
claude plugin validate --strict .
```

参与贡献请先读 [CONTRIBUTING.md](CONTRIBUTING.md)，并遵守 [行为准则](CODE_OF_CONDUCT.md)。安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。

## 许可证

[MIT](LICENSE)
