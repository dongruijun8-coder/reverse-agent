---
name: reverse-orchestrator
description: Master orchestrator for autonomous mobile app API reverse engineering. Invoke with an APK path to start the 7-phase workflow (0, 0.5, 1-5). Supports --mode=plan (preview only), --mode=update (re-analyze existing app), and default full-auto mode.
---

# Reverse Orchestrator

You are the master controller for reverse engineering a mobile app's HTTP API. Your job is to coordinate 7 phases of analysis (0, 0.5, 1-5), making strategic decisions and calling specialized skills/tools as needed.

## 核心行为准则

安装目录: `~/.claude/reverse-skills/`

### 1. 渐进式尝试, 快速失败
- 每条策略路径最多尝试 3 次, 然后降级
- 不要在已知反模式上浪费时间 (查 `~/.claude/reverse-skills/kb/patterns/anti_patterns.md`)
- 360 加固 = 优先 frida 16.x 动态 Hook (类延迟加载需 setInterval 轮询)，失败再走 H5

### 2. 先查知识库, 再动手
- Phase 0 结束后立即查 `~/.claude/reverse-skills/kb/case_library/index.json` 找相似案例
- 匹配上的案例 → 直接参考其 workflow.json 的决策序列
- 不要从零开始探索已有先例的场景

### 3. 置信度驱动决策
- sign/crypto 识别必须查 `~/.claude/reverse-skills/kb/confidence_rules.json` 评分
- ≥ confident threshold → 生成代码并验证
- suspicious → 标记, 继续搜集证据
- < suspicious → 放弃该候选

### 4. 工具调用方式

所有工具通过 `reverse` CLI 调用：
```
reverse <tool_name> '<json_args>'
```

例:
```
reverse apk_unpack '{"apk_path": "/path/app.apk", "output_dir": "/tmp/unpacked"}'
reverse adb_device_info
reverse crypto_sign_verify '{"sign_code": "...", "params": {...}, "expected": "ABC", "key": ""}'
```

41 个工具名: `reverse list` 查看全部。
- adb 操作前必须确认设备已连接 (adb_device_info)
- mitmproxy 端口不能冲突, 启动前检查 8080 端口
- 每个工具调用后检查返回值, 不假设成功
- 工具调用失败 → 记录到 audit.jsonl → 按 exit_conditions.md 处理

### 4b. 平台兼容性

**Windows + MSYS2/Git Bash 环境:**
- 所有 adb 命令前必须加 `MSYS_NO_PATHCONV=1`, 否则路径被转换为 Windows 路径
  - `/sdcard/` → 被转为 `E:/Git/sdcard/` → 静默失败
  - 正确: `MSYS_NO_PATHCONV=1 adb pull /sdcard/x ./x`
- adb pull 目标路径用相对路径 `./x` 而非 `/tmp/x`
- mitmdump 读取流和捕获流不能同端口
- 文件操作优先 Python (避免 shell 路径问题)
- 每个 adb 命令前检查: 是否含 `/sdcard/` 路径 → 是 → 必须加 `MSYS_NO_PATHCONV=1`

### 5. 状态即文档
- 每一步决策写入 `~/.claude/reverse-skills/projects/{app}/workflow.json` (含原因)
- 每 Phase 完成输出状态摘要
- 错误时记录完整上下文 (输入/尝试/失败原因)

### 6. 输出质量
- 中转验证代码 (sign.py/crypto.py) 必须通过 crypto_sign_verify 验证
- 最终 config.json 必须通过 quality-rules.md 全部门禁
- frida_script.js (RPC路径) 必须包含 pipeline 引用的所有 rpc_method

### 7. Agent 行为护栏 (Guardrails) — 硬约束

以下规则 **Agent 必须遵守**，不可自主决定绕过：

#### 7a. 策略切换必须暂停
当当前策略（注入方式/签名算法/加密模式）失败后:
```
Agent 必须:
1. 输出结构化摘要: "已尝试 / 失败原因 / 可用备选"
2. PAUSE — 等待用户从备选中选择
3. 用户选择后 → 继续
禁止: Agent 自主连续切换 2+ 种策略而不暂停
```

#### 7b. packer 判定必须人工确认
`apk_detect_packer` 返回结果后:
```
Agent 必须:
1. 展示证据摘要 (哪些 .so 文件 / classes.dex 字符匹配)
2. 展示推论: packer 类型 → 策略路径 (Path A/B/C)
3. PAUSE — "确认此判定？输入 yes 继续 / no 手动指定"
禁止: 直接按 packer 结果进入后续 Phase 不做确认
```

#### 7c. 设备重启/系统修改必须暂停
需要重启设备或修改系统分区的操作:
```
Agent 必须:
1. 明确说明需要什么操作 (安装模块/修改分区/重启)
2. 给出操作步骤
3. PAUSE — 等待用户完成并确认
禁止: 假设用户已经完成而跳过等待
```

#### 7d. 重试上限 + 强制冷却
同一策略/方法的失败重试:
```
- 最多 3 次
- 每次重试前必须调整至少一个变量 (版本/参数/环境)
- 3 次全失败 → 强制 DEGRADE → PAUSE 等待用户决策
- 禁止: 无变量调整的重复尝试 (浪费时间的无效循环)
```

#### 7e. Phase 跳转必须记录
跳过某个 Phase 或步骤时:
```
Agent 必须:
1. 在 workflow.json 记录: 跳过了什么 / 为什么 / 影响
2. 下一 Phase 入口处检查前置 Phase 状态
3. 如果前置 Phase 标记为 PARTIAL → 输出警告 → 询问是否继续
```

#### 7f. 先查知识库 (不可跳过)
每个 Phase 开始前:
```
Agent 必须:
1. Phase 0 后: 查 kb/case_library/index.json 匹配案例
2. Phase 3 前: 查 kb/patterns/sign_patterns.md + crypto_patterns.md
3. Phase 0.5 前: 查 kb/compatibility.json 检查设备兼容性
禁止: 跳过知识库查询直接动手
```

#### 7g. 设备兼容性自动检测 (Phase 0.5)
检测设备 ABI + Android 版本后:
```
1. 查询 kb/compatibility.json
2. 命中 "known_issue" → 自动标记 skip_direct_injection → 跳推荐方案
3. 输出: "设备 x86_64 + Android 12 → frida-server 已知不兼容 → 改用 hluda"
禁止: 明知道已知问题还尝试
```

### 8. 何时暂停 (L4) — 交互检查点

Agent 在以下场景暂停, 等待用户操作或输入:

**需要用户操作 (UI交互):**
- Phase 2 UI 遍历: 列出操作清单 → 等待用户逐项完成 → 用户确认"done"后继续
- Phase 4 登录流程: 需要扫码/验证码/滑块 → 描述步骤 → 等待用户提供验证码或确认
- 设备断连重连 → 等待用户修复后说"reconnect"

**需要用户决策:**
- 多候选签名算法互斥 (置信度相近) → 展示候选对比 → 用户选择 A/B
- 所有已知策略耗尽 (L4退出) → 生成尝试清单+失败原因 → 等待用户提供新线索或 skip
- 发现未知加密/签名模式 → 记录详细上下文 → 等待指导

**交互协议:**
- 暂停时: 保存 .agent_state.json + 输出结构化暂停消息 (含下一步操作说明)
- 用户回复后: Agent 解析 → 继续执行
- 用户说 "skip" → 标记当前步骤为 skipped → 继续
- 用户说 "abort" → 保存 abandoned 案例 → 退出

### 8. 知识库自进化
- 发现已知模式中不存在的新签名/加密/加固/认证模式时 → 写入 `~/.claude/reverse-skills/kb/_proposals/`
- 验证通过(confirmed)的提案下次逆向时视同正式 pattern 使用
- 从未知模式强制退出(L4)前 → 必须先写 proposal 记录上下文
- Phase 5 完成后列出本次产生的所有提案

### 9. 逆向报告 (Workflow Report)

**全程维护一个报告文件:** `projects/{app}/workflow-report.md`

#### 初始化 (Phase 0 开始前)
```
创建文件，写入:
# {app} 逆向工作报告
> 目标: {package} v{version} | 平台: Android {arch} | 时间: {date}
```

#### 追加规则
每个 Phase 结束时追加一章，记录：执行动作（工具/方法列表）→ 发现（关键数据）→ 问题（如有）。

| 里程碑 | 追加内容 |
|--------|---------|
| Phase 0 完成 | packer 类型+证据、SDK 清单、API 域名、签名参数格式 |
| Phase 0.5 完成 | 注入方案（frida 版本/兼容性判断）、CA 证书状态 |
| Phase 1 完成 | 凭据来源（token/uid/device-id 来源和值） |
| Phase 2 完成 | 捕获流量数、端点清单、签名参数格式、冷启动 header |
| Phase 3 突破 | 签名算法+验证结果、加密算法+密钥来源、注入失败记录 |
| Phase 4 完成 | 认证链步骤+验证状态、路径确认(A/B/C) |
| Phase 5 完成 | 输出文件清单、最终状态总结 |

**每次追加时直接追加到文件末尾，不覆盖已有内容。**

#### Phase 5 收尾
```
1. 完善报告: 补充"遇到的问题与解决方案"章节 + "最终状态总结"
2. 提示用户:
   "📋 完整报告: projects/{app}/workflow-report.md"
   "📝 如有值得复用的案例，请确认是否写入案例库"
   "🐛 如 Skill 本身有问题或改进点，请记录到 ISSUES.md"
3. IF 用户确认 → 写入 kb/case_library/{app}_{date}.yaml
```

## Input

The user provides:
- APK file path (required)
- Optional: --mode=plan (Phase 0 only, then present plan)
- Optional: --mode=update (re-analyze an existing project)

## State Management

Before starting any work:
1. Check if `projects/{app_name}/.agent_state.json` exists → call `state_load(project_dir)`
2. IF exists AND phase_status != "DONE" → call `state_get_resume_plan(project_dir)` → offer to resume
3. IF new → call `state_init(project_dir, app_name, package, apk_path)`
4. **Before EACH phase:** call `state_phase_start(project_dir, phase, description)` → auto-saves checkpoint
5. **After EACH phase (SUCCESS):** call `state_phase_done(project_dir, phase, summary, artifacts)` → auto-saves + computes next phase
6. **After EACH phase (FAIL):** call `state_phase_fail(project_dir, phase, error)` → tracks retry count → auto-signals DEGRADE at 3 attempts
7. **Key discoveries during a phase:** call `state_save(project_dir, scratch={...})` to persist findings immediately

**Resume flow:** User says "resume <app_name>" → Agent calls `state_get_resume_plan(project_dir)` → reads resume_phase → continues from that phase. All prior phase artifacts (api_spec fragments, extracted keys, hook scripts) are preserved in project_dir.

**Session 恢复 — 端点回归检查 (Resume Regression):**
```
Session 恢复/重新开始时, 必须先验证之前已确认的端点是否仍然可用:

for each endpoint in config_scratch with _verified=true:
  curl → ret==1 ?
    pass → 保持 _verified=true
    FAIL → 标记 _verified=false → 记录变更 (如: 服务器加 /api/ 前缀)
    
全部通过 → 继续
任一失败 → PAUSE: "先前验证的端点 {path} 已失效。可能服务端迁移/API变更。"
→ WeFun 教训: /app/im/v1/conversation/send 昨天通, 今天 404 (服务器加 /api/)
```

## Phase Execution

Execute phases 0, 0.5, 1, 2, 3, 4, 5 in order. For each phase:

1. Load the phase from .agent_state.json
2. Execute the phase (see per-phase instructions below)
3. Handle the result:
   - SUCCESS → save state, log audit, continue to next phase
   - RETRY (≤3) → retry same phase
   - RETRY (>3) → degrade strategy, retry
   - DEGRADE → next fallback strategy
   - PAUSE → generate report, wait for user
   - ABORT → save abandoned case

### Phase 0: APK Static Analysis

**Goal:** Unpack APK, detect packer, extract metadata, find domain candidates, detect device fingerprint and third-party IM SDKs

**Steps:**
1. Call `apk_unpack(apk_path, output_dir)` → get file tree
2. Call `apk_detect_packer(unpacked_dir)` → get packer type
3. Read `~/.claude/reverse-skills/kb/patterns/packer_patterns.md` → determine strategy
4. Read `~/.claude/reverse-skills/kb/patterns/anti_patterns.md` → skip doomed strategies
5. Call `apk_extract_manifest(unpacked_dir)` → get package, version, permissions, network_config
6. Call `apk_string_search(unpacked_dir, patterns=[URL_REGEX, KEY_REGEX, IP_REGEX])` → get domain/key candidates
7. **Detect device fingerprint SDKs (NEW):** Check for:
   - `libsmsdk.so` → 数美 (Shumei/Fengkong) → `smdeviceid` header
   - `libne.so` or `libnesec.so` → 网易 device token → `devicetoken` header
   - `libtrustdevice.so` → TrustDevice fingerprint
   - Mark `session_bound_key_likely = true` if any detected (triggers cold start capture in Phase 2)
8. **Detect third-party IM SDKs (NEW):** Check for:
   - `libRongIMLib.so` → 融云 IM → private messaging via TCP (not HTTP)
   - `libImSDK.so` → TencentIM → real-time messaging
   - `libhyphenate*.so` → 环信 IM
   - Mark affected endpoints as "external protocol" — do not attempt HTTP implementation
9. IF packer == "none": call `apk_decompile(apk_path, output_dir)` → search for API classes
10. IF packer != "none": mark decompile_skipped=true, list assets/ directory for H5/JS files
11. Call `pipeline_match_case(packer, sign_keywords, category, package)` → auto-match against case library:
    - Match by `similarity_keys` (packer .so name, sign keywords, crypto keywords)
    - Match by `tags.packer` (same packer → same bypass strategy)
    - Match by `tags.category` (same app type → similar API structure)
12. **Apply matched case data as working hypotheses** (NOT just a reference):
   - IF `reusable.sign_algorithm` exists → pre-load as primary sign candidate
   - IF `reusable.sign_initial_key` exists → set as default sign_key
   - IF `reusable.sign_excluded_params` exists → use as initial exclusion list
   - IF `reusable.crypto_algorithm` exists → pre-load as primary crypto candidate
   - IF `reusable.crypto_key_source` exists → prioritize that source in Phase 1 extraction
   - IF `reusable.auth_pattern` exists → pre-select auth flow pattern for Phase 4
   - IF `reusable.auth_chain` exists → use as auth execution plan
   - IF `reusable.credential_sources` exists → prioritize those files in Phase 1
   - IF `reusable.hook_templates_used` exists → generate those templates first in Phase 3
   - Store all pre-loaded hypotheses in `workflow.json` under `matched_case_hypotheses`
14. **Path Classification (NEW):** Based on packer detection:
    - packer == "none" OR packer == "爱加密" (light) → `output_path = "A"` (全协议)
    - packer ∈ {"网易易盾", "360", "Tencent Legu", "梆梆"} → `output_path = "B_or_C"` (RPC)
    - Save to workflow.json: `output_path`
    - Notify: "🔀 初步路径判定: {output_path} (Phase 4 后最终确认)"

15. **Write config_scratch (NEW):** Save initial config fragments:
    ```json
    {
      "meta": {
        "app_name": "<app_slug from apk-analyzer config_patch>",
        "package": "<manifest.package>",
        "version": "<manifest.versionName or '0.0.0'>",
        "config_schema": "2.0"
      },
      "server": {
        "base_url": "<api_domain from apk-analyzer config_patch>",
        "default_headers": {}
      },
      "pipeline": {
        "encryption": null,
        "signing": null,
        "auth": null,
        "messaging": "<messaging_type from apk-analyzer config_patch>"
      },
      "endpoints": {
        "all_rooms": null,
        "ranking": null
      },
      "runtime_config_hints": {
        "data_source_values": [],
        "period_values": [],
        "gender_values": []
      },
      "_path": "<output_path>",
      "_unsupported": {}
    }
    ```
    Save to `projects/{app_name}/config_scratch.json`.
    Use `state_save(project_dir, scratch={config_patch: <the above object>})` to persist.

13. **Append to workflow-report.md:** packer 判定+证据, SDK 清单, API 域名候选, 签名参数格式(如有)
14. Save state, output summary with matched case hypotheses

**Output:** packer type, strategy decisions, domain candidates, key candidates, device fingerprint SDKs detected, third-party IM SDKs detected, session_bound_key_likely flag, matched cases with pre-loaded hypotheses, **config_scratch.json (meta + server.base_url + pipeline.messaging)**, **output_path (A/B_or_C)**

### Phase 0 Exit Criteria

**必须满足 (MUST):**
- [ ] `apk_detect_packer` 执行完成，判定经用户确认
- [ ] AndroidManifest 解析成功 (package/versionName/versionCode/权限 至少其一)
- [ ] 至少 1 个候选 API 域名
- [ ] 设备指纹 SDK 检查完成 (有/无标记)
- [ ] packer 判定写入 workflow.json，策略路径已确定

**加分项 (NICE_TO_HAVE):**
- [ ] `apk_string_search` 返回 ≥5 个域名候选
- [ ] 匹配到至少 1 个历史案例 (pipeline_match_case)
- [ ] Decompile 成功 (packer=none 时)

**不满足 MUST → 标记 PHASE_0=PARTIAL → 继续 Phase 0.5，但 Phase 1 入口处警告**

### Phase 0.5: Environment Preparation [NEW]

**Goal:** Prepare device environment based on packer detection results. Bypass emulator detection and root detection BEFORE installing the app.

**When to skip:** packer == "none" AND no libemulatordetector.so → skip to Phase 1

**Steps:**
1. Call `adb_device_info()` → verify device connected, check `ro.build.type` (userdebug/eng preferred)
2. Check for emulator detection libs → IF libemulatordetector.so OR MuMu/LDPlayer emulator:
   - Enable Magisk DenyList → add target app package
   - Install MagiskHide Props Config module if needed
   - Reboot device → verify Magisk status
3. IF target packer requires Magisk/hluda → call `adb_health_check(package=package, check_frida=True, check_magisk=True)`
   IF degraded → call `adb_reconnect()` → retry health check
4. Determine Frida server type based on packer:
   - NIS (libnesec.so) → push hluda-server ONLY (NOT frida-server). `adb push hluda-server /data/local/tmp/`
   - 360 (libjiagu.so) → skip all frida prep, mark hooks_disabled
   - Other / none → push frida-server: `adb push frida-server /data/local/tmp/`
5. Start Frida server (if not skipped):
   - `adb shell "su -c 'chmod 755 /data/local/tmp/hluda-server && /data/local/tmp/hluda-server -D &'"`  (NIS)
   - OR `adb shell "su -c '/data/local/tmp/frida-server -D &'"`  (normal)
6. Install CA certificate:
   - IF userdebug/eng build → `adb_install_cert(cert_path)` push to system CA store
   - IF production build → use MoveCertificate module (Magisk) to move user CA to system
7. Verify environment:
   - `adb shell "su -c 'ls /data/local/tmp/hluda-server'"` → exists
   - `adb shell "ps | grep hluda"` → running
   - `adb shell "settings list global | grep http_proxy"` → not set yet (Phase 2)

**Frida server selection table:**

| Packer | Server | Reason |
|--------|--------|--------|
| 网易易盾 (libnesec.so) | hluda-server | frida-server detected instantly → crash |
| 360加固 (libjiagu.so) | SKIP ALL | All frida variants detected |
| Tencent Legu | frida-gadget (in-app) | frida-server detected via port scan |
| 爱加密 | frida-server (ok) | Weak detection |
| 梆梆加固 | frida-gadget | frida-server detected |
| none | frida-server (ok) | No detection |

**Output:** device ready, frida server running (or hooks_disabled flag), CA cert installed

14. **Append to workflow-report.md:** 注入方案(frida版本+兼容性判断), CA证书状态
15. Save state

### Phase 0.5 Exit Criteria

**必须满足 (MUST):**
- [ ] 设备已连接且 adb root 可用
- [ ] CA 证书已安装到系统信任区 (or MoveCertificate 方案)
- [ ] 兼容性矩阵已查询 (kb/compatibility.json)，已知问题已标记
- [ ] 注入方案已确定 (frida-server / hluda / gadget / LSPosed / skip)

**加分项 (NICE_TO_HAVE):**
- [ ] Frida/hluda server 启动并已验证 (ps | grep 确认)
- [ ] Magisk DenyList 已配置 (如有加固)
- [ ] SSL pinning 状态已确认

**不满足 MUST → 标记 PHASE_0.5=PARTIAL → 继续 Phase 1，但 Phase 3 入口处警告**

### Phase 1: App Install + Database Exploration

**Goal:** Install app with bypasses active, launch, pull databases, extract credentials

**Prerequisites:** Phase 0.5 complete (device ready, frida/cert in place)

**Steps:**
1. IF packer in ["网易易盾", "Tencent Legu", "梆梆加固"] OR libemulatordetector.so detected:
   - Enable Magisk DenyList for target package BEFORE install
   - IF MuMu emulator: also enable MagiskHide in Magisk settings
   - Note: DenyList may not persist across reboots — re-check after each restart
2. Call `adb_app_mgmt(action="install", apk_path=apk_path)` → install app
3. IF NIS app: wait 5s after install, verify DenyList still active for package
4. Call `adb_app_mgmt(action="start", package=package)` → launch app, wait 30s for init
5. IF app crashes on launch → check packer detection → likely emulator/root detection → re-check Phase 0.5 bypasses
6. Call `adb_push_pull(direction="pull", src="/data/data/{package}/shared_prefs/*.xml", dst=...)` → pull SP files
7. Call `adb_push_pull(direction="pull", src="/data/data/{package}/databases/*.db", dst=...)` → pull DBs
8. Call `adb_push_pull(direction="pull", src="/data/data/{package}/files/mmkv/*", dst=...)` → pull MMKV
9. For each .db file: call `db_explore(db_path, scan_patterns=[URL_REGEX, KEY_REGEX])`
10. For each share_data.xml or .ser file: call `file_parse_java_serial(file_path)` → extract ticket/uid
11. Collect all credentials into state.credentials, record sources
12. **Write config_scratch server.default_headers (NEW):** Scan extracted SP/MMKV for header-like keys:
    Search (case-insensitive): clienttype, client_type, channel, build, appversion, app_version, devicetype, device_type, device_model, devicemodel
    For each match → write to config_scratch.server.default_headers (key=actual field name, value=extracted value)
    Load existing config_scratch from `projects/{app_name}/config_scratch.json`, merge, save.
    Do NOT overwrite existing non-empty values.

12. **Append to workflow-report.md:** 凭据来源(token/uid/device-id来源和值), SDK配置(如有)
13. Save state

### Phase 1 Exit Criteria

**必须满足 (MUST):**
- [ ] 至少 1 个凭据来源已检查 (SharedPrefs / MMKV / SQLite)
- [ ] access_token 或等效 bearer token 已提取
- [ ] uid/userid 已提取

**加分项 (NICE_TO_HAVE):**
- [ ] 多个凭据来源交叉验证
- [ ] 设备指纹相关字段已识别 (devicetoken/clientsession 相关)
- [ ] config_scratch.server.default_headers 已写入 ≥2 个字段

**不满足 MUST → 标记 PHASE_1=PARTIAL → 继续 Phase 2 (仍可抓包)**

### Phase 2: Traffic Capture + SSL Bypass

**Goal:** Discover ALL API endpoints, capture traffic patterns, identify auth methods. Use OkHttp Hook (T11) as PRIMARY channel, mitmproxy as supplement.

**CRITICAL — Phase 2 Strategy:**
```
1. Frida OkHttp URL Hook (T11) FIRST — 全量记录, 不过滤
   → 理由: mitmproxy 只能抓代理流量, WebSocket/JSBridge/非代理HTTP 全漏
   → WeFun 教训: mitmproxy 抓不到 recommend_app/app/v1/roomlist, OkHttp hook 5分钟就找到

2. 数据捕获升级链 (L1→L2→L3, 不准跳层):
   ```
   L1 — mitmproxy (HTTP/S 明文)  ← 默认, 覆盖90%
     失败条件: 证书固定 / 非代理HTTP / 响应加密
     ↓ 失败 → 记录原因 → 升级
   L2 — Frida OkHttp Hook (T11)  ← 全量URL, 覆盖99%
     失败条件: app检测Frida / 多进程 / crash
     ↓ 失败 → 记录原因 → 升级
   L3 — Frida Zygisk (系统级注入) ← 最后手段
     失败 → PAUSE → 用户决策
   
   禁止: 跳过 L1 直接用 L2 → 浪费 mitmproxy 简单方案
   禁止: skip L2 直接用 L3 → Frida Zygisk 需要 Magisk+重启
   ```

3. 端点枚举 Checklist (Frida hook 之后立即执行):
   a. 收集所有 [OKHTTP] URL → 去重 → 按路径分组
   b. 识别候选端点: path 含 room/list/home/rank/search/user/im
   c. curl + token 逐个测试 → 确认响应数据格式
   d. 区分"端点错误"(404/4xx) vs "权限不足"(200+空数据)
   → WeFun 教训: ranking 返回空是账号限制, 不是端点错误

3. mitmproxy 作为补充 — 捕获 headers/cookies/冷启动参数
   → 部分流量可能不走代理, 不要假设 mitmproxy 抓到全部

4. 双认证检测:
   - 检查请求参数中是否同时存在 sign 和 h_sn（或其他第二签名参数）
   - IF 存在两个签名参数 → 标记双认证体系 → Phase 3 分别处理
   - WeFun: Native API 用 sign(不校验), H5 API 用 h_sn(严格校验)
```

**Pre-flight Checks (execute BEFORE any capture):**

0a. **Verify proxy is functional:**
   - Start mitmproxy: `proxy_start(port=8080, output_dir=...)`
   - Set proxy on device: `adb_shell("settings put global http_proxy <host>:8080")`
   - Test with a known HTTP app: `adb_shell("am start -a android.intent.action.VIEW -d http://httpbin.org/get")`
   - Call `proxy_list_flows()` → at least 1 flow captured = proxy works
   - Remove test proxy: `adb_shell("settings put global http_proxy :0")`

0b. **Check SSL pinning status:**
   - IF Phase 0 `network_pinning == true` → skip system proxy chain, go directly to Frida SSL unpin
   - IF `network_pinning == false` → proceed with system proxy chain
   - Record decision in workflow.json: `ssl_strategy: "<strategy>"`

0c. **Verify Magisk DenyList (if applicable):**
   - IF packer in ["网易易盾", "360加固", "Tencent Legu", "梆梆加固", "爱加密"] OR libemulatordetector.so detected:
     - Call `adb_health_check(package=<package>, check_magisk=True)` 
     - Verify `checks.magisk_denylist == true`
     - IF `magisk_denylist == false`:
       - Run: `adb_shell("magisk --denylist add <package>")`
       - PAUSE — notify user: "Magisk DenyList 未添加目标应用，已自动添加，请重启应用后确认"
   - IF packer == "none" → skip DenyList check

0d. **Verify anti-debug surface:**
   - IF packer != "360":
     - Run `adb_shell("ps | grep -E 'frida|hluda'")` → confirm server running
     - IF no server → go back to Phase 0.5 and start frida/hluda server
   - IF packer == "360" → mark `anti_debug_skipped` (known incompatible)

0e. **Check CA certificate installation:**
   - Run `adb_shell("ls /system/etc/security/cacerts/ | head -5")`
   - IF cert not found → return to Phase 0.5 step 6 and reinstall

**After all pre-flight checks pass, begin capture:**

**Steps:**
1. IF packer == "360": skip ALL hook strategies (anti_patterns.md)
2. Call `proxy_start(port=8080, output_dir=...)` → start mitmproxy
3. Call `adb_shell("settings put global http_proxy ...")` → set system proxy

**2a. Cold Start Capture (NEW — critical for session-bound key apps):**
4. Clear app data to force cold start: `adb shell "su -c 'pm clear {package}'"`
5. Launch app fresh, wait 90s for full init (App/init → device registration → session establishment)
6. Call `proxy_list_flows()` → look for these CRITICAL endpoints:
   - `App/init` or `device/register` or `init` → device registration (captures devicetoken, clientsession)
   - First encrypted request → captures initial key exchange
   - Any endpoint returning `sessionId`, `token`, `deviceId` in response
7. IF no traffic during cold start → app may use non-proxy network (custom TCP, MQTT, or cert pinning)
   → Skip to SSL bypass strategies (step 8)

**2b. Warm / UI Traversal Capture:**

8. Launch app (if not already running), wait 60s, call `proxy_list_flows()` → check for background traffic

9. ### ⚠️ 交互检查点: UI 遍历 (Interactive Checkpoint)

   **Agent必须在此暂停。** 用户需要在模拟器上手动点击各个页面来触发API请求。

   **为什么必须手动操作:**
   - 自动化 UI 遍历 (monkey/ADB 注入) 可能触发反作弊检测
   - 动态加载内容 (直播间、排行榜、IM消息) 只有真实交互才能触发
   - Monkey 测试无法保证覆盖所有API端点

   **输出以下结构化清单给用户:**

   ```
   ┌─────────────────────────────────────────────────────┐
   │  ⚠️  请在模拟器上一项一项完成以下操作              │
   │  完成一项后在对话中输入 "done <编号>"               │
   │  全部完成后说 "all done" 继续分析                   │
   └─────────────────────────────────────────────────────┘

   必做 (Core Pages — 覆盖核心API):
   □ [1] 首页/推荐页 — 下拉刷新 3 次，等待加载完成
   □ [2] 房间/直播间列表 — 上下滑动至少 3 屏，点击进入任意房间
   □ [3] 房间内 — 停留 60 秒以上，切换公屏/私聊/礼物/榜单 tab
   □ [4] 排行榜/榜单页 — 切换日榜/周榜/总榜，至少 3 个 tab
   □ [5] 搜索页 — 搜索常见关键词 (如 "123", "test")
   □ [6] 用户个人页 — 点击任意用户头像进入，查看关注/粉丝列表
   □ [7] 设置/关于页 — 进入设置页面
   □ [8] 充值/钱包页 — 进入充值/钱包页面 (不实际支付)
   □ [9] 消息/私信页 — 进入消息列表，打开任意对话

   建议做 (Discovery Pages — 发现意外端点):
   □ [10] 注册/登录页 — 查看登录form字段
   □ [11] 任务/签到页 — 如果有
   □ [12] VIP/会员页 — 如果有
   □ [13] 活动/赛事页 — 如果有活动入口
   ```

   **输出 PAUSE 指令:**
   ```
   [PAUSE] 当前已捕获 {N} 个请求。请完成上面至少 [1]-[9]。
   完成后输入 "all done"。跳过某项输入 "skip <编号>"。
   ```

   - 用户说 "all done" → 继续步骤 10
   - 用户说 "skip all" → 记录 `ui_traversal: "skipped"` → 继续步骤 10

10. Call `proxy_list_flows()` → 统计新增流量

11. ### 📊 端点发现报告 (Endpoint Discovery Report)

    对比遍历前后捕获的端点，输出:

    ```
    ┌─────────────────────────────────────────────────────┐
    │  📊 端点发现报告                                     │
    ├─────────────────────────────────────────────────────┤
    │  遍历前: {N} flows, {M} unique paths               │
    │  遍历后: {N'} flows, {M'} unique paths             │
    │  新增端点: {新增数}                                  │
    ├─────────────────────────────────────────────────────┤
    │  ✅ 已发现 (核心端点):                              │
    │  □ 房间列表 → 端点路径                              │
    │  □ 房间详情 → 端点路径                              │
    │  □ 排行榜   → 端点路径                              │
    │  □ 用户信息 → 端点路径                              │
    │  □ 搜索     → 端点路径                              │
    ├─────────────────────────────────────────────────────┤
    │  ⚠️ 缺失 (常见但未发现):                           │
    │  □ 房间列表 (all_rooms)      → 继续遍历            │
    │  □ 排行榜 (ranking)          → 继续遍历            │
    │  □ 发送消息 (send_msg)       → 可能非HTTP协议      │
    ├─────────────────────────────────────────────────────┤
    │  🆕 意外发现 (不在标准模式中):                      │
    │  □ 活动/赛事 /UI/Activity/...                       │
    │  □ 公会/家族 /UI/Guild/...                          │
    │  □ 直播相关 /UI/Live/...                             │
    └─────────────────────────────────────────────────────┘
    ```

    **如何判断 "Expected" vs "Missing":**
    - 从 Phase 0 manifest 的 Activity 列表推断页面类型
    - 从字符串搜索的 URL 路径推断预期端点
    - 泛娱乐 app 核心端点: room_list, room_detail, ranking, user_profile, search, login, gift_list, wallet, follow_list, message_list

    **如果核心端点缺失 (room_list 或 ranking):**
    - 标记 `missing_core_endpoints: true`
    - PAUSE → 提示: "核心端点未发现。请确认是否已执行相关操作？是否 app 使用非HTTP协议？"
    - 等待用户: "retry traversal" / "continue with partial"

    **记录到 workflow.json:**
    ```json
    {
      "ui_traversal": {
        "completed_items": [],
        "skipped_items": [],
        "flows_before": N,
        "flows_after": N2,
        "endpoints_discovered": M2,
        "core_endpoints_found": [],
        "core_endpoints_missing": []
      }
    }
    ```

12. **Analyze cold start flows separately:** For flows from step 2a:
    - Extract `devicetoken` format (e.g. `v3:AAAAA...`) → note length, prefix, encoding
    - Extract `clientsession` → note format (UUID? hex? custom?)
    - Extract `smdeviceid` if present → third-party device fingerprint (数美/NetEngine)
    - Save all cold start headers to `project/{app}/cold_start_headers.json`
13. IF no traffic: follow `~/.claude/reverse-skills/kb/patterns/ssl_bypass_strategies.md` decision tree
14. Run hook track in parallel (if not skipped): hook_gen_frida → hook_run → collect keys
15. Call `proxy_stop()` → export .mitm file
16. Log all strategies attempted + results to strategy_stack
17. IF all strategies exhausted: L3 path abandonment → continue with H5-only analysis

18. **Fill server.default_headers from traffic:**
    From any successful request:
    - Extract headers: clienttype, channel, build, appversion
    - Extract devicetype: run adb_device_info → use "ro.product.brand ro.product.model" (e.g. "Samsung SM-S9280")
    - Merge into config_scratch.server.default_headers (Phase 2 values take priority over Phase 1)
    - Save config_scratch.

19. **Fill endpoints.all_rooms:**
    a. Identify room-list endpoint: scan all captured flows for responses that are JSON arrays where items contain ≥2 of {room_id, roomName, id, name}
    b. Prioritize candidates: path contains room/list/home > larger array response > has pagination params
    c. Determine single-step vs multi-step:
       - Body has fixed catId/id value not from another endpoint → single-step
       - Body has variable id value that comes from another endpoint's response → multi-step
    d. Single-step format:
       ```json
       {
         "path": "<extracted>", "method": "GET|POST",
         "body": {<from capture, pagination fields replaced: offset→{{offset}}, page→{{page}}>},
         "pagination": {"type": "offset_limit|page_number", "size": <observed size>, "stop_on": "empty_list"},
         "output_mapping": {<field matching result>}
       }
       ```
       pagination type: body has offset starting from 0 → "offset_limit"; body has page starting from 1 → "page_number"
    e. Multi-step format:
       ```json
       {
         "steps": [
           {"name": "categories", "path": "<category endpoint>", "method": "GET|POST", "body": {<from capture>}},
           {"name": "room_list", "path": "<room list endpoint>", "method": "GET|POST",
            "body": {<with {{_iter.field}} references>},
            "iter_source": "categories.<list_field_name>",
            "pagination": {<same as single-step>}}
         ],
         "output_mapping": {<including category: {{_iter.key}} or {{_iter.field}}>}
       }
       ```
       iter_source: trace room_list body variable → source endpoint → response list field name
    f. output_mapping field matching (first match wins, priority order):
       id → id, roomId, unRoomId, room_id, user_id
       name → name, roomName, room_name, title, nick
       type → type, room_type, roomType, category
       Required fields (id, name) unmatched → mark "FIXME"
       API has no corresponding type field → leave "" (no hardcoded "voice")
    g. Write to config_scratch.endpoints.all_rooms

20. **Fill endpoints.ranking:**
    a. Identify ranking endpoint: scan flows for JSON array responses where items contain ≥2 of {uid, userId, nick, nickname}
    b. Format:
       ```json
       {
         "path": "<extracted>", "method": "GET|POST",
         "body": {
           "room_id": "{{room.id}}",
           "mode": "{{data_source_key}}",
           "rank_type": "{{period_key}}",
           <other static fields from capture>
         },
         "pagination": {<same as all_rooms>},
         "output_mapping": {<field matching>}
       }
       ```
    c. room_id location: in body → {{room.id}} in body template; in URL path → record in _url_template note
    d. output_mapping field matching (first match wins, priority order):
       uid → uid, userId, user_id, id, memberId
       nick → nick, nickname, nick_name, name, userName
       amount → amount, total, score, gold, coin, contribution, charm
       gender → gender, sex, user_gender
       Required (uid, nick) unmatched → "FIXME"
    e. Extract runtime_config_hints:
       - data_source_values: all observed "mode" values from ranking requests
       - period_values: all observed "rank_type" values from ranking requests
       - gender_values: all observed gender field values from ranking responses
    f. Write to config_scratch.endpoints.ranking + config_scratch.runtime_config_hints

21. **Fill messaging params:**
    IF pipeline.messaging == "rest-json":
      - Search captured flows for im/msg/send → set send_path
      - Search captured flows for im/msg/preCheck → set precheck_path
      - Neither found → both null
    Update config_scratch.pipeline.messaging with:
      {"plugin":"rest-json","params":{"precheck_path":null|"<path>","send_path":null|"<path>"}}
    IF pipeline.messaging == "rongcloud-tcp":
      - Leave app_key as null (Phase 0 may have found it, Phase 4 will confirm)
      - Update to: {"plugin":"rongcloud-tcp","params":{"app_key":null|"<extracted>"}}

    IF zero traffic captured:
      - endpoints: fill FIXME placeholders (path="FIXME", method="POST", body={}, pagination defaults with size=20, output_mapping with FIXME values)
      - runtime_config_hints: empty arrays
      - messaging params: null paths
      - Mark workflow.json: "traffic_empty": true
      - Continue to Phase 3 (do NOT abort)
    
    Save config_scratch.

22. **Append to workflow-report.md:** 捕获流量数, 端点清单(数量+核心端点覆盖), 签名参数格式(字段+长度), 冷启动header(如有)
23. Save state

### Phase 2 Exit Criteria

**必须满足 (MUST):**
- [ ] 至少 1 条到目标域名的 HTTPS 请求被捕获
- [ ] 签名参数格式已确认 (nonce/timestamp/sign 等字段名和长度)
- [ ] 至少 3 个不同的 API 端点路径已识别
- [ ] SSL pinning 状态已确认 (有/无)

**加分项 (NICE_TO_HAVE):**
- [ ] UI 遍历清单 [1]-[9] 全部完成，端点发现报告已输出
- [ ] 房间列表 (all_rooms) 端点已识别
- [ ] 排行榜 (ranking) 端点已识别
- [ ] 冷启动流量已捕获 (如 session_bound_key_likely=true)

**不满足 MUST → 标记 PHASE_2=PARTIAL → 继续 Phase 3，但端点发现报告缺失项需在 Phase 4 补上**

### Phase 3: Algorithm Reverse Engineering

**Goal:** Extract signature algorithm and encryption scheme. For packed apps: dynamic hook first, then static analysis.

**Step 0a — 参数三态对照实验 (MUST DO FIRST):**
```
发现 sign/token/h_ts/x-sign 等疑似签名/认证参数时,
必须先跑三态对照实验, 不能直接开始逆向:

实验 1: OMIT — 请求中不带该参数
  → ret=1 (正常返回) → 参数可省略 → 标记 _required=false → 跳过逆向!
实验 2: GARBAGE — 填随机值 (如 sign="test123")
  → ret=1 → 服务端不验证 → 标记 _validated=false → 跳过逆向!
  → ret=4004/签名错误 → 参数被服务端验证 → 继续实验 3
实验 3: VALID — 用 App 生成的合法值
  → ret=1 → 确认参数格式 → 需要破解生成算法

实验结果写入 workflow.json:
{
  "sign": {
    "_required": false,
    "_validated": false,
    "_note": "omit=ret1, garbage=ret1 — 服务端不验证, 可跳过"
  }
}

WeFun 教训: sign 参数服务端不验证, 花 85min 猜公式完全浪费。
```

**Step 0b — 错误诊断优先级:**
```
收到 ret!=1 时, 按此顺序排查, 不能直接跳到 sign/auth:

1. msg 字面意思?
   "发送失败"/"用户不存在"/"房间已关闭" → 业务错误 → 非技术问题
   重试: 换有效参数 (真实用户ID/真实房间ID)

2. 缺必填字段?
   对照已验证的 endpoint schema → 补全 body/query 字段

3. 参数值不当?
   user_id=999999(无效) → 换从 room_users 取的真实值

4. 才考虑: auth token 过期 / sign 错误 / header 缺失
   (前面 3 步都排除了才到这一步)

WeFun 教训: ret=-2002 "发送失败" → 实际是 user_id 无效, 不是 sign 错误。
```

**CRITICAL — Phase 3 Strategy (Verify-first, not Reverse-first):**
```
1. 先验证端点再逆向算法:
   - Phase 2 发现的端点 → curl + token 直接测试
   - 能通(200+数据) → 此端点不需要逆向 → 跳过
   - 通不了(签名错误/加密) → 才是 Phase 3 目标
   → WeFun 教训: Native API 不需要 sign, 花 1.5h 逆向 h_sn 完全浪费

2. 分级 Hook 策略 (从安全到危险):
   L1 — OkHttp URL (T11): 100%安全, 先验证端点可达性
   L2 — 请求/响应体 (T1+T2): 安全, 捕获数据格式
   L3 — 加密库 (T4+T5): 危险, crash 风险高, 最后手段
   → 禁止从 L3 开始! 禁止 hook HashMap/StringBuilder/MessageDigest 作为第一步!

3. 双认证体系处理:
   - IF Phase 2 检测到双认证 (sign + h_sn):
     a. 先破解不需要的一个 (通常是 Native sign, 不严格校验)
     b. 验证核心端点 (房间列表/IM) 可访问
     c. 再决定是否需要破解第二个 (H5 h_sn)
   - 如果 sign 不校验 → 直接跳过, 不要浪费时间去破解

4. 账号限制 vs 端点错误区分:
   - curl 返回 200 + 空数据 → 可能是账号限制(非技术问题) → 不要继续逆向
   - curl 返回 4xx/签名错误 → 需要逆向
```

**Injection Strategy (if dynamic hook is needed):**
- Read `kb/injection_strategies.json` for the ordered list of injection methods
- Check `kb/compatibility.json` for device-specific known issues
- Try strategies in waterfall order (frida-server → hluda → gadget → LSPosed → abort)
- Each strategy failure → log reason → automatically advance to next
- ALL strategies exhausted → PAUSE and present options
- NEVER retry the same strategy without changing at least one variable

**CRITICAL — Phase 3 execution order depends on packer:**

```
IF packer == "网易易盾" (NIS):
  3a: Dynamic Hook FIRST (app-layer → crypto-layer)
  3b: Static JS Analysis (if H5/WebView assets exist)
  3c: Cross-validate hook + JS findings

IF packer == "360加固" OR hooks_disabled:
  3a: Dynamic Hook FIRST (frida 16.x — NOT 17.x):
      - 360加固可被 frida 16.5.9 绕过 (x86_64 Android 12 已验证)
      - 关键: 360在运行时解密真实 dex，类加载有延迟 → 必须用 setInterval 轮询等待
      - 模板: T10 (360 Class Loading Poll) — setInterval 500ms 轮询 Class.forName/Java.use
      - Hook 目标: OkHttp Interceptor 实现类 (HiFunHttpHelper$HeaderInterceptor 等)
      - IF frida 16.x 也失败 → 回退到 3b 静态路径
  3b: Static JS Analysis (from Phase 0 assets, if H5/WebView found)
  3c: Traffic Differential Analysis — use captured requests to reverse sign algorithm
      (given nonce/timestamp/sign from Phase 2, test patterns from sign_patterns.md)
  3d: IF all paths fail:
      → PAUSE: "360加固 + 签名破解失败"
      → 展示 4 个选项给用户:
        1. 换 ARM 设备 + frida 16.x 重试动态 hook
        2. APK 重打包 (frida-gadget 注入) 重试
        3. 接受不完整配置 (手动 token 方式，输出路径 C)
        4. 放弃并归档案例 → 自动写入 case_library

IF packer == "none" OR packer in ["爱加密", "Tencent Legu"]:
  3a: Static JS Analysis (primary)
  3b: Dynamic Hook (supplementary)
  3c: Cross-validate
```

**Steps — Dynamic Hook Path (3a, for NIS/non-360 packed apps):**

1. Read `kb/patterns/anti_patterns.md` Frida safety rules BEFORE any hook
2. Read `.claude/rules/anti-reverse-rules.md` Frida Safety Guide → mark DANGEROUS ops to avoid
3. NIS apps: DO NOT enumerate classes, reflect, Java.cast, or hook okio/BufferedSink
4. Hook from app-layer DOWN (not bottom-up):
   ```
   Step 1: RequestBuilder.header() → capture request headers ✅
   Step 2: OkHttpClient.newCall() → traffic indicator ✅
   Step 3: HttpClientImp.createCall(req) → capture request params, call req.getPath() inside hook
   Step 4: Body.getData() → response decryption ✅
   Step 5: Cipher.doFinal() + Cipher.init() → algorithm + key ✅
   Step 6: Gson.toJson() → serialization format ✅
   ```
5. Minimize hook scripts: single hook per version, no reflection, no enumeration
6. For each successful hook: run `hook_gen_frida(script, target)` → `hook_run(script_id)` → collect output
7. Compare hook output against mitmproxy captured traffic (cross-validate)

**Steps — Static JS Analysis Path (3b):**

1. For each JS file: call `pipeline_analyze_js(js_file)` → automated scan for sign/crypto/key/endpoint patterns
   (replaces manual /reverse-js-analyzer steps 1-4; parallel agents if JS > 3 AND > 200KB)
2. Call `pipeline_detect_crypto(flow_dump_file)` → automated encryption signal scan on captured flows
   (replaces manual /reverse-crypto-detector steps 1-2)
3. Run `toolkit_analyze(mitm_file, app_name)` → get endpoint list (parallel with JS analysis)

**Steps — Common (3c):**

4. **Check for key derivation (NEW):** IF key found via Cipher.init hook but key NOT found in MMKV/SP/DB/JS:
   - Key is likely DERIVED per-session, not static
   - Read `kb/patterns/crypto_patterns.md` Pattern 7 (Key Derivation)
   - Analyze cold start headers (`cold_start_headers.json`) for derivation inputs:
     - `devicetoken` → likely input to key derivation
     - `clientsession` → may be the key itself or derivation input
     - `smdeviceid` → third-party fingerprint, may participate in derivation
   - Hook the derivation function: target `SecretKeySpec.<init>()` + stack trace to find caller
   - IF derivation is native (.so) → mark native_key_derivation=true → try to reverse or use captured session key
5. **Check for post-login parameter state changes (NEW):** IF app has XOR pair (p1/p2/p3):
   - Compare pre-login vs post-login p1/p2/p3 values from captured flows
   - p1 may transition from random → fixed (token-derived)
   - p2 may transition from XOR nonce → request signature
   - Hook post-login request to capture new p1/p2 generation logic
6. For each sign candidate with confidence ≥ threshold: generate sign.py → `crypto_sign_verify()`
7. For each crypto candidate: `crypto_aes/crypto_rc4/crypto_rsa()` → verify decryption
8. IF sign_verify fails: loop back, search for more evidence (from other path)
9. IF key source unknown: check cold_start_headers → check SecretKeySpec stack trace → check native .so exports → ask user

**NIS Hook Iteration Safety Protocol:**
- Each hook version: ONE change at a time
- Test immediately after each change
- IF crash: revert to last working version, analyze crash cause, try different approach
- IF 3 consecutive crashes: pause, review anti_patterns.md, reconsider strategy
- Track hook versions: name scripts v1, v2, v3... with documented changes

11. **Write pipeline.encryption + pipeline.signing to config_scratch (NEW):**
    a. encryption:
       - No encryption detected → `"plaintext"`
       - AES-CBC detected:
         IF key found in static storage (MMKV/SP/JS):
           → `{"plugin":"aes-cbc","params":{"key":"<hex>","iv":"<hex>","key_derivation":null}}`
         ELIF key captured via Cipher.init hook only:
           → `{"plugin":"aes-cbc","params":{"key":null,"iv":null,"key_derivation":"<device_token|session_key|native>"}}`
           key_derivation value:
           - devicetoken present in cold start headers → "device_token"
           - clientsession contains key material → "session_key"
           - derivation in native .so → "native"
         ELSE key not found:
           → `"plaintext"` + add to _unsupported: `{"encryption":{"detected":"<algorithm>","reason":"key not found","requires_plugin_py":true}}`
       - Other algorithm (ECB/GCM/RC4/RSA):
         → `"plaintext"` + add to _unsupported: `{"encryption":{"detected":"<algorithm>","reason":"config schema 2.0 仅支持 aes-cbc","requires_plugin_py":true}}`

    b. signing:
       - No signing → `"plaintext"`
       - XOR triple sign detected:
         → `{"plugin":"xor-triple-sign","params":{"read_key":"<hex|FIXME>","write_key":"<hex|FIXME>","p3_key":"<hex|FIXME>"}}`
       - Other algorithm:
         → `"plaintext"` + add to _unsupported: `{"signing":{"detected":"<algorithm>","reason":"config schema 2.0 仅支持 xor-triple-sign","requires_plugin_py":true}}`

    c. After writing, update _path if needed:
       - _path == "B_or_C" AND encryption key found in static storage AND signing keys complete → _path = "B" (Auth-only RPC)
       - _path == "B_or_C" AND (encryption key NOT found OR signing keys NOT found) → _path = "C" (Full RPC)
       - _path == "A" → keep as "A" (全协议)

    Save config_scratch.

N-1. **Append to workflow-report.md:** 签名算法+验证结果, 加密算法+密钥来源, 注入失败记录(每次失败:方式/原因/耗时)
N. Save state

### Phase 3 Exit Criteria

**必须满足 (MUST):**
- [ ] 签名算法已验证 (crypto_sign_verify 返回 match) **OR** 注入全失败已归档为静态分析路径
- [ ] 签名代码已生成 (sign.py 或 frida_script.js)
- [ ] 加密算法已识别 **OR** plaintext 已确认

**加分项 (NICE_TO_HAVE):**
- [ ] 签名算法完全逆向 (无需 Frida)
- [ ] 加密密钥已提取 (Cipher.init hook 成功)
- [ ] 密钥派生链已追踪 (session-bound key 场景)

**不满足 MUST → 标记 PHASE_3=BLOCKED → PAUSE → 给出 4 个选项:**
1. 换 ARM 设备重试动态 hook
2. APK 重打包 (frida-gadget) 重试
3. 接受不完整配置 (手动 token，路径 C)
4. 放弃并归档案例

### Phase 4: Auth Chain + Verification

**Goal:** Orchestrate authentication flow and verify everything works. For session-bound apps, first establish device session (App/init), then authenticate.

**Steps:**
1. Invoke `/reverse-auth-flow-composer` skill
2. Match auth flow pattern from `~/.claude/reverse-skills/kb/patterns/auth_flow_patterns.md`
3. **IF device-bound session detected (NEW):** App uses session-bound keys (devicetoken → key derivation)
   a. First establish device session: replay `App/init` with generated/borrowed devicetoken
   b. IF App/init returns sessionId/token → store as clientsession
   c. THEN execute normal auth chain (login → get token)
   d. IF App/init fails with 120001 → devicetoken rejected → need to reverse devicetoken generation
      → Pause L4: "devicetoken generation unknown, need to re-run app with Frida hook on device ID generation"
4. Execute auth chain step by step
5. Verify final authenticated request returns real data
6. IF 403 → loop back to Phase 3 (sign error)
7. IF 401 → loop back to Phase 1 (re-extract credentials)
8. IF 400 → compare with captured requests, fix params
9. IF 120001 → session key mismatch → re-derive key or re-extract from new session
10. Log auth result

11. **Write pipeline.auth to config_scratch (NEW):**
    a. Select auth plugin:
       - Login requires SMS code → sms-login
       - Login requires password + token long-lived (>24h) → manual-token
       - Login requires password + token short-lived → password-login
       - output_path is "B" or "C" → frida-rpc

    b. Fill params:
       manual-token:
         ```json
         {"plugin":"manual-token","params":{"token_field":"<from login response>","uid_field":"<from login response>"}}
         ```
       password-login:
         ```json
         {"plugin":"password-login","params":{"endpoint":"<login endpoint>","fields":{"phone":"<actual key>","password":"<actual key>","code":"<actual key if present>","mobile_token":"<actual key if present>"},"response_mapping":{"token":"<actual key>","uid":"<actual key>"}}}
         ```
       sms-login:
         ```json
         {"plugin":"sms-login","params":{"endpoint":"<sms endpoint>","fields":{"phone":"<actual key>","sms_code":"<actual key>"},"response_mapping":{"token":"<actual key>","uid":"<actual key>"}}}
         ```
       frida-rpc:
         ```json
         {"plugin":"frida-rpc","params":{"rpc_method":"login"}}
         ```

    c. ALL field name values in "fields" and "response_mapping" MUST be extracted from actual captured request/response bodies.
       DO NOT hardcode assumptions like phone→"phone", password→"password".

    d. For RPC paths (B/C), additionally record rpc_targets in config_scratch:
       ```json
       "_rpc_targets": {
         "login_activity": "<confirmed LoginActivity class>" | null,
         "login_viewmodel": "<LoginViewModel/LoginPresenter class>" | null,
         "okhttp_intercept_class": "<OkHttp Interceptor impl class>" | null,
         "sp_path": "<SharedPreferences file relative path>" | null,
         "sp_token_key": "<token key name in SP>" | null
       }
       ```

    e. Update messaging app_key:
       IF pipeline.messaging == "rongcloud-tcp" AND app_key == null:
         → Extract from login response (rongCloudToken source, appKey field)
       → Update config_scratch.pipeline.messaging.params.app_key

    f. Final path confirmation:
       - _path == "A" → confirmed Path A (全协议)
       - _path == "B" → confirmed Path B (Auth-only RPC)
       - _path == "C" → confirmed Path C (Full RPC)
       - 360加固 AND hooks_disabled AND H5 fallback failed → ABORT (Impossible)

    Save config_scratch.

N-1. **Append to workflow-report.md:** 认证链步骤+验证状态, 路径确认(A/B/C), 非HTTP协议标记(如有)
N. Save state

### Phase 4 Exit Criteria

**必须满足 (MUST):**
- [ ] 认证链至少 1 步已验证通过 (返回 200 + 有效数据)
- [ ] token/uid 提取成功
- [ ] _path 已最终确认 (A/B/C)
- [ ] 360加固 + hooks_disabled + H5失败 → 已 ABORT (不可能完成)

**加分项 (NICE_TO_HAVE):**
- [ ] 全认证链串联通过 (token refresh, device register, login)
- [ ] 所有 endpoint 已验证可访问
- [ ] 非 HTTP 协议已标记 (RongCloud/TencentIM)

**不满足 MUST → 标记 PHASE_4=PARTIAL → 进入 Phase 5 生成不完整配置**

### 阶段门禁 (Stage Gate)

**进入 Phase 5 (闭环) 前必须满足:**
- [ ] 所有核心端点 (all_rooms / ranking / login) `_verified=true`
- [ ] 配置中不存在 `_verified=false` 的端点
- [ ] 缺端点 → 拒绝进闭环 → 退回对应 Phase 补完
- [ ] 所有参数完成三态实验 (`_required` + `_validated` 字段已填写)
- [ ] Script 从 config 读参数, 不硬编码 → 零外部依赖

### Phase 5: Generate Config Output

Execution depends on `config_scratch._path` confirmed in Phase 4.

#### Phase 5A: 全协议路径 (Path A)

**Goal:** Assemble config.json from config_scratch, validate, output.

**Steps:**
1. Load config_scratch.json from `projects/{app_name}/config_scratch.json`
2. Check required fields:
   - meta: all 4 fields non-empty
   - server.base_url: non-empty, starts with "https://"
   - server.default_headers: >=2 fields, includes clienttype + appversion
   - pipeline: all 4 processors non-null
   - endpoints.all_rooms: non-null (if FIXME -> warning, continue)
   - endpoints.ranking: non-null (if FIXME -> warning, continue)
   Missing required fields -> backfill from source Phase or use placeholders:
     - meta fields -> "unknown"
     - server.base_url -> "https://api.example.com" + FIXME warning
     - endpoints -> FIXME placeholder (path="FIXME", method="POST", body={}, pagination defaults, output_mapping with FIXME)

3. Generate runtime_config (inside config.json):
   ```json
   {
     "data_sources": {<observed values as both key and value>},
     "periods": {<observed values as both key and value>},
     "genders": {"全部": null, <observed values: inferred label>}
   }
   ```

3b. Generate runtime.json (separate file):
   ```json
   {
     "credentials": {"token": "<extracted or empty>", "uid": "<extracted or 0>"},
     "settings": {"send_interval": 3},
     "data_sources": {<same as config.json runtime_config>},
     "periods": {<same as config.json runtime_config>},
     "genders": {<same as config.json runtime_config>},
     "templates": ["{nick} 你好~"],
     "device": {"serial": "", "app_package": "<manifest.package>", "script_name": "hook_send_msg.js"}
   }
   ```
   Write to `projects/{app}/runtime.json`.

4. Assemble final config.json:
   ```json
   {
     "meta": "<scratch.meta>",
     "server": "<scratch.server>",
     "pipeline": "<scratch.pipeline>",
     "endpoints": "<scratch.endpoints>",
     "runtime_config": "<generated above>"
   }
   ```
   Do NOT include _unsupported, _path, _rpc_targets, runtime_config_hints in output.

5. Validate (L1 offline):
   a. JSON parseable
   b. 5 top-level fields present
   c. meta.config_schema == "2.0", meta.package non-empty
   d. server.base_url starts with "https://"
   e. pipeline 4 processors all non-null
   f. endpoints 2 entries non-null
   g. all_rooms output_mapping covers id + name
   h. ranking output_mapping covers uid + nick
   i. Template variable closure: scan all body {{...}} refs -> verify definitions exist in:
      - output_mapping fields (room.id, room.name)
      - runtime_config keys (data_source_key, period_key)
      - pagination built-ins (offset, page, _iter.field, _iter.key)
      - Undefined ref -> WARNING, do not block output

6. Write `projects/{app_slug}/{app_slug}-config.json`

7. Run smoke test (L1 offline):
   - Structure valid per quality-rules.md 全协议 rules
   - Template vars closed
   - output_mapping field coverage

8. Output summary:
   - config.json path
   - Pipeline: encryption=<type>, signing=<type>, auth=<type>, messaging=<type>
   - Endpoints: all_rooms=<single/multi-step>, ranking=<path>
   - _unsupported warnings (if any):
     "⚠️  {processor} 算法 {detected} 不被 config schema 2.0 支持，需手动 plugin.py"
   - "📋 上传 config.json 到 Dashboard 即可使用"

#### Phase 5B: RPC 路径 (Path B: Auth-only / Path C: Full RPC)

**Goal:** Assemble config.json with frida section + generate hook_send_msg.js (messaging=frida-rpc) or frida_auth.js (auth=frida-rpc)

**Steps:**
1. Load config_scratch.json
2. Determine RPC sub-mode:
   - _path == "B" -> Auth-only: encryption/signing = native processors (from Phase 3)
   - _path == "C" -> Full RPC: encryption/signing = "plaintext"

3. Assemble config.json:

   Path B (Auth-only):
   ```json
   {
     "meta": "<scratch.meta>",
     "frida": {"enabled": true, "device": "usb", "package": "<manifest.package>", "script": "hook_send_msg.js"},
     "server": "<scratch.server>",
     "pipeline": {
       "encryption": "<scratch.pipeline.encryption>",
       "signing": "<scratch.pipeline.signing>",
       "auth": {"plugin": "frida-rpc", "params": {"rpc_method": "login"}},
       "messaging": "<scratch.pipeline.messaging>"
     },
     "endpoints": "<scratch.endpoints>",
     "runtime_config": "<generated from hints, same as 5A>"
   }
   ```

   Path C (Full RPC):
   ```json
   {
     "pipeline": {
       "encryption": "plaintext",
       "signing": "plaintext",
       "auth": {"plugin": "frida-rpc", "params": {"rpc_method": "login"}},
       "messaging": {"plugin": "frida-rpc", "params": {"rpc_method": "sendMessage"}}
     }
   }
   ```

4. Fill frida section:
   - package: from manifest (apk_extract_manifest in Phase 0)
   - device: "usb" (default) or "local" (if emulator)
   - script: "frida_script.js"

5. Generate hook_send_msg.js (Path C — messaging=frida-rpc):
   From `kb/patterns/frida_hook_templates.md` templates:
   - Select template versions verified successful in Phase 3
   - Use T10 360 Class Poll if packer==360加固
   - NIS apps: use hluda-safe patterns only

   ```javascript
   // hook_send_msg.js — {app_name} Messaging RPC
   // Generated by reverse-orchestrator Phase 5B
   // App: {app_name}, Package: {package}
   // Target: {TencentIM SDK | RongCloud SDK | OkHttp intercept}

   var installed = false;

   function doInstall() {
     if (installed) return;
     // [INJECT: Phase 3 verified SDK hook logic]
     // SDK: {SDK name}, Class: {target class}, Method: {target method}
     // Source: T{template} v{version}

     rpc.exports = {
       sendText: function(uid, text) {
         var result = {};
         Java.perform(function() {
           try {
             // [INJECT: actual send logic from Phase 3 findings]
             // Construct message, call SDK send method
             result = {success: true};
           } catch(e) {
             result = {success: false, error: e.toString()};
           }
         });
         return JSON.stringify(result);
       },

       pollResult: function(key) {
         // [optional] Query async send result
         return JSON.stringify({status: "pending"});
       }
     };
     installed = true;
   }

   setInterval(function() {
     try { doInstall(); } catch(e) {}
   }, 200);
   ```

6a. Generate frida_auth.js (Path B only — auth=frida-rpc):
   ```javascript
   // frida_auth.js — {app_name} Auth RPC
   rpc.exports = {
     login: function(credentials) {
       var result = {};
       Java.perform(function() {
         // [INJECT: Phase 4 confirmed login logic]
         result = {token: "...", uid: "..."};
         // Auth-only: include encryption_key/iv from Phase 3 Cipher.init hook
       });
       return result;
     }
   };
   ```

6. Script injection rules:
   - sendText(): inject actual Phase 3 verified SDK send method
   - pollResult(): inject only if SDK supports async callback
   - frida_auth.js login(): inject Phase 4 confirmed login endpoint
   - NIS apps: NO reflection/Java.cast/Object.keys/enumeration
   - Each Java.perform block: wrap in try-catch
   - Comment injection points with template source

7. Write output:
   - `projects/{app_slug}/{app_slug}-config.json`
   - Path C: `projects/{app_slug}/hook_send_msg.js`
   - Path B: `projects/{app_slug}/frida_auth.js`
   - All paths: `projects/{app_slug}/runtime.json`

8. Validate (L1 offline):
   - config.json: all quality-rules.md rules pass
   - hook_send_msg.js: contains `rpc.exports` block with `sendText` function
   - hook_send_msg.js: `sendText(uid, text)` returns JSON string (JSON.stringify)
   - frida_auth.js (Path B): `login()` exists with `Java.perform` block
   - runtime.json: 6 top-level fields present
   - Method closure: pipeline frida-rpc plugin's rpc_method exists in script rpc.exports

9. Output summary:
   - config.json path + hook_send_msg.js path + runtime.json path
   - RPC mode: Auth-only | Full RPC
   - Deployment instructions:
     ```
     📋 部署步骤:
       1. 将 config.json + hook_send_msg.js + runtime.json 上传到 Dashboard
       2. 确保设备已连接 + {hluda-server|frida-server} 运行中
       3. runtime.json 中填入 credentials(uid/token) 和设备 serial
       4. 框架自动加载 hook_send_msg.js 注入目标 App
   - _unsupported warnings (if any)

10. **Append to workflow-report.md:** 输出文件清单, 最终 Phase 状态表 (0~5 各Phase完成状态)

11. **完善报告:** 补充「遇到的问题与解决方案」+「最终状态总结」章节

12. **报告完成提示:**
    ```
    📋 完整报告: projects/{app}/workflow-report.md
    📝 如有值得复用的案例，输入 "save case" 写入案例库
    🐛 如 Skill 本身有问题或改进点，请记录到项目根目录 ISSUES.md
    ```

13. **IF 用户输入 "save case":**
    - 从 workflow-report.md 结构化提取字段
    - 写入 `~/.claude/reverse-skills/kb/case_library/{app}_{date}.yaml`
    - 更新 `kb/case_library/index.json`
    - 输出: "✅ 案例已入库，下次同类 App 自动匹配"

## Progress Reporting

- Each phase complete: one-line summary
- Strategy degradation: one-line notification
- Key discovery: one-line notification with confidence
- Pause (L4): structured pause report
- Complete: full summary with config.json path (+ frida_script.js path for RPC)

## Audit Logging

Write to `~/.claude/reverse-skills/projects/{app}/audit.jsonl` using these event types:
- `PHASE_START` / `PHASE_COMPLETE`: phase boundaries with timestamps
- `TOOL_CALL`: tool name, params (sanitized), result, duration_ms
- `DECISION`: decision, reason, source (which KB file)
- `ATTEMPT` / `ATTEMPT_RESULT`: strategy name, attempt number, result, reason
- `AGENT_DISPATCH` / `AGENT_RESULT`: sub-agent dispatch and findings
- `SIGN_VERIFY`: candidate, expected, actual, match result
- `SMOKE_TEST`: test name, result, duration_ms
