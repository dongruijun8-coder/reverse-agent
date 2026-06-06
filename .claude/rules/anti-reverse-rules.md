# Anti-Reverse Strategy Rules

## Packer Detection → Hook Strategy

- IF libnesec.so EXISTS → skip_all_hooks=false; use hluda-server only (NOT frida-server); Magisk DenyList required; NO class enumeration/reflection/Object.keys/Java.cast; hook from app-layer down (Body.getData → Cipher.doFinal → Cipher.init)
- IF libjiagu.so OR libjiagu_x86.so EXISTS → try frida 16.x first (NOT 17.x); use setInterval polling (500ms) to wait for class loading (360 decrypts real dex at runtime); IF frida 16.x fails → fallback H5 static analysis
- IF libshella-*.so OR libtup.so EXISTS → try frida_gadget first → fallback H5
- IF libexec.so OR libexecmain.so EXISTS → try lsposed first (weak anti-xposed) → fallback frida
- IF libDexHelper.so EXISTS → try frida_gadget → fallback H5
- IF libijmdata.so EXISTS → same as libexec.so (爱加密 legacy) → lsposed first
- IF no packer .so → run full hook suite (frida + lsposed both ok)

## Emulator Detection → Bypass Priority

- IF libemulatordetector.so EXISTS → configure Magisk Hide + MagiskHide Props Config BEFORE Phase 1
- IF app crashes on launch (no packer) → suspect emulator detection → check ro.build.type, ro.build.tags, sensors
- Priority: Magisk DenyList → Hide Props Config → device fingerprint spoof → real device fallback

## Frida Injection Failure → Fallback Strategy

### Generic Fallback Chain

Triggers when frida-server spawn/attach fails for reasons OTHER than packer anti-frida (e.g. platform incompatibility, linker errors, SELinux):

```
frida-server spawn/attach FAILS ("Java is not defined", linker error)
│
├─ 1. DIAGNOSE: Platform incompatibility?
│   ├─ Android 12+ x86_64 emulator (MuMu, LDPlayer) + frida 17.x?
│   │   → Known incompatibility (APEX linker path on x86_64). Log reason.
│   │   → Do NOT retry frida-server. Go to step 2.
│   ├─ Android < 12 OR ARM64 device?
│   │   → Try alternative frida version (frida 16.x)
│   │   → IF still fails → Go to step 2.
│   └─ Unknown cause?
│       → Log full error to workflow.json
│       → Restart frida-server: adb kill-server && adb root && restart
│       → IF still fails → Go to step 2.
│
├─ 2. TRY: hluda-server (魔改 frida, x86_64 compatible + anti-detection)
│   Method: Push hluda-server to /data/local/tmp/hluda-server, chmod 755, run as root
│   Key advantage: handles APEX linker path on x86_64 (verified working on MuMu Android 12)
│   IF hluda works → continue Phase 3 with hluda-based hooks
│   IF hluda fails → Go to step 3.
│
├─ 3. TRY: frida-gadget injection (no frida-server needed on device)
│   Method: Inject libfrida-gadget.so into APK
│     a. Download gadget matching device arch: frida-gadget-<version>-android-<arch>.so.xz
│     b. Decompress → rename to libfrida-gadget.so
│     c. Patch APK: apk_unpack → add lib/<arch>/libfrida-gadget.so → re-sign → install
│        OR use Objection: objection patchapk -s <apk_path>
│     d. Install patched APK → launch → connect: frida -H 127.0.0.1:27042 -n <app>
│   IF gadget works → continue Phase 3 with gadget-based hooks
│   IF gadget fails (app crashes, port blocked) → Go to step 4.
│
├─ 4. TRY: LSPosed module (Xposed-based hook framework)
│   Prerequisites: Magisk + LSPosed-Zygisk installed
│     a. Generate LSPosed module: hook_gen_lsposed(hook_targets=<targets>, output_dir=...)
│     b. Install module APK → enable in LSPosed Manager for target package
│     c. Reboot device → launch app → check LSPosed logs
│   IF LSPosed works → continue Phase 3 with LSPosed-based hooks
│   IF LSPosed fails (module not loaded, app detects Xposed) → Go to step 5.
│
├─ 5. FINAL FALLBACK: H5 Static Analysis Only
│   Action:
│     a. Mark hooks_disabled: true in workflow.json
│     b. Set hook_failure_reason: "<accumulated failure chain>"
│     c. Set analysis_mode: "static_only" — skip all dynamic hook attempts
│     d. Continue with H5/WebView JS static analysis from Phase 0 assets
│     e. Phase 3: use Static JS Analysis Path ONLY
│     f. Phase 4: auth strategy defaults to "manual-token" (user provides token)
│   NOTIFY user:
│     "所有动态 Hook 方案均失败。已自动回退到 H5 静态分析路径。
│      建议: 在 ARM64 真机或 Android 11 以下模拟器上重试以完成动态分析。"
│     PAUSE for user acknowledgment.
```

### Platform Compatibility Matrix

| Device Type | Android | Arch | Frida 16.x | Frida 17.x | Recommendation |
|-------------|---------|------|-----------|-----------|----------------|
| Real device | Any | ARM64 | ✅ | ✅ | Frida 17.x |
| MuMu 6/12 | 12 | x86_64 | ⚠️ partial | ❌ Java bridge broken | hluda-server 或 frida-gadget |
| LDPlayer 9 | 9 | x86_64 | ✅ | ⚠️ | Frida 16.x 或 hluda |
| AVD (Android Studio) | Any | x86_64 | ✅ | ✅ | Frida 17.x (Google images OK) |
| Waydroid | 11 | x86_64 | ✅ | ⚠️ | Frida 16.x 或 hluda |

### Recovery Path for Static-Only Projects

When `hooks_disabled: true` and `analysis_mode: "static_only"`, the project can be later upgraded:
1. User gets a compatible device (ARM64 phone / AVD) or sets up hluda-server
2. Re-run with `--mode=update`
3. Agent detects `hooks_disabled: true` → offers to re-run Phase 3 with dynamic hooks
4. Dynamic findings replace or supplement static analysis
5. Output path re-evaluated (may change from C to B)

## Frida Safety Guide (NIS / 加固 app 通用)

```
SAFE (always try first):
  - Hook 简单 getter/setter methods
  - Hook Cipher.doFinal() / Cipher.init()
  - Hook Gson.toJson() (selective, watch call frequency)
  - Hook MessageDigest.digest()
  - Hook SecretKeySpec.<init>()
  - Hook system classes (javax.crypto.*, java.security.*)

DANGEROUS (will crash NIS / 360):
  - Java.enumerateLoadedClasses() / Java.enumerateLoadedClassesSync()
  - getDeclaredFields() / setAccessible(true)
  - Java.cast(obj, SomeClass)
  - Object.keys() on Java objects
  - Java.scheduleOnMainThread() with complex closures

UNSTABLE (use with caution, depends on call frequency):
  - Hook 底层 okio/BufferedSink
  - Hook at BufferedSource level
  - Gson.toJson() on high-frequency endpoints
  - Hook UI thread methods (post, invalidate)

Hook strategy order:
  1. Enumerate method signatures first (Object.getMethods()) — SAFE if targeted
  2. Hook at app layer (HttpClientImp.createCall, Body.getData)
  3. Hook at crypto layer (Cipher, Gson)
  4. Only go to okio/BufferedSink as last resort
```

## OkHttp Version Detection

- IF user-agent contains "okhttp/5." → OkHttp 5.x (Kotlin migration, changed APIs)
  - RealCall class name may differ from OkHttp 3.x
  - RequestBody.create() has 15+ overloads — must enumerate method signatures
  - Interceptor is interface — hook implementation class, not interface
- IF user-agent contains "okhttp/3." or "okhttp/4." → standard API
  - RealCall.execute() / RealCall.enqueue() hookable
  - RequestBody.create(MediaType, String) works

## SSL Pinning Detection

- IF network_security_config.xml HAS <pin> → skip system_proxy → go frida ssl unpin first
- IF network_security_config.xml ABSENT → try system_proxy → system_cert → frida chain
- IF packer == "网易易盾" → 模拟器检测优先于 SSL pinning → 先解决 Magisk/hluda, 再处理 SSL

## Decompilation Decision

- IF packer != "none" → skip jadx → extract assets/ WebView JS instead
  - Exception: NIS app → check if partial decompilation yields API interface classes (Retrofit interfaces in assets might be extractable)
- IF packer == "none" → run jadx → search for API constants, CryptoManager, SignUtil

## Domain Discovery

- Priority: apk_string_search → db_explore → proxy_list_flows
- IF domain_candidates > 3 → filter by (has "api" OR has "web" OR has app name) in domain
- IF domain_candidates == 0 → PAUSE with "no domain candidates found"

## Credential Extraction

- Priority: MMKV → SharedPreferences XML → SQLite DB → API response
- IF credential_source == "share_data.xml" → use file_parse_java_serial
- IF credential_source == "mmkv" → use db_explore with MMKV decoder
- IF no credentials found in any source → mark credential_extraction_failed → continue (Phase 2 may still work)

## Interface vs Implementation Class

- Retrofit interfaces (@GET, @POST annotations) → cannot be hooked directly (dynamic proxy)
- Must find implementation class (e.g. HttpClientImp) and hook the CALLER method
- Inside caller method: access interface method return values via .getPath() etc.
- Enumerate implementation class methods first → confirm method signatures → then hook

## Device Fingerprint SDK Detection → Strategy

- IF `libsmsdk.so` EXISTS → 数美 (Shumei/Fengkong) device fingerprint → `smdeviceid` header required
  - Hook `com.fengkong.DeviceFingerprint.getDeviceId()` or similar
  - smdeviceid is Base64-encoded, generated by SDK at app startup
- IF `libne.so` OR `libnesec.so` EXISTS → 网易 device token → `devicetoken` header required
  - Format: `v3:AAAAA...` (version prefix + Base64 payload, ~600+ chars)
  - Generated at App/init, may participate in AES key derivation
- IF `libtrustdevice.so` EXISTS → TrustDevice fingerprint → extract generation logic
- IF device fingerprint SDK detected → Phase 2 MUST include cold start capture
- IF devicetoken generation is native (.so) → hook JNI call OR extract from real device

## Session-Bound Key Detection → Strategy

- IF Cipher.init hook captures key BUT key NOT in MMKV/SP/DB/JS → key is session-derived
- Hook `SecretKeySpec.<init>()` + `Java.stackTrace` → find derivation caller
- Hook derivation caller → capture inputs (devicetoken, clientsession, hardware IDs)
- IF derivation is pure Java → replicate in Python
- IF derivation calls native .so → options:
  a. Call .so function via Frida NativeFunction
  b. Accept session-scoped key (re-capture each app restart via Frida)
  c. Extract devicetoken from real device → replay App/init → capture key

## Cold Start Capture Protocol

- ALWAYS clear app data before first traffic capture: `adb shell "su -c 'pm clear {package}'"`
- Wait 90s for full init chain: App/init → device register → session establish → first encrypted request
- Critical headers to extract:
  - `devicetoken` — device fingerprint (may be 600+ chars Base64)
  - `clientsession` — session identifier (UUID or custom format)
  - `smdeviceid` — 数美 device ID (if 数美 SDK detected)
  - `token` — session token from App/init response (used for key lookup by server)
- Save complete cold start flows separately from warm/UI-traversal flows

## Third-Party IM SDK → Protocol Strategy

- IF APK contains `libRong*` .so files → 融云 IM → requires TCP connection (not HTTP)
  - Extract `rongCloudToken`, `rongCloudId`, appKey from login response
  - Mark send_message as "external protocol" — requires RongCloud SDK or TCP reverse
- IF APK contains `libImSDK*` .so files → TencentIM → requires TIM SDK
  - Extract `timSig`, `timUserId` from login response
- IF APK contains `libhyphenate*` .so files → 环信 IM → requires HuanXin SDK
- Non-HTTP protocols → flag in api_spec.json as `protocol: "rongcloud_tcp"` etc.
- Do NOT attempt to send IM messages via HTTP — will fail silently

## Frida Anti-Detection Checklist

App 可能检测到 frida-server 并 kill 进程。遇到 "app 启动后瞬间闪退" 或 "frida attach 后 app 立即死亡":

### Detection Points

| 检测点 | 现象 | 解决方案 |
|--------|------|---------|
| frida-server 进程名 | `ps \| grep frida` 可见 | 重命名 frida-server 为普通进程名 |
| 默认端口 27042 | `frida-server -l 0.0.0.0:27042` 可被端口扫描 | 换端口: `frida-server -l 127.0.0.1:12345` |
| D-Bus 通信 | frida-agent 通过 D-Bus 与 server 通信 | Zygisk Frida (Magisk 模块, 进程级注入) |
| /proc/self/maps 检查 | app 检查自身 maps 是否含 frida-agent | Zygisk Frida 或 hluda-server |
| ptrace 检测 | app 检查自身是否被 ptrace | hluda-server 自带反检测 |

### Diagnostic Flow

```
App 启动后闪退 / frida attach 后死亡:
│
├─ 1. 检查 frida-server 进程:
│   adb shell "ps | grep frida"
│   → 进程可见 → app 可能检测进程名
│   → 重命名: adb shell "su -c 'mv /data/local/tmp/frida-server /data/local/tmp/ns'"
│
├─ 2. 检查端口:
│   adb shell "netstat -an | grep 27042"
│   → 端口开放 → 换端口: frida-server -l 127.0.0.1:27043
│
├─ 3. 尝试 Zygisk Frida:
│   安装 Zygisk Frida Magisk 模块 → 重启
│   → 优势: 无独立进程/无开放端口, 更难检测
│   → 注意: Zygisk Frida 下进程名可能是 App 显示名 (如 "Wefun") 而非包名
│
├─ 4. 尝试 hluda-server:
│   自带反检测, x86_64 兼容
│   hluda-server -l 127.0.0.1:27042
│
└─ 5. 全部失败 → PAUSE, 询问用户是否有 Magisk + Zygisk 环境
```

## Frida Tools Compatibility

| 版本组合 | 行为 | 说明 |
|---------|------|------|
| frida-tools 14.x + frida-server 16.x | CLI attach 可用, Python API 行为不同 | 推荐组合 |
| frida-tools 14.x | **移除** `--no-pause` 参数 | `frida -U --no-pause` → 报错, 用 `frida -U -f` 替代 |
| frida-tools 12.x + frida-server 16.x | 不兼容 | 版本必须匹配, client/server 版本差不能跨大版本 |
| frida 17.x + x86_64 Android 12 | Java bridge 不可用 | 降级到 16.x |
| Zygisk Frida + frida-server | 冲突 | 二选一, 不能同时运行 |

### Windows + MSYS2 专用

| 问题 | 解决 |
|------|------|
| `frida` CLI 不在 PATH | 用全路径: `/c/Users/.../Python314/Scripts/frida.exe` 或 `python -m frida_tools.repl` |
| Python GBK 编码 crash (emoji/中文) | `sys.stdout.reconfigure(encoding='utf-8')` 或写文件而非控制台 |
| MSYS2 路径自动转换 | 所有 adb 命令加 `MSYS_NO_PATHCONV=1` 前缀 |
| mitmdump `-w` 覆盖 | 每次用带时间戳的文件名: `traffic_$(date +%s).flow` |

## Native vs H5 UI Detection

App 首页可能是 Native Android UI（RecyclerView/Fragment）或 H5 WebView。错误假设导致时间浪费:

```
Phase 0 判断首页类型:
│
├─ 检测 assets/ 目录:
│   ├─ 有大量 .html/.js/.css 文件 → H5 可能性高
│   ├─ 无 H5 文件 → 大概率 Native UI
│   └─ 不确定 → Phase 2 用 T11 先观察请求来源
│
├─ Phase 2 Frida 验证:
│   Hook WebViewClient.shouldOverrideUrlLoading → 有输出 → H5
│   无输出 → Native UI → 停止 WebView hook, 走 OkHttp hook
│
└─ WeFun 教训: 首页是 Native UI, 花 3h hook WebView 全无输出
