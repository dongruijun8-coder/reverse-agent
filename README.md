# Reverse Skills

> Claude Code 逆向工程 Skill 套件 — 输入 APK，自动完成 7 阶段逆向分析，输出截流框架可用配置

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

## 解决什么问题

移动 App API 逆向常规流程：抓包→绕过 SSL pinning→破解签名→破解加密→打通认证→写插件。每个环节靠人工摸索，加固 App 还要应对反调试/崩溃/检测。一个 App 耗时数小时到数天。

Reverse Skills 把整套流程做成 Claude Code 的 5 个 Skill + 41 个 MCP 工具，输入 APK 路径即可全自动执行 7 个 Phase。根据 App 复杂度自动选择三路径输出：

| 路径 | 适用场景 | 产出 |
|------|---------|------|
| **全协议 (Path A)** | 无加固/轻量加固 | `config.json` → Dashboard 即用 |
| **Auth-only RPC (Path B)** | 加固 App，密钥已提取 | `config.json` + `frida_auth.js` → Frida 桥接认证 |
| **Full RPC (Path C)** | 加固 App，密钥不可提取 | `config.json` + `hook_send_msg.js` → Frida 全桥接 |

## 一条命令安装

```bash
git clone https://github.com/dongruijun8-coder/reverse-skills.git
cd reverse-skills
python preflight.py          # 检查依赖
claude                       # 启动 Claude Code（自动加载 5 个 Skill）
```

```powershell
# Windows 一键（PowerShell）
irm https://raw.githubusercontent.com/dongruijun8-coder/reverse-skills/main/install.ps1 | iex
```

```bash
# macOS/Linux 一键
curl -fsSL https://raw.githubusercontent.com/dongruijun8-coder/reverse-skills/main/install.sh | bash
```

## 快速开始

```
Claude Code 中:
用户: /reverse-orchestrator /path/to/app.apk

Claude 自动执行 7 个 Phase:
  Phase 0:    静态分析 → 加固检测 → 设备指纹/IM SDK 识别 → 案例匹配 → 路径初判
  Phase 0.5:  环境准备 → 设备兼容性检测 → 自动选择 hluda/frida/gadget → CA 证书安装
  Phase 1:    App 安装 → 数据库提取 → 凭据提取 → shell 默认头
  Phase 2:    抓包 → SSL 绕过 → 冷启动捕获 → UI 遍历 → 端点枚举 → 双认证检测
  Phase 3:    三态对照实验 → 错误诊断 → 算法逆向 → 签名/加密破解 → 密钥派生追踪
  Phase 4:    认证链编排 → 设备注册 → 会话建立 → 令牌验证 → 路径最终确认
  Phase 5:    生成 config.json (+ frida_script.js for RPC) → 质量门禁 → 案例归档

输出:
  全协议:     projects/<app>/<app>-config.json + runtime.json
  Auth-only:  projects/<app>/<app>-config.json + frida_auth.js + runtime.json
  Full RPC:   projects/<app>/<app>-config.json + hook_send_msg.js + runtime.json
```

**断点恢复：** 会话中断后输入 `resume <app名>` 自动恢复，保留所有中间产物，端点回归检查防止静默失效。

**逆向报告：** 全程维护 `workflow-report.md`，每个 Phase 自动追加，最终生成完整工作报告。

## 覆盖能力

### 加固方案（8 种 + 模拟器检测）

| 加固 | .so 特征 | 绕过策略 |
|------|----------|----------|
| 网易易盾 | libnesec.so | hluda attach + Magisk DenyList + 最小化 hook |
| 360 加固 | libjiagu.so | frida 16.x + setInterval 轮询等待类加载 → H5 降级 |
| 腾讯乐固 | libshella-*.so / libtup.so | Frida Gadget → H5 降级 |
| 爱加密 | libexec.so / libexecmain.so | LSPosed → Frida 降级 |
| 梆梆加固 | libDexHelper.so | Frida Gadget → H5 降级 |
| 爱加密(旧) | libijmdata.so | 同爱加密 |
| 网易云盾 | libnesec.so (变体) | 同网易易盾策略 |
| 无加固 | — | jadx 反编译 + Frida 全量 Hook |
| 模拟器检测 | libemulatordetector.so | Magisk Hide + Props Config |

### 注入失败回退链

```
frida-server 失败
  → hluda-server（x86_64 兼容 + 反检测）
    → frida-gadget（重打包注入）
      → LSPosed（Xposed 模块）
        → 静态分析（H5/流量差分）
```

### 签名算法（6 种）

MD5+Key 后缀、HMAC-SHA256、自定义排序哈希、多层嵌套签名、XOR Pair（三 key 体系）、Native Bridge 签名

### 加密方案（6 种）

AES-128-ECB、AES-128-CBC、AES-GCM、RC4、RSA 公钥、双层加密（外层 pub_enc + 内层字段加密）

### 认证模式（5 种）

Token 链、Sign Token 链（动态 sign_key 下发）、Ticket 会话（无登录凭据）、设备绑定会话（devicetoken → 密钥派生 → clientsession）、标准 OAuth2

### 设备指纹 SDK 检测

| SDK | .so | header | 影响 |
|-----|-----|--------|------|
| 数美 | libsmsdk.so | `smdeviceid` | 冷启动必捕，参与风控 |
| 网易 Device Token | libne.so / libnesec.so | `devicetoken` | 会话绑定密钥派生 |
| TrustDevice | libtrustdevice.so | 自定义 | SDK 版本相关 |

### 第三方 IM SDK 检测

| SDK | .so 特征 | 协议 | 处理 |
|-----|---------|------|------|
| 融云 | libRongIMLib.so | TCP（非 HTTP） | 提取 rongCloudToken，标记 external protocol |
| TencentIM | libImSDK.so | TCP | 提取 timSig，标记 external protocol |
| 环信 | libhyphenate*.so | TCP | 同 |

## 架构

```
Skills（决策层）
  reverse-orchestrator         # 主控 — 7 Phase 调度 + 三路径决策 + 护栏规则
  reverse-apk-analyzer         # Phase 0 — APK 静态分析 + 路径分类
  reverse-js-analyzer          # Phase 3 — JS 签名提取 + config_patch
  reverse-crypto-detector      # Phase 3 — 加密识别 + config_patch
  reverse-auth-flow-composer   # Phase 4 — 认证链编排 + RPC targets
       │
MCP 工具层（执行层）— 41 tools
  adb(8)  apk(5)  crypto(5)  data(2)  hook(3)
  pipeline(3)  proxy(4)  state(8)  toolkit(3)

       │
CLI 入口
  bin/reverse                  # reverse <tool_name> '<json_args>'
  bin/reverse.bat              # Windows 包装器
       │
知识层
  kb/patterns/                 9 模式库 + 12 个 Frida 模板 + 5 级退出条件
  kb/case_library/             自动累积案例（含可复用策略 / 签名 / 认证流程）
  kb/_proposals/               自进化提案（Agent 发现新模式自动写入）
  kb/compatibility.json        设备兼容性矩阵（CPU / Android / Frida 版本）
  kb/confidence_rules.json     8 类置信度评分（sign / crypto / packer / auth / 等）
  kb/config_schema.json        截流框架 App Config JSON Schema
  kb/injection_strategies.json 注入策略响应式决策树
       │
输出 — 三路径
  全协议        → <app>-config.json + runtime.json
  Auth-only RPC → <app>-config.json + frida_auth.js + runtime.json
  Full RPC      → <app>-config.json + hook_send_msg.js + runtime.json
```

### Skill vs MCP 工具

| 维度 | Skill（.md 文件） | MCP 工具（.py 函数） |
|------|-------------------|---------------------|
| 做什么 | 决策、编排、策略选择 | 执行、操作、计算 |
| 谁调用 | Claude 加载后内联推理执行 | Skill 逻辑中按需调用 |
| 例子 | "匹配案例库 → 加载假设" | `crypto_aes(mode="GCM", ...)` |

## 功能亮点

- **三路径自适应** — 无加固→全协议；加固+密钥已提取→Auth-only RPC；加固+无密钥→Full RPC
- **Phase 0.5 环境准备** — 自动检测设备 CPU/Android 版本，查兼容性矩阵，选择 hluda/frida/Gadget
- **Frida 安全分级** — Safe/Dangerous/Unstable 三级操作，NIS App 8 条反模式规则，禁止枚举反射
- **Frida 工具兼容矩阵** — 各版本组合（16.x/17.x + x86_64/ARM64）已知问题自动标记
- **12 个 Hook 模板 (T1-T12)** — 含 OkHttp URL 全量记录(T11)、360 类加载轮询(T10)、密钥派生追踪(T9)、双认证(T12)
- **案例复用** — Phase 0 匹配历史案例后自动预加载 sign/crypto/auth/hook 假设
- **参数三态对照实验** — 发现 sign 参数后先做 OMIT/GARBAGE/VALID 实验，避免逆向不校验的参数
- **错误诊断优先级链** — 4 步排查（业务错误→缺字段→参数值→Auth/Sign），杜绝错误归因
- **冷启动捕获协议** — 自动清除数据→捕获 App/init→提取 devicetoken/clientsession→会话绑定密钥追踪
- **端点回归检查** — 恢复会话时自动验证先前确认的端点是否仍可用，检测服务端变更
- **逆向报告** — 全程维护 workflow-report.md，每 Phase 自动追加，含问题与解决方案
- **7 个护栏规则** — 策略切换暂停、packer 判定人工确认、重试上限+冷却、Phase 跳转记录等
- **config_scratch 渐进写入** — 各 Phase 持续更新 `config_scratch.json`，最终 Phase 5 组装正式输出
- **CLI 入口** — `reverse <tool> '<json>'` 统一调用全部 41 个工具
- **断点恢复** — 每 Phase 自动存档状态，中断可恢复，失败追踪重试次数
- **质量门禁** — 全协议/RPC config 结构校验、模板变量闭环、方法引用闭环
- **知识自进化** — Agent 发现新模式自动写提案，人工 review 后合并到正式 KB
- **平台兼容** — Windows MSYS2 路径自动处理、adb 命令加 `MSYS_NO_PATHCONV=1`、GBK 编码处理

## 前置依赖

| 工具 | 用途 | 安装 |
|------|------|------|
| Python 3.12+ | MCP 工具运行 | `winget install python` |
| mitmproxy | HTTP 抓包 | `pip install mitmproxy` |
| adb | 设备控制 | Android SDK Platform Tools |
| jadx (可选) | APK 反编译 | `winget install jadx` |
| Frida (可选) | Runtime Hook | `pip install frida-tools` |

运行 `python preflight.py` 检查所有依赖。

## 文件结构

```
reverse-skills/
├── .claude/
│   ├── skills/                 5 个 Skill 定义（Claude Code 自动发现）
│   └── rules/                  5 个规则文件（反逆向策略 / 质量门禁 / 安全 / 并行 / 知识反馈）
├── kb/
│   ├── patterns/               9 模式库 + 12 Frida 模板 + 5 级退出条件
│   ├── case_library/           案例索引 + 可复用策略
│   ├── _proposals/             自进化提案
│   ├── compatibility.json      设备/Frida 版本兼容性矩阵
│   ├── confidence_rules.json   8 类置信度评分（sign/crypto/packer/auth/key/device/third-party/hook）
│   ├── config_schema.json      截流框架 App Config JSON Schema
│   └── injection_strategies.json 注入策略响应式决策树
├── mcp_tools/                  41 个 MCP 工具（9 类）+ MCP Server
│   ├── server.py               MCP Server 入口
│   ├── adb_tools.py            ADB 设备交互（8 tools）
│   ├── apk_tools.py            APK 解包/检测/反编译（5 tools）
│   ├── crypto_tools.py         加密/解密/签名验证（5 tools）
│   ├── data_tools.py           数据提取/文件解析（2 tools）
│   ├── hook_tools.py           Frida/LSPosed hook 管理（3 tools）
│   ├── pipeline_tools.py       分析管线（JS/crypto/案例匹配，3 tools）
│   ├── proxy_tools.py          mitmproxy 流量代理（4 tools）
│   ├── state_tools.py          状态管理/存档/恢复（8 tools）
│   └── toolkit_bridge.py       工具桥接/脚手架（3 tools）
├── tests/                      自动化测试
│   ├── agent_tests/            Phase 0/2/3 测试用例
│   └── fixtures/               测试样本
├── bin/
│   ├── reverse                 CLI 入口（统一调用 41 个工具）
│   └── reverse.bat             Windows CLI 包装器
├── docs/
│   ├── specs/                  设计文档（Agent / Config-driven output）
│   └── superpowers/plans/      实施计划
├── skill_workflow_report.md    实战逆向技术报告
├── smoke_test.py               冒烟测试
├── preflight.py                前置依赖检查
├── install.ps1                 Windows 一键安装脚本
├── install.sh                  macOS/Linux 一键安装脚本
└── README.md                   本文件
```

## 质量门禁

### 全协议 config.json
- 5 个顶层字段全部存在且类型正确
- `meta.config_schema` 必须为 `"2.0"`
- `server.base_url` 以 `https://` 开头
- `server.default_headers` 至少含 2 个字段（含 User-Agent 或 clienttype）
- pipeline 四类处理器全部非 null
- 模板变量 `{{...}}` 引用字段必须在 output_mapping 或 runtime_config 有定义
- body 中不确定的固定字段填抓包字面值，不做猜测

### RPC config.json
- 全协议所有规则
- `frida.enabled=true`，package 为实际包名
- `frida.script` 指向的 .js 文件存在且非空
- `sendText(uid, text)` 返回 JSON 字符串
- pipeline 中所有 frida-rpc 引用的 rpc_method 在 script rpc.exports 中存在

### 阶段门禁 (Stage Gate)
进入 Phase 5 前必须满足：
- 所有核心端点 `_verified=true`
- 所有参数完成三态实验（`_required` + `_validated` 已填写）
- Script 从 config 读参数，不硬编码 → 零外部依赖

## 知识自进化

Agent 逆向过程中发现新模式自动写提案到 `kb/_proposals/`：

```bash
ls kb/_proposals/20*.json       # 查看待合并提案
# 提案含完整证据链（首次发现、验证要求、验证结果）
# 人工 review → 合并到正式 KB → 删除已合并提案
```

可自动发现并提案的类型：
- 新签名模式
- 新加密模式
- 新加固方案
- 反模式突破（之前不可行的操作在新版本可行）
- 退出条件修正
- 新认证模式

## 实战验证

本套件经过多个真实 App 验证：

| App | 加固 | 签名 | 加密 | 认证 | 路径 | 关键点 |
|-----|------|------|------|------|------|--------|
| 双鱼部落 | NIS (libnesec.so) | 排序+MD5 | AES-CBC+密钥派生 | 设备绑定会话 | Auth-only RPC | hluda 绕过 NIS |
| 梦音 | 无 | Sign Token Chain | AES-ECB | Ticket 静默 | 全协议 | 安全 hook 白名单 |
| WeFun | 无 | 双认证(Native+H5) | 无 | Sign Token | 全协议 | 验证优先策略 |
| HiFun | 360 | XOR Triple | Aes-CBC | Frida RPC | Full RPC | 360 延迟加载 |

详情见 `skill_workflow_report.md` — 实战逆向技术报告。

## 安全 & 合规

- **Device Safety** — 仅在 userdebug/eng 构建上 `adb root`，禁止修改生产分区
- **Network Safety** — 限速 5 req/s / 50 req/min，429 自动退避
- **Data Safety** — 生成代码不含真实凭据（占位符替代），案例库脱敏
- **File Safety** — 不覆盖已有 api_spec.json（自动备份 .bak）

## 更新知识库

逆向过程中 Agent 发现新模式时自动提交提案到 `kb/_proposals/`，人工 review 后合并：

```bash
ls kb/_proposals/20*.json       # 查看待合并提案
# review → 合并到正式 KB → 删除已合并提案
```

## 项目状态

Active development. 详见 [ISSUES.md](./ISSUES.md) 和 [workflow-report.md](./skill_workflow_report.md)。
