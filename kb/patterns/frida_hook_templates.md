# Frida Hook Template Library

Battle-tested patterns from real reverse engineering sessions. Each template includes safety level, packer compatibility, and known pitfalls.

## Template Selection Quick Reference

| Template | Safety | NIS | 360 | Purpose |
|----------|--------|-----|-----|---------|
| T1: Request Headers | Safe | Yes | 16.x | Capture auth headers, user-agent |
| T2: Body.getData | Safe | Yes | 16.x | Response body decryption point |
| T3: HttpClientImp.createCall | Safe | Yes | 16.x | Request params + endpoint paths |
| T4: Cipher.doFinal | Safe | Yes | 16.x | Encryption algorithm detection |
| T5: Cipher.init | Safe | Yes | 16.x | Key + IV capture |
| T6: Gson.toJson | Unstable | Caution | 16.x | Serialization format |
| T7: OkHttp newCall | Safe | Yes | 16.x | Traffic indicator |
| T8: SecretKeySpec init | Safe | Yes | 16.x | Key material capture |
| T9: Key Derivation Trace | Safe | Yes | 16.x | Stack trace + derivation caller |
| T10: 360 Class Poll | Safe | N/A | **专用** | Wait for runtime dex decryption |
| T11: OkHttp URL 全量 | Safe | All | 16.x | Phase 2 第一步: 全量记录 URL, 不过滤 |
| T12: WebSocket Hook | Safe | All | 16.x | WS 消息捕获 (OkHttp+Java-WebSocket) |
| T13: 反重载 Crash | Safe | All | 16.x | overload safety wrapper, 禁止高危方法 |

## Core Principle: App-Layer First, Not Bottom-Up

```
WRONG (bottom-up):  okio/BufferedSink → BufferedSource → ... → CRASH
RIGHT (top-down):   Headers → newCall → createCall → Body → Cipher → Gson
```

Start from application-layer APIs. Only go to crypto layer after confirming app-layer hooks are stable.

---

## T1: Request Headers Capture

**Target:** `okhttp3.Request$Builder.header(String, String)` or app-specific header builder
**Captures:** Authorization, pub_sign, pub_ticket, pub_enc, user-agent headers
**Safety:** Safe — simple method hook, no reflection
**Pitfalls:** OkHttp 5.x class names may differ from 4.x
**Strategy:** Hook this FIRST. Confirms Frida is working before attempting more complex hooks.

```javascript
// T1: Request Header Capture (NIS-safe)
Java.perform(function() {
    var RequestBuilder = Java.use("okhttp3.Request$Builder");
    RequestBuilder.header.overload('java.lang.String', 'java.lang.String').implementation = function(name, value) {
        console.log("[T1] header: " + name + " = " + value);
        send({"hook": "header", "name": name, "value": value});
        return this.header(name, value);
    };

    // Also hook addHeader for multi-value headers
    RequestBuilder.addHeader.overload('java.lang.String', 'java.lang.String').implementation = function(name, value) {
        console.log("[T1] addHeader: " + name + " = " + value);
        return this.addHeader(name, value);
    };
});
```

---

## T2: Response Body Capture (Minimal, NIS-Safe)

**Target:** `okhttp3.ResponseBody.getData()` or Kotlin data class getter
**Captures:** Raw response bytes → hex dump for encryption analysis
**Safety:** Safe — single getter hook, no reflection, no enumeration
**Pitfalls:** Return type may be ByteString (OkHttp 5.x) not byte[]. Check method signature first.
**Strategy:** The most successful hook from the 18-version iteration. v14 was this single hook.

```javascript
// T2: Body.getData — Minimal Response Capture (NIS-safe, v14 pattern)
Java.perform(function() {
    // NOTE: Enumerate method signatures FIRST before hooking.
    // The class and method names depend on OkHttp version and obfuscation.
    // Search unpacked APK strings for "RequestBody" or "getData" to find actual class.

    var Body = Java.use("okhttp3.ResponseBody");  // Adjust class name as needed

    // Try getData() — may be in parent class or Kotlin synthetic
    Body.getData.implementation = function() {
        var result = this.getData();
        console.log("[T2] Body.getData() = " + result.length + " bytes");

        // Hex dump first 128 bytes for crypto analysis
        var hex = "";
        for (var i = 0; i < Math.min(result.length, 128); i++) {
            hex += ("0" + (result[i] & 0xFF).toString(16)).slice(-2);
        }
        send({"hook": "Body.getData", "bytes": result.length, "hex": hex});
        return result;
    };
});
```

---

## T3: Request Parameter Capture (createCall)

**Target:** App-specific HTTP client implementation class (e.g. `com.example.http.HttpClientImp`)
**Captures:** Request method, path, query params
**Safety:** Safe — hooks implementation class method, calls interface methods inside hook
**Pitfalls:** Must find the IMPLEMENTATION class, not the Retrofit interface.
**Strategy:** v15 pattern. Enumerate methods of HttpClientImp first, then hook createCall.

```javascript
// T3: createCall — Request Capture (NIS-safe, v15 pattern)
Java.perform(function() {
    // Step 1: Find the implementation class (NOT the interface!)
    // Search APK strings for "createCall" or "HttpClient" to find class name.
    var HttpCli = Java.use("com.example.http.HttpClientImp");

    // Step 2: Enumerate method signatures first to find createCall overload
    // Look for: createCall(HttpRequest), createCall(String, HttpRequest), etc.

    // Step 3: Hook createCall — call interface methods INSIDE the hook
    HttpCli.createCall.overload('com.example.http.HttpRequest').implementation = function(req) {
        var path = "";
        var method = "";
        // Call INTERFACE methods on the request object — these work when called from inside the hook
        try { path = req.getPath(); } catch(e) {}
        try { method = req.getHttpMethod(); } catch(e) {}

        console.log("[T3] createCall: " + method + " " + path);
        send({"hook": "createCall", "method": method, "path": path});

        var result = this.createCall(req);
        return result;
    };
});
```

---

## T4: Cipher.doFinal — Encryption Detection

**Target:** `javax.crypto.Cipher.doFinal(byte[])`
**Captures:** Input/output byte arrays → algorithm detection
**Safety:** Safe — system class hook, never triggers detection
**Pitfalls:** Very high call frequency. Filter by stack trace or calling class to reduce noise.
**Strategy:** Used in crypto_detector preset. Combine with T5 for key capture.

```javascript
// T4: Cipher.doFinal — Algorithm Detection (safe for all packers)
Java.perform(function() {
    var Cipher = Java.use("javax.crypto.Cipher");
    var String = Java.use("java.lang.String");

    Cipher.doFinal.overload('[B').implementation = function(input) {
        var result = this.doFinal(input);
        var algo = this.getAlgorithm();
        var mode = "";

        // Only log AES operations (too many for RSA/ECDH)
        if (algo.indexOf("AES") !== -1) {
            console.log("[T4] Cipher.doFinal algo=" + algo +
                        " in=" + input.length + "B out=" + result.length + "B");
            send({"hook": "Cipher.doFinal", "algorithm": algo,
                  "input_len": input.length, "output_len": result.length});
        }
        return result;
    };
});
```

---

## T5: Cipher.init — Key + IV Capture

**Target:** `javax.crypto.Cipher.init(int, Key, ...)`
**Captures:** AES key bytes + IV (AlgorithmParameterSpec)
**Safety:** Safe — system class hook
**Pitfalls:** Must handle multiple overloads (init(mode, key), init(mode, key, params), etc.)
**Strategy:** Critical for Phase 3. This is where the encryption key material appears.

```javascript
// T5: Cipher.init — Key + IV Capture (safe for all packers)
Java.perform(function() {
    var Cipher = Java.use("javax.crypto.Cipher");
    var Arrays = Java.use("java.util.Arrays");

    Cipher.init.overload('int', 'java.security.Key', 'java.security.spec.AlgorithmParameterSpec').implementation = function(opmode, key, params) {
        var algo = this.getAlgorithm();
        if (algo.indexOf("AES") !== -1) {
            var keyBytes = key.getEncoded();
            var keyHex = "";
            for (var i = 0; i < keyBytes.length; i++) {
                keyHex += ("0" + (keyBytes[i] & 0xFF).toString(16)).slice(-2);
            }
            console.log("[T5] Cipher.init AES key=" + keyHex + " (" + (keyBytes.length * 8) + "bit)");

            // Try to get IV from params
            var ivHex = "none";
            try {
                var IvSpec = Java.use("javax.crypto.spec.IvParameterSpec");
                var ivBytes = Java.cast(params, IvSpec).getIV();  // CAUTION: Java.cast may crash NIS
                ivHex = "";
                for (var j = 0; j < ivBytes.length; j++) {
                    ivHex += ("0" + (ivBytes[j] & 0xFF).toString(16)).slice(-2);
                }
            } catch(e) {}

            send({"hook": "Cipher.init", "algorithm": algo, "opmode": opmode,
                  "key": keyHex, "key_bits": keyBytes.length * 8, "iv": ivHex});
        }
        return this.init(opmode, key, params);
    };

    // Simpler overload (without AlgorithmParameterSpec — ECB mode)
    Cipher.init.overload('int', 'java.security.Key').implementation = function(opmode, key) {
        var algo = this.getAlgorithm();
        if (algo.indexOf("AES") !== -1) {
            var keyBytes = key.getEncoded();
            var keyHex = "";
            for (var i = 0; i < keyBytes.length; i++) {
                keyHex += ("0" + (keyBytes[i] & 0xFF).toString(16)).slice(-2);
            }
            console.log("[T5] Cipher.init ECB key=" + keyHex);
            send({"hook": "Cipher.init", "algorithm": algo, "opmode": opmode,
                  "key": keyHex, "key_bits": keyBytes.length * 8});
        }
        return this.init(opmode, key);
    };
});
```

---

## T6: Gson Serialization

**Target:** `com.google.gson.Gson.toJson(Object)`
**Captures:** Request body serialization → confirms JSON format and field names
**Safety:** Unstable — high call frequency on NIS apps
**Pitfalls:** Don't hook all toJson calls. Filter by class name or stack trace.
**Strategy:** Use selectively. Only enable when you need to confirm serialization format.

```javascript
// T6: Gson.toJson — Serialization Confirmation (UNSTABLE on NIS)
Java.perform(function() {
    var Gson = Java.use("com.google.gson.Gson");

    Gson.toJson.overload('java.lang.Object').implementation = function(obj) {
        var result = this.toJson(obj);
        var className = obj.getClass().getName();

        // Only log API-related classes (filter out UI, internal)
        if (className.indexOf("Request") !== -1 || className.indexOf("Param") !== -1) {
            console.log("[T6] Gson.toJson class=" + className + " -> " + result);
            send({"hook": "Gson.toJson", "class": className, "json": result});
        }
        return result;
    };
});
```

---

## T7: OkHttpClient.newCall — Traffic Indicator

**Target:** `okhttp3.OkHttpClient.newCall(Request)`
**Captures:** Every HTTP request URL + method → traffic count
**Safety:** Safe — high-level API, no reflection
**Pitfalls:** None. Use as first hook to confirm Frida is working.
**Strategy:** Always hook this first. Confirms hook is alive and counts API calls.

```javascript
// T7: OkHttpClient.newCall — Traffic Indicator (safest hook, do this first)
Java.perform(function() {
    var OkHttpClient = Java.use("okhttp3.OkHttpClient");

    OkHttpClient.newCall.overload('okhttp3.Request').implementation = function(request) {
        var url = request.url().toString();
        var method = request.method();
        console.log("[T7] newCall: " + method + " " + url);
        send({"hook": "newCall", "method": method, "url": url});
        return this.newCall(request);
    };
});
```

---

## T8: SecretKeySpec — Key Material

**Target:** `javax.crypto.spec.SecretKeySpec.<init>(byte[], String)`
**Captures:** Raw key bytes at construction time
**Safety:** Safe — system class hook
**Pitfalls:** May fire for non-API crypto (TLS, WebView). Filter by algorithm.
**Strategy:** Use as backup if Cipher.init doesn't fire (key might be set via SecretKeySpec).

```javascript
// T8: SecretKeySpec — Key Material Capture
Java.perform(function() {
    var SecretKeySpec = Java.use("javax.crypto.spec.SecretKeySpec");

    SecretKeySpec.$init.overload('[B', 'java.lang.String').implementation = function(key, algorithm) {
        if (algorithm.indexOf("AES") !== -1) {
            var keyHex = "";
            for (var i = 0; i < Math.min(key.length, 32); i++) {
                keyHex += ("0" + (key[i] & 0xFF).toString(16)).slice(-2);
            }
            console.log("[T8] SecretKeySpec AES key=" + keyHex + " (" + (key.length * 8) + "bit)");
            send({"hook": "SecretKeySpec", "algorithm": algorithm,
                  "key": keyHex, "key_bits": key.length * 8});
        }
        return this.$init(key, algorithm);
    };
});
```

---

## Composition: Recommended Hook Orders

### NIS App (libnesec.so) — Minimal Safe Chain
```
1. T7 (newCall)        → confirm Frida alive
2. T1 (Headers)        → capture auth headers
3. T3 (createCall)     → capture request params + endpoints
4. T2 (Body.getData)   → capture response body
5. T4+T5 (Cipher)      → algorithm + key
6. T6 (Gson)           → ONLY if needed, selective
```

### No Packer — Full Suite
```
1. T7 (newCall)        → traffic indicator
2. T1 (Headers)        → auth headers
3. T3 (createCall)     → request params
4. T2 (Body.getData)   → response body
5. T8 (SecretKeySpec)  → key material
6. T4+T5 (Cipher)      → algorithm + key (cross-validate with T8)
7. T6 (Gson)           → serialization format
```

### 360加固 — frida 16.x + T10 Polling
```
1. T10 (Class Poll)  → setInterval 等待类加载 (~500ms delay)
2. T1 (Headers)      → 捕获 auth headers
3. T3 (createCall)   → 捕获请求参数 + endpoint
4. T4+T5 (Cipher)    → 算法 + key
→ 仅 frida 16.x 可用 (17.x 在 x86_64 Android 12 上注入失败)
→ 所有静态 hook 失败 → fallback H5/WebView JS static analysis
```

---

## T9: Device Registration / App/init Capture

**Target:** `SecretKeySpec.<init>(byte[], String)` with stack trace, OR app-specific device ID generator
**Captures:** AES key derivation + stack trace to find derivation caller + devicetoken generation
**Safety:** Safe — system class hook with stack trace logging (no reflection/cast)
**Pitfalls:** Stack trace logging is verbose. Only enable during cold start capture. Disable after capturing derivation call chain.
**Strategy:** Critical for session-bound key apps. Hook SecretKeySpec to find WHERE the key comes from, not just what the key is.

```javascript
// T9: Key Derivation Trace — Capture key + stack trace to find derivation function
Java.perform(function() {
    var SecretKeySpec = Java.use("javax.crypto.spec.SecretKeySpec");
    var Thread = Java.use("java.lang.Thread");
    var Throwable = Java.use("java.lang.Throwable");

    SecretKeySpec.$init.overload('[B', 'java.lang.String').implementation = function(key, algorithm) {
        if (algorithm.indexOf("AES") !== -1) {
            var keyHex = "";
            for (var i = 0; i < Math.min(key.length, 32); i++) {
                keyHex += ("0" + (key[i] & 0xFF).toString(16)).slice(-2);
            }

            // Capture stack trace to find WHO created this key
            var stack = Thread.currentThread().getStackTrace();
            var trace = [];
            for (var i = 2; i < Math.min(stack.length, 10); i++) {
                trace.push(stack[i].toString());
            }

            console.log("[T9] AES-" + (key.length * 8) + " key=" + keyHex);
            console.log("[T9] Stack: " + trace.join(" <- "));
            send({"hook": "KeyDerivation", "key": keyHex, "bits": key.length * 8, "stack": trace});
        }
        return this.$init(key, algorithm);
    };
});
```

**Using T9 results:**
1. Key hex captured → confirms key length and value
2. Stack trace reveals the CALLER class/method that computed the key
3. Hook that caller next → capture derivation inputs (devicetoken, etc.)
4. Replicate derivation in Python

**T9 + Cold Start Workflow:**
```
1. pm clear {package}                        # force cold start
2. Start T9 hook (output to file)            # capture key derivation
3. Launch app, wait for App/init complete    # ~90 seconds
4. Check T9 output → find key + stack trace  # identify derivation caller
5. Hook derivation caller (from stack trace) # capture inputs
6. Replicate derivation in Python            # generate key without Frida
```

### Cold Start Capture (T7+T9 Combo)

```
1. T7 (newCall) → confirm traffic flows
2. T9 (SecretKeySpec) → capture key derivation
3. Wait for App/init → device register → first encrypted request
4. Collect: devicetoken, clientsession, smdeviceid from T1 headers
5. Collect: derived key from T9 output
6. Collect: derivation caller from T9 stack trace
```

### T10: 360加固 Class Loading Poll

**Purpose:** 360加固运行时解密真实 dex，类加载有延迟。`Java.use()` 在 VM 刚就绪时抛出 `ClassNotFoundException`。需要轮询等待。

**Safety Level:** Safe (no dangerous operations)

**Packer Compatibility:** 360加固 only (libjiagu.so)

**Frida Version:** 16.x (17.x broken on x86_64 Android 12)

**Template:**
```javascript
// T10: 360加固 — 等待运行时解密完成后再 hook
var CHECK_INTERVAL = 500;  // 500ms polling
var MAX_WAIT = 30000;      // 30s timeout
var waited = 0;

var interval = setInterval(function() {
    Java.perform(function() {
        try {
            // Try to load the target class — replace with actual class name
            var TargetClass = Java.use("com.example.TargetClass");
            
            // === Hook methods here ===
            TargetClass.targetMethod.implementation = function() {
                var result = this.targetMethod.apply(this, arguments);
                console.log("[T10] Hooked: " + result);
                return result;
            };
            
            console.log("[T10] Class loaded after " + waited + "ms");
            clearInterval(interval);
        } catch(e) {
            // Class not loaded yet — continue polling
            waited += CHECK_INTERVAL;
            if (waited >= MAX_WAIT) {
                console.log("[T10] Timeout after " + waited + "ms — class never loaded");
                clearInterval(interval);
            }
        }
    });
}, CHECK_INTERVAL);
```

**hifun 实战验证:**
```
目标类: com.hifun.sdk.HiFunHttpHelper
加载延迟: ~500-1000ms (360解密 dex 耗时)
Hook 成功: HiFunHttpHelper.sha1(), generateParamsSign(), HeaderInterceptor.intercept()
```

**已知问题:**
- `Java.perform()` 中的 `Java.use()` 在 360 解密完成前失败
- 不要尝试 `Java.enumerateLoadedClasses()` — 360 可能检测
- 超时时间 30s 足够，360 解密通常 1-2s 内完成

**Hook 推荐顺序 (360加固专用):**
```
1. T10 (Class Poll)  → 等待类加载
2. T1 (Headers)      → 捕获 auth headers
3. T3 (createCall)   → 捕获请求参数 + endpoint
4. T4+T5 (Cipher)    → 算法 + key
```

---

## T11: OkHttp URL 全量 Hook（端点发现专用）

**Purpose:** Phase 2 第一步必用。记录所有 OkHttp 请求 URL，不过滤、不 crash。替代带 `sign=` 过滤的窄条件 Hook。

**Safety Level:** Safe (no dangerous operations)

**Packer Compatibility:** All (frida 16.x required for 360)

**Template:**
```javascript
// T11: OkHttp URL 全量记录 — 不过滤，先全量再分析
Java.perform(function() {
  var RequestBuilder = Java.use("okhttp3.Request$Builder");
  
  // 安全获取重载 — 避免 "has more than one overload" crash
  var buildMethod = RequestBuilder.build;
  var buildOverloads = buildMethod.overloads;
  
  // Hook url(String) overload
  try {
    RequestBuilder.url.overload('java.lang.String').implementation = function(url) {
      console.log("[OKHTTP] " + url.toString());
      return this.url(url);
    };
  } catch(e) {
    console.log("[T11] url(String) hook failed: " + e);
    // Fallback: hook build() instead
    RequestBuilder.build.implementation = function() {
      var req = this.build();
      try {
        var url = req.url().toString();
        console.log("[OKHTTP] " + url);
      } catch(e2) {}
      return req;
    };
  }
});
```

**使用方式:**
```
1. 注入 T11 → 启动 App → 操作 App 触发网络请求
2. 收集所有 [OKHTTP] 日志 → 去重 → 按路径分组
3. 确认 endpoint 后再决定是否加签名/加密 hook
```

**WeFun 教训:** 初始 Hook 只过滤 `sign=` → Native API 没有 sign 参数 → 全漏。改为全量记录 → 5 分钟找到 `recommend_app/app/v1/roomlist`。

---

## T12: WebSocket Hook 模板

**Purpose:** 捕获 OkHttp WebSocket + Java-WebSocket 通信。混合架构 App（Native + WebSocket）必用。

**Safety Level:** Safe (only wraps callbacks, no class enumeration)

**Template:**
```javascript
// T12: WebSocket Hook — OkHttp WS + Java-WebSocket
Java.perform(function() {
  // OkHttp WebSocket
  try {
    var OkHttpWS = Java.use("okhttp3.internal.ws.RealWebSocket");
    OkHttpWS.send.implementation = function(text) {
      console.log("[WS-OUT] " + text.toString());
      return this.send(text);
    };
  } catch(e) {}

  // Java-WebSocket (常用开源库)
  try {
    var WebSocketClient = Java.use("org.java_websocket.client.WebSocketClient");
    WebSocketClient.onMessage.implementation = function(message) {
      console.log("[WS-IN] " + message.toString());
      this.onMessage(message);
    };
    WebSocketClient.send.implementation = function(text) {
      console.log("[WS-OUT] " + text.toString());
      this.send(text);
    };
  } catch(e) {}
});
```

**注意:** WebSocket 数据量大，输出时可用 `send(text.substring(0, 200))` 截断。如果无输出 → App 可能不用 WebSocket，不要花时间继续排查。

---

## T13: 反方法重载 Crash 包装器

**Purpose:** 所有 Java method hook 的标准安全包装。Frida `has more than one overload` 错误是最高频 crash 原因。

**Template:**
```javascript
// T13: 安全 Hook 包装器 — 自动处理 overload
function safeHook(className, methodName, argTypes, implementation) {
  Java.perform(function() {
    try {
      var clazz = Java.use(className);
      if (argTypes && argTypes.length > 0) {
        clazz[methodName].overload.apply(clazz[methodName], argTypes)
          .implementation = implementation;
      } else {
        clazz[methodName].implementation = implementation;
      }
    } catch(e) {
      if (e.toString().indexOf("has more than one overload") > -1) {
        console.log("[T13] " + className + "." + methodName + " has multiple overloads:");
        var clazz = Java.use(className);
        clazz[methodName].overloads.forEach(function(overload) {
          console.log("  overload: " + overload.argumentTypes);
        });
      } else {
        console.log("[T13] Hook failed: " + e);
      }
    }
  });
}

// 使用示例:
// safeHook("okhttp3.Request$Builder", "url", ["java.lang.String"], function(url) { ... });
// safeHook("java.util.HashMap", "put", ["java.lang.Object", "java.lang.Object"], function(k, v) { ... });
```

**禁止 Hook 的方法（会 crash 大多数 App）:**
- `HashMap.put` — 调用频率极高，stack overflow
- `StringBuilder.append` — 调用频率极高
- `MessageDigest.digest` — 如果不处理 overloads
- 任何 `java.lang.*` 高频方法
