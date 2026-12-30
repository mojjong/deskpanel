package com.mojjong.deskpanel

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.Context
import android.content.BroadcastReceiver
import android.content.IntentFilter
import android.net.ConnectivityManager
import android.net.Network
import android.net.Uri
import android.os.Build
import android.os.BatteryManager
import android.os.Bundle
import android.text.InputType
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.webkit.WebViewAssetLoader
import androidx.core.content.ContextCompat
import com.google.zxing.integration.android.IntentIntegrator
import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody
import okio.Buffer
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.IOException
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

class MainActivity : Activity() {
    private data class Connection(
        val profile: PcProfile,
        val routes: ConnectionRoutes = ConnectionRoutes(profile.origin, profile.token, profile.routes, profile.verified)
    ) {
        val origin get() = profile.origin
        val token get() = profile.token
    }
    private val profileLock = Any()
    private val profiles by lazy { PcProfileStore(prefs) }
    private var reloadMode = ""
    private val currentProfileId get() = connection?.profile?.id.orEmpty()
    @Volatile private var connection: Connection? = null
    private val modelName get() = listOf(Build.MANUFACTURER, Build.MODEL).filter { it.isNotBlank() }.distinct().joinToString(" ").take(64)
    private val modelHeader by lazy { android.util.Base64.encodeToString(modelName.toByteArray(Charsets.UTF_8), android.util.Base64.URL_SAFE or android.util.Base64.NO_WRAP) }
    private val prefs by lazy { getSharedPreferences("deskpanel_connection", Context.MODE_PRIVATE) }
    private lateinit var web: WebView
    private lateinit var connectivity: ConnectivityManager
    private var callbackRegistered = false
    @Volatile private var pageReady = false
    private var firstPage = true
    private var setupDialog: AlertDialog? = null
    private var setupAddress: EditText? = null
    private var setupCode: EditText? = null
    private var setupStatus: TextView? = null
    private var pendingPairLink: String? = null
    @Volatile private var resumed = false
    private var batteryRegistered = false
    private var batteryLevel: Int? = null
    private var batteryState = "unknown"
    private val batteryReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.action == Intent.ACTION_BATTERY_CHANGED) readBattery(intent)
        }
    }

    private fun readBattery(intent: Intent) {
        val level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
        val scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, -1)
        val present = intent.getBooleanExtra(BatteryManager.EXTRA_PRESENT, true)
        val status = intent.getIntExtra(BatteryManager.EXTRA_STATUS, BatteryManager.BATTERY_STATUS_UNKNOWN)
        val plugged = intent.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0
        val percent = if (present && level >= 0 && scale > 0 && level <= scale)
            ((level.toLong() * 100 + scale / 2) / scale).toInt() else null
        val state = when {
            percent == null -> "unknown"
            status == BatteryManager.BATTERY_STATUS_CHARGING -> "charging"
            plugged && status == BatteryManager.BATTERY_STATUS_FULL -> "full"
            plugged -> "plugged"
            else -> "discharging"
        }
        if (batteryLevel == percent && batteryState == state) return
        batteryLevel = percent
        batteryState = state
        publishBattery()
    }

    private fun publishBattery() {
        if (pageReady && !isFinishing && !isDestroyed)
            web.evaluateJavascript(
                "window.deskpanelNativeBattery && window.deskpanelNativeBattery(${batteryLevel ?: "null"}, ${JSONObject.quote(batteryState)})", null
            )
    }

    private fun startBattery() {
        if (batteryRegistered) return
        try {
            val sticky = ContextCompat.registerReceiver(this, batteryReceiver,
                IntentFilter(Intent.ACTION_BATTERY_CHANGED), ContextCompat.RECEIVER_NOT_EXPORTED)
            batteryRegistered = true
            sticky?.let(::readBattery)
        } catch (_: RuntimeException) {
            batteryLevel = null
            batteryState = "unknown"
            publishBattery()
        }
    }

    private fun stopBattery() {
        if (!batteryRegistered) return
        batteryRegistered = false
        try { unregisterReceiver(batteryReceiver) } catch (_: IllegalArgumentException) { }
    }
    private val weatherDelegate = lazy {
        WeatherController(this) { city, temp, condition, stale ->
            if (pageReady && !isFinishing && !isDestroyed) {
                web.evaluateJavascript(
                    "window.deskpanelNativeWeather && window.deskpanelNativeWeather(${JSONObject.quote(city)}, ${temp ?: "null"}, ${JSONObject.quote(condition)}, $stale)", null
                )
            }
        }
    }
    private val weather by weatherDelegate
    private val updaterDelegate = lazy { AppUpdater(this) }
    private val updater by updaterDelegate
    private var picker: ValueCallback<Array<Uri>>? = null
    private val worker = Executors.newSingleThreadExecutor()
    private val iconWorker = Executors.newSingleThreadExecutor()
    private val iconBusy = java.util.concurrent.atomic.AtomicBoolean(false)
    private val layoutWorker = Executors.newSingleThreadExecutor()
    private val layoutBusy = java.util.concurrent.atomic.AtomicBoolean(false)
    // One pointer request at a time, independent of pairing/status and slow Studio actions.
    private val pointerWorker = Executors.newSingleThreadExecutor()
    private val pointerBusy = java.util.concurrent.atomic.AtomicBoolean(false)
    private val pointerLock = Any()
    private var pointerGeneration = 0L
    private var pointerLease = ""
    private var pointerCall: okhttp3.Call? = null
    private fun invalidatePointer() {
        val generation = synchronized(pointerLock) {
            pointerGeneration++
            pointerLease = ""
            pointerCall?.cancel()
            pointerGeneration
        }
        // Same-address recovery and lifecycle changes invalidate the native
        // lease even when the visible PC/route key does not change. Tell JS
        // promptly so it never deliberately sends the next touch on that lease.
        if (::web.isInitialized && pageReady) runOnUiThread {
            if (pageReady && !isFinishing && !isDestroyed &&
                synchronized(pointerLock) { pointerGeneration == generation }) {
                web.evaluateJavascript("window.deskpanelPointerInvalidated && window.deskpanelPointerInvalidated()", null)
            }
        }
    }
    private val controlBusy = java.util.concurrent.atomic.AtomicBoolean(false)
    private val http = OkHttpClient.Builder()
        .connectTimeout(3, TimeUnit.SECONDS)
        .readTimeout(4, TimeUnit.SECONDS)
        .writeTimeout(3, TimeUnit.SECONDS)
        .callTimeout(5, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .retryOnConnectionFailure(false)
        .build()

    private val routeListener = RouteListener { ip, port ->
        val current = connection
        if (current != null && current.routes.learn(ip, port) && current.routes.active == null) requestKick()
    }
    private val networkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) = networkChanged()
        override fun onLost(network: Network) = networkChanged()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        pendingPairLink = if (savedInstanceState == null) pairingLink(intent) else null
        synchronized(profileLock) {
            profiles.migrate()
            connection = profiles.active()?.let { Connection(it) }
        }

        val assetLoader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()
        val nativeScript = assets.open("native.js").bufferedReader().use { it.readText() }
        web = WebView(this)
        web.setBackgroundColor(0xff000000.toInt())
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = true // SAF file chooser; external navigation is blocked.
            javaScriptCanOpenWindowsAutomatically = false
            setSupportMultipleWindows(false)
            mixedContentMode = android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW
            mediaPlaybackRequiresUserGesture = true
        }
        WebView.setWebContentsDebuggingEnabled(false)
        web.addJavascriptInterface(NativeBridge(), "DeskPanelNative")
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = true
            @Suppress("DEPRECATION")
            override fun shouldOverrideUrlLoading(view: WebView, url: String): Boolean = true
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                val url = request.url
                if (url.scheme != "https" || url.host != APP_HOST || url.port !in listOf(-1, 443)) {
                    return reply(403, """{"error":"blocked_origin"}""")
                }
                if (request.method != "GET") return reply(405, """{"error":"method_not_allowed"}""")
                if (url.path == "/api/v1/metrics") return metrics()
                if (url.path != "/assets/index.html") return reply(404, """{"error":"not_found"}""")
                val response = assetLoader.shouldInterceptRequest(url) ?: return reply(404, """{"error":"asset_missing"}""")
                response.responseHeaders = mapOf(
                    "Cache-Control" to "no-store",
                    "Content-Security-Policy" to "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data: blob:; font-src data:; connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
                )
                return response
            }
            override fun onPageFinished(view: WebView, url: String) {
                if (url != APP_URL || isFinishing || isDestroyed) return
                web.evaluateJavascript(nativeScript) {
                    if (isFinishing || isDestroyed) return@evaluateJavascript
                    pageReady = true
                    publishBattery()
                    if (resumed) weather.start()
                    updatePage(reloadMode)
                    reloadMode = ""
                    if (firstPage) {
                        firstPage = false
                        val link = pendingPairLink
                        pendingPairLink = null
                        if (link != null) showSetup(link)
                        else if (connection == null) showSetup()
                    }
                }
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView, filePathCallback: ValueCallback<Array<Uri>>,
                fileChooserParams: FileChooserParams
            ): Boolean {
                picker?.onReceiveValue(null)
                picker = filePathCallback
                val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    val allowed = fileChooserParams.acceptTypes.filter { it in listOf("image/png","image/jpeg","image/gif","image/webp") }
                    type = if (allowed.size > 1) "image/*" else (allowed.firstOrNull() ?: "image/gif")
                    if (allowed.size > 1) putExtra(Intent.EXTRA_MIME_TYPES, allowed.toTypedArray())
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                try {
                    @Suppress("DEPRECATION")
                    startActivityForResult(intent, PICK_GIF)
                } catch (_: android.content.ActivityNotFoundException) {
                    picker?.onReceiveValue(null)
                    picker = null
                }
                return true
            }
        }
        setContentView(web)
        // The window decor must exist before accessing its insets controller.
        immersive()
        web.loadUrl(APP_URL)
        connectivity = getSystemService(ConnectivityManager::class.java)
        try {
            connectivity.registerDefaultNetworkCallback(networkCallback)
            callbackRegistered = true
        } catch (_: RuntimeException) { /* resume still retries */ }
    }

    private fun pointerRequest(current: Connection, origin: okhttp3.HttpUrl, payload: String,
                               json: JSONObject, complete: (Int, String) -> Unit) {
        val started = android.os.SystemClock.elapsedRealtime()
        val op = json.optString("pointer")
        val changed = """{"error":"pointer_session_changed"}"""
        if (op !in setOf("open", "close", "move", "scroll", "click", "zoom", "gesture")) {
            complete(400, """{"error":"invalid_pointer"}"""); return
        }
        val generation = synchronized(pointerLock) {
            if (!pageReady || !resumed || connection !== current || current.routes.active?.url != origin ||
                (op != "open" && (pointerLease.isEmpty() || pointerLease != json.optString("session")))) {
                complete(409, changed); return
            }
            if (!pointerBusy.compareAndSet(false, true)) { complete(429, """{"error":"busy"}"""); return }
            if (op == "open") pointerLease = ""
            pointerGeneration
        }
        fun same() = pageReady && resumed && connection === current && current.routes.active?.url == origin &&
            pointerGeneration == generation
        try {
            pointerWorker.execute {
                var code = 503
                var result = """{"error":"control_failed"}"""
                try {
                    val req = Request.Builder().url(origin.newBuilder().addPathSegments("api/v1/control").build())
                        .header("Authorization", "Bearer ${current.token}")
                        .header("Cache-Control", "no-store")
                        .post(payload.toRequestBody("application/json".toMediaType())).build()
                    val call = http.newCall(req)
                    call.timeout().timeout(if (op == "open") 1500L else 650L, TimeUnit.MILLISECONDS)
                    val valid = synchronized(pointerLock) {
                        // Opening a lease does not inject input. Allow the worker a brief
                        // scheduling delay for the handshake; real events retain the 250ms age cap.
                        val queueAgeLimit = if (op == "open") 750L else 250L
                        if (same() && android.os.SystemClock.elapsedRealtime() - started <= queueAgeLimit) {
                            pointerCall = call; true
                        } else false
                    }
                    if (valid) {
                        call.execute().use { res ->
                            if (res.code in 300..399) {
                                code = 502; result = """{"error":"redirect_blocked"}"""
                            } else {
                                result = readLimited(res.body).toString(Charsets.UTF_8)
                                code = res.code
                            }
                        }
                    } else { code = 409; result = changed }
                } catch (_: Exception) {
                    // There may be an effect if the reply was lost. Never retry.
                } finally {
                    synchronized(pointerLock) {
                        pointerCall = null
                        if (!same()) { code = 409; result = changed }
                        else if (code == 200 && op == "open") {
                            val lease = runCatching { JSONObject(result).getString("session") }.getOrNull()
                            if (lease != null && lease.matches(Regex("[0-9a-f]{32}"))) pointerLease = lease
                            else { code = 409; result = changed }
                        } else if (op == "close" || code == 401 || code == 403) pointerLease = ""
                        pointerBusy.set(false)
                    }
                    complete(code, result)
                }
            }
        } catch (_: java.util.concurrent.RejectedExecutionException) {
            pointerBusy.set(false); complete(503, """{"error":"control_failed"}""")
        }
    }

    private inner class NativeBridge {
        @JavascriptInterface fun control(requestId: String, payload: String) {
            if (!requestId.matches(Regex("[a-z0-9_]{1,48}")) || payload.length > 2048) return
            val current = if (pageReady) connection else null
            val activeOrigin = current?.routes?.active?.url
            fun complete(code: Int, response: String) = runOnUiThread {
                if (pageReady && connection === current && !isFinishing && !isDestroyed) {
                    web.evaluateJavascript("window.deskpanelControlResponse && window.deskpanelControlResponse(${JSONObject.quote(requestId)},$code,${JSONObject.quote(response)})", null)
                }
            }
            if (current == null) { complete(401, """{"error":"not_paired"}"""); return }
            if (activeOrigin == null) { complete(503, """{"error":"route_unavailable"}"""); return }
            val pointer = if (payload.isNotEmpty()) runCatching { JSONObject(payload) }.getOrNull()?.takeIf { it.has("pointer") } else null
            if (pointer != null) { pointerRequest(current, activeOrigin, payload, pointer, ::complete); return }
            if (!controlBusy.compareAndSet(false,true)) { complete(429, """{"error":"busy"}"""); return }
            try {
                worker.execute {
                    try {
                        if (connection !== current || current.routes.active?.url != activeOrigin) { complete(401, """{"error":"connection_changed"}"""); return@execute }
                        val builder = Request.Builder().url(activeOrigin.newBuilder().addPathSegments("api/v1/control").build())
                            .header("Authorization","Bearer ${current.token}").header("Cache-Control","no-store").header("Connection","close")
                        if (payload.isNotEmpty()) builder.post(payload.toRequestBody("application/json".toMediaType()))
                        http.newCall(builder.build()).execute().use { res ->
                            if (connection !== current) complete(401, """{"error":"connection_changed"}""")
                            else if (res.code in 300..399) complete(502, """{"error":"redirect_blocked"}""")
                            else complete(res.code,readLimited(res.body).toString(Charsets.UTF_8))
                        }
                    } catch (_: Exception) { complete(503, """{"error":"control_failed"}""") }
                    finally { controlBusy.set(false) }
                }
            } catch (_: java.util.concurrent.RejectedExecutionException) { controlBusy.set(false); complete(503, """{"error":"control_failed"}""") }
        }
        @JavascriptInterface fun layout(requestId: String, revision: String, device: String, payload: String) =
            layoutV2(requestId, revision, device, payload, false)
        @JavascriptInterface fun layoutV2(requestId: String, revision: String, device: String, payload: String, applied: Boolean) {
            if (!requestId.matches(Regex("[a-z0-9_]{1,48}")) ||
                !revision.matches(Regex("-1|[0-9]{1,12}")) ||
                (device.isNotEmpty() && !device.matches(Regex("dev-[0-9a-f]{8}"))) ||
                payload.toByteArray(Charsets.UTF_8).size > MAX_LAYOUT_RESPONSE) return
            val current = if (pageReady) connection else null
            val activeOrigin = current?.routes?.active?.url
            fun complete(code: Int, response: String) = runOnUiThread {
                if (pageReady && connection === current && !isFinishing && !isDestroyed) {
                    web.evaluateJavascript("window.deskpanelControlResponse && window.deskpanelControlResponse(${JSONObject.quote(requestId)},$code,${JSONObject.quote(response)})", null)
                }
            }
            if (current == null) { complete(401, """{"error":"not_paired"}"""); return }
            if (activeOrigin == null) { complete(503, """{"error":"route_unavailable"}"""); return }
            if (!layoutBusy.compareAndSet(false,true)) { complete(429, """{"error":"busy"}"""); return }
            try {
                layoutWorker.execute {
                    try {
                        if (connection !== current || current.routes.active?.url != activeOrigin) { complete(401, """{"error":"connection_changed"}"""); return@execute }
                        val url=activeOrigin.newBuilder().addPathSegments("api/v1/layout")
                            .addQueryParameter("rev",revision).addQueryParameter("device",device).addQueryParameter("ack",if (applied && payload.isEmpty()) "1" else "0").build()
                        val builder=Request.Builder().url(url).header("Authorization","Bearer ${current.token}")
                            .header("Cache-Control","no-store").header("Connection","close")
                        if (payload.isNotEmpty()) builder.post(payload.toRequestBody("application/json".toMediaType()))
                        http.newCall(builder.build()).execute().use { res ->
                            if (connection !== current) complete(401, """{"error":"connection_changed"}""")
                            else if (res.code in 300..399) complete(502, """{"error":"redirect_blocked"}""")
                            else complete(res.code,readLimited(res.body,MAX_LAYOUT_RESPONSE).toString(Charsets.UTF_8))
                        }
                    } catch (_: Exception) { complete(503, """{"error":"layout_failed"}""") }
                    finally { layoutBusy.set(false) }
                }
            } catch (_: java.util.concurrent.RejectedExecutionException) { layoutBusy.set(false); complete(503, """{"error":"layout_failed"}""") }
        }
        @JavascriptInterface fun appIcon(requestId: String, action: String, digest: String) {
            if (!requestId.matches(Regex("[a-z0-9_]{1,48}")) ||
                !action.matches(Regex("custom_[0-9a-f]{16}")) ||
                !digest.matches(Regex("[0-9a-f]{64}"))) return
            val current=if (pageReady) connection else null
            val activeOrigin = current?.routes?.active?.url
            fun complete(code: Int, response: String) = runOnUiThread {
                if (pageReady && connection === current && !isFinishing && !isDestroyed) {
                    web.evaluateJavascript("window.deskpanelControlResponse && window.deskpanelControlResponse(${JSONObject.quote(requestId)},$code,${JSONObject.quote(response)})",null)
                }
            }
            if (current==null) { complete(401,"""{"error":"not_paired"}""");return }
            if (activeOrigin == null) { complete(503, """{"error":"route_unavailable"}"""); return }
            if (!iconBusy.compareAndSet(false,true)) { complete(429,"""{"error":"busy"}""");return }
            try {
                iconWorker.execute {
                    try {
                        if (connection!==current || current.routes.active?.url != activeOrigin) { complete(401,"""{"error":"connection_changed"}""");return@execute }
                        val url=activeOrigin.newBuilder().addPathSegments("api/v1/icon").addQueryParameter("id",action).addQueryParameter("digest",digest).build()
                        val request=Request.Builder().url(url).header("Authorization","Bearer ${current.token}").header("Cache-Control","no-store").header("Connection","close").build()
                        http.newCall(request).execute().use { res ->
                            if (connection!==current) complete(401,"""{"error":"connection_changed"}""")
                            else if (res.code in 300..399) complete(502,"""{"error":"redirect_blocked"}""")
                            else complete(res.code,readLimited(res.body).toString(Charsets.UTF_8))
                        }
                    } catch (_: Exception) { complete(503,"""{"error":"icon_failed"}""") }
                    finally { iconBusy.set(false) }
                }
            } catch (_: java.util.concurrent.RejectedExecutionException) { iconBusy.set(false);complete(503,"""{"error":"icon_failed"}""") }
        }
        @JavascriptInterface fun configureWeather() = runOnUiThread {
            if (!isFinishing && !isDestroyed) weather.configure()
        }
        private fun publishUpdateVersion(current: String, latest: String?) {
            if (!isFinishing && !isDestroyed) web.evaluateJavascript(
                "window.deskpanelUpdateVersion && window.deskpanelUpdateVersion(${JSONObject.quote(current)},${JSONObject.quote(latest.orEmpty())})", null)
        }
        @JavascriptInterface fun checkUpdateVersion() = runOnUiThread {
            if (!isFinishing && !isDestroyed) updater.peek(::publishUpdateVersion)
        }
        @JavascriptInterface fun checkUpdate() = runOnUiThread {
            if (!isFinishing && !isDestroyed) updater.check(::publishUpdateVersion)
        }
        // Opaque local cache ID only; credentials never enter the WebView.
        @JavascriptInterface fun profileCacheId(): String = currentProfileId.ifEmpty { "unpaired" }
        @JavascriptInterface fun configure() = runOnUiThread {
            if (!isFinishing && !isDestroyed && pageReady) showProfiles()
        }
        @JavascriptInterface fun unpair() = runOnUiThread {
            if (isFinishing || isDestroyed || !pageReady) return@runOnUiThread
            val current = connection ?: return@runOnUiThread
            AlertDialog.Builder(this@MainActivity)
                .setTitle("현재 PC 연결 삭제")
                .setMessage("${synchronized(profileLock) { profiles.active()?.name } ?: current.profile.name}의 앱 연결 정보만 삭제합니다. 다른 PC와 PC에 저장된 버튼 설정은 유지됩니다. 이 PC에 다시 연결하려면 페어링이 필요합니다.")
                .setNegativeButton("취소", null)
                .setPositiveButton("삭제") { _, _ ->
                    synchronized(profileLock) {
                        if (connection === current && profiles.remove(current.profile.id)) {
                            reloadConnection(profiles.active())
                        } else storageError()
                    }
                }.show()
        }
    }

    private fun storageError() {
        AlertDialog.Builder(this).setMessage("PC 연결 정보 저장 실패").setPositiveButton("확인", null).show()
    }

    // Reload the trusted asset so old requests, timers, foreground, and button UI
    // cannot be reused by the new profile. Native bridges reject requests until ready.
    private fun reloadConnection(profile: PcProfile?) {
        pageReady = false
        invalidatePointer()
        connection = profile?.let { Connection(it) }
        reloadMode = if (profile == null) "sim" else "live"
        web.stopLoading()
        web.loadUrl(APP_URL)
    }

    private fun showProfiles() {
        val list = synchronized(profileLock) { profiles.all() }
        val current = currentProfileId
        val labels = list.map { (if (it.id == current) "✓  " else "") + it.name + "\n" + it.origin.host + ":" + it.origin.port }
        val dialog = AlertDialog.Builder(this).setTitle("PC 연결 프로필")
            .setAdapter(android.widget.ArrayAdapter(this, R.layout.dp_profile_row, labels)) { _, which ->
                val selected = list[which]
                if (selected.id == current) { connection?.routes?.invalidate(); invalidatePointer(); updatePage("live") }
                else synchronized(profileLock) {
                    if (profiles.select(selected.id)) reloadConnection(profiles.active()) else storageError()
                }
            }
            .setPositiveButton("새 PC 등록") { _, _ -> showSetup() }
            .setNegativeButton("닫기", null)
        if (current.isNotEmpty()) dialog.setNeutralButton("프로필 관리") { _, _ ->
            val selected = list.firstOrNull { it.id == current } ?: return@setNeutralButton
            AlertDialog.Builder(this).setTitle(selected.name)
                .setAdapter(android.widget.ArrayAdapter(this, R.layout.dp_profile_row, arrayOf("연결 주소 갱신 (재페어링 없음)", "이름 변경"))) { _, which ->
                    if (which == 0) showRefreshAddress()
                    else {
                        val input = EditText(this).apply { setSingleLine(true); setText(selected.name); selectAll() }
                        AlertDialog.Builder(this).setTitle("PC 이름 변경").setView(input)
                            .setNegativeButton("취소", null)
                            .setPositiveButton("저장") { _, _ ->
                                val name = input.text.toString().trim().take(64)
                                if (name.isNotBlank()) synchronized(profileLock) {
                                    if (profiles.rename(current, name)) updatePage()
                                    else storageError()
                                }
                            }.show()
                    }
                }.setNegativeButton("닫기", null).show()
        }
        dialog.show()
    }

    private fun showRefreshAddress() {
        val current = connection ?: return
        val activeOrigin = synchronized(profileLock) { profiles.active()?.origin } ?: current.origin
        val input = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine(true); setText(activeOrigin.toString()); selectAll()
        }
        val dialog = AlertDialog.Builder(this).setTitle("기존 PC 연결 주소 갱신")
            .setMessage("현재 PC에 표시된 USB / Wi-Fi / Tailscale 주소를 입력하세요. 기존 페어링 키와 버튼 설정으로 동일 PC인지 확인합니다.")
            .setView(input).setNegativeButton("취소", null).setPositiveButton("확인", null).create()
        dialog.show()
        val button = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
        button.setOnClickListener {
            val address = try {
                val pair = PairingAddress.parse(input.text.toString())
                require(pair.code == null) { "페어링 코드 없이 PC 주소만 입력하세요." }
                require(ConnectionRoutes.kindOf(pair.origin.host) != "other" || pair.origin == activeOrigin) { "PC에 표시된 로컬 또는 Tailscale IP 주소를 입력하세요." }
                pair.origin
            } catch (e: IllegalArgumentException) { input.error = e.message; return@setOnClickListener }
            button.isEnabled = false
            // Isolate tentative checks from the live route manager. No bearer is sent to the
            // newly entered address until it proves possession of the existing paired secret.
            worker.execute {
                val verifier = ConnectionRoutes(activeOrigin, current.token, current.routes.serialized(), true)
                val route = verifier.prove(PcRoute(address, ConnectionRoutes.kindOf(address.host)), http,
                    android.os.SystemClock.elapsedRealtime(), 3000, allowLegacy = false)
                runOnUiThread {
                    if (!dialog.isShowing || isFinishing || isDestroyed || connection !== current) return@runOnUiThread
                    button.isEnabled = true
                    if (route == null) {
                        input.error = if (verifier.lastProofError == "route_unverified") "이 주소에서 기존 PC 인증을 확인할 수 없습니다." else "PC 주소와 네트워크 연결을 확인하세요."
                    } else synchronized(profileLock) {
                        verifier.accept(route)
                        if (profiles.saveRoutes(current.profile.id, verifier.serialized(), route.url)) {
                            dialog.dismiss(); reloadConnection(profiles.active())
                        } else storageError()
                    }
                }
            }
        }
    }

    private fun networkChanged() {
        connection?.routes?.invalidate()
        invalidatePointer()
        runOnUiThread { if (resumed && !isDestroyed) routeListener.start() }
        requestKick()
    }

    private fun requestKick() = runOnUiThread {
        if (pageReady && !isFinishing && !isDestroyed)
            web.evaluateJavascript("window.deskpanel && window.deskpanel.kick()", null)
    }

    private fun updatePage(mode: String = "") {
        if (!pageReady || isFinishing || isDestroyed) return
        val profile = synchronized(profileLock) { profiles.active() }
        val origin = JSONObject.quote((connection?.routes?.active?.url ?: profile?.origin)?.toString().orEmpty())
        val name = JSONObject.quote(profile?.name.orEmpty())
        web.evaluateJavascript("window.deskpanelNativeConnection && window.deskpanelNativeConnection($origin, ${JSONObject.quote(mode)}, $name)", null)
    }

    private fun pairingLink(intent: Intent?): String? {
        if (intent?.action != Intent.ACTION_VIEW || intent.data?.scheme != "deskpanel") return null
        val raw = intent.dataString ?: return null
        val pair = runCatching { PairingAddress.parse(raw) }.getOrNull() ?: return null
        val code = pair.code ?: return null
        return "${pair.origin}#pair=$code"
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val link = pairingLink(intent) ?: return
        if (pageReady) showSetup(link) else pendingPairLink = link
    }

    private fun showSetup(prefill: String? = null, scan: Boolean = false) {
        if (setupDialog?.isShowing == true) {
            if (prefill != null && setupDialog?.getButton(AlertDialog.BUTTON_POSITIVE)?.isEnabled == true) {
                setupAddress?.setText(prefill)
                setupCode?.setText("")
                if (scan) setupDialog?.getButton(AlertDialog.BUTTON_POSITIVE)?.performClick()
                else setupStatus?.text = "QR에서 받은 PC 주소입니다. 확인 후 연결하세요."
            }
            return
        }
        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val p = (20 * resources.displayMetrics.density).toInt()
            setPadding(p, 0, p, 0)
        }
        val address = EditText(this).apply {
            hint = "192.168.0.10:8765 또는 QR URL"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine(true)
            setText(prefill.orEmpty())
        }
        val code = EditText(this).apply {
            hint = "페어링 코드 8자리 (QR URL이면 생략)"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            setSingleLine(true)
        }
        val status = TextView(this).apply {
            text = if (prefill != null) "QR에서 받은 PC 주소입니다. 확인 후 연결하세요." else "USB 테더링 또는 Wi-Fi/Tailscale 연결 후 PC QR을 스캔하세요. 페어링 후 연결 경로를 자동 선택합니다."
        }
        val scanner = Button(this).apply {
            text = "QR 스캔"
            setOnClickListener {
                try {
                    IntentIntegrator(this@MainActivity)
                        .setDesiredBarcodeFormats(IntentIntegrator.QR_CODE)
                        .setPrompt("PC 트레이의 DeskPanel QR을 스캔하세요")
                        .setBeepEnabled(false)
                        .setOrientationLocked(true)
                        .initiateScan()
                } catch (_: RuntimeException) {
                    status.text = "카메라를 열 수 없습니다. 주소와 코드를 직접 입력하세요."
                }
            }
        }
        container.addView(status)
        container.addView(scanner)
        container.addView(address)
        container.addView(code)
        val dialog = AlertDialog.Builder(this).setTitle("PC 연결 설정")
            .setView(android.widget.ScrollView(this).apply { addView(container) }).setNegativeButton("취소", null).setPositiveButton("연결", null).create()
        setupDialog = dialog
        setupAddress = address
        setupCode = code
        setupStatus = status
        dialog.setOnDismissListener {
            setupDialog = null
            setupAddress = null
            setupCode = null
            setupStatus = null
            immersive()
        }
        dialog.show()
        dialog.window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN)
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
            val pair = try { PairingAddress.parse(address.text.toString(), code.text.toString()) }
            catch (e: IllegalArgumentException) {
                status.text = e.message ?: "주소를 확인하세요."
                return@setOnClickListener
            }
            val pairCode = pair.code
            if (pairCode == null) {
                val existing = synchronized(profileLock) { profiles.all().filter { it.origin == pair.origin } }
                if (existing.size == 1) {
                    synchronized(profileLock) {
                        if (profiles.select(existing[0].id)) { dialog.dismiss(); reloadConnection(profiles.active()) }
                        else status.text = "연결 정보 저장 실패"
                    }
                } else status.text = "새 PC는 일회용 페어링 코드가 필요합니다. 등록된 PC는 프로필에서 선택하세요."
                return@setOnClickListener
            }
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).isEnabled = false
            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).isEnabled = false
            dialog.setCancelable(false)
            scanner.isEnabled = false
            status.text = "페어링 중…"
            worker.execute {
                val result = runCatching { pairWithPc(pair.origin, pairCode) }
                runOnUiThread {
                    if (isFinishing || isDestroyed || !dialog.isShowing) return@runOnUiThread
                    result.onSuccess { token ->
                        synchronized(profileLock) {
                            if (profiles.add(pair.origin, token)) {
                                dialog.dismiss()
                                reloadConnection(profiles.active())
                            } else status.text = "토큰 저장 실패. PC에서 새 코드를 발급하세요."
                        }
                    }.onFailure { e ->
                        // Never display exception URLs or credentials.
                        status.text = if (e is PairRejected) e.message else "연결 실패 · PC 실행, 주소, 방화벽, USB 테더링/Wi-Fi/Tailscale을 확인하세요."
                    }
                    if (dialog.isShowing) {
                        dialog.getButton(AlertDialog.BUTTON_POSITIVE).isEnabled = true
                        dialog.getButton(AlertDialog.BUTTON_NEGATIVE).isEnabled = true
                        dialog.setCancelable(true)
                        scanner.isEnabled = true
                    }
                }
            }
        }
        if (scan) dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick()
    }

    private class PairRejected(message: String) : IOException(message)

    private fun pairWithPc(origin: HttpUrl, code: String): String {
        val payload = JSONObject().put("code", code).put("device_name", modelName).toString()
        val req = Request.Builder().url(origin.newBuilder().addPathSegments("api/v1/pair").build())
            .post(payload.toRequestBody("application/json".toMediaType())).header("Cache-Control", "no-store").build()
        http.newCall(req).execute().use { res ->
            if (!res.isSuccessful) throw PairRejected(if (res.code == 403) "코드가 만료됐거나 이미 사용되었습니다. 새 QR을 발급하세요." else "페어링 실패 (HTTP ${res.code})")
            val token = JSONObject(readLimited(res.body).toString(Charsets.UTF_8)).optString("token")
            if (!token.matches(Regex("[A-Za-z0-9_-]{20,256}"))) throw PairRejected("PC 토큰 응답이 올바르지 않습니다.")
            return token
        }
    }

    private fun metrics(): WebResourceResponse {
        val current = (if (pageReady) connection else null) ?: return reply(401, """{"error":"not_paired"}""")
        val routes = current.routes
        val started = android.os.SystemClock.elapsedRealtime()
        fun now() = android.os.SystemClock.elapsedRealtime()
        fun remaining() = 5000L - (now() - started)
        var error = "route_unreachable"
        var proofSucceeded = routes.active != null
        var recovered = ""
        val excluded = mutableSetOf<HttpUrl>()
        // Try one higher-priority route every five seconds, while retaining a live fallback.
        // No discovery probe carries the bearer. Existing active connections are periodically
        // re-verified and network changes drop the selection immediately.
        fun probe(c: PcRoute): PcRoute? {
            if (remaining() < 350 || connection !== current) return null
            val result = routes.prove(c, http, now(), minOf(1000L, remaining()))
            if (result != null) proofSucceeded = true
            else if (!proofSucceeded && routes.lastProofError == "route_unverified") error = "route_unverified"
            if (result != null && routes.verified && connection === current) {
                synchronized(profileLock) {
                    if (connection === current) profiles.saveRoutes(current.profile.id, routes.serialized())
                }
            }
            return result
        }
        fun sample(route: PcRoute, timeout: Long): WebResourceResponse? {
            if (remaining() < 100 || connection !== current) return null
            val req = Request.Builder().url(route.url.newBuilder().addPathSegments("api/v1/metrics").build())
                .header("X-DeskPanel-Model", modelHeader)
                .header("Authorization", "Bearer ${current.token}")
                .header("Cache-Control", "no-store").header("Connection", "close").build()
            try {
                val call = http.newCall(req)
                call.timeout().timeout(minOf(timeout, remaining()), TimeUnit.MILLISECONDS)
                call.execute().use { res ->
                    if (res.code in 300..399) return null
                    val bytes = readLimited(res.body)
                    if (connection !== current) return null
                    if (res.code == 200) {
                        val data = JSONObject(bytes.toString(Charsets.UTF_8))
                        if (data.optInt("v") != 1 || !data.has("session_id") || !data.has("seq")) return null
                        val prior = routes.active
                        if (prior?.url != route.url || prior?.kind != route.kind)
                            android.util.Log.i("DeskPanelNet", "LIVE ${route.kind.uppercase()} PC ${route.url.host}:${route.url.port}")
                        routes.accept(route)
                        if (prior?.url != route.url && connection === current) invalidatePointer()
                        if (routes.verified && prior?.url != route.url) {
                            synchronized(profileLock) {
                                if (connection === current) profiles.saveRoutes(current.profile.id, routes.serialized(), route.url)
                            }
                            runOnUiThread { if (connection === current) updatePage() }
                        }
                        val headers = mutableMapOf("Cache-Control" to "no-store", "X-DeskPanel-Transport" to route.kind)
                        if (recovered.isNotEmpty()) headers["X-DeskPanel-Recovered"] = recovered
                        return WebResourceResponse("application/json", "UTF-8", 200, "PC response", headers, ByteArrayInputStream(bytes))
                    }
                    // Don't resend credentials to another host after revocation; only a fresh
                    // successful cryptographic proof can select an alternate.
                    if (res.code == 401) error = "unauthorized"
                    else error = "pc_io"
                }
            } catch (e: Exception) { error = MetricsFailure.code(e); recovered = error }
            if (routes.active?.url == route.url && connection === current) invalidatePointer()
            routes.failed(route)
            return null
        }
        val active = routes.active
        if (active != null) {
            val better = routes.choices(now(), setOf(active.url), true).firstOrNull()
            if (better != null) {
                val confirmed = probe(better)
                excluded.add(better.url)
                if (confirmed != null && confirmed.priority < active.priority)
                    sample(confirmed, 900)?.let { return it }
            }
            val confirmed = if (now() - active.checked >= 30000) probe(active) else active
            if (confirmed != null) {
                sample(confirmed, 1800)?.let { return it }
                // Preserve the prior quick GET-only recovery behavior.
                if (remaining() > 1100 && recovered.isNotEmpty() && MetricsFailure.retryable(recovered))
                    sample(confirmed, 1000)?.let { return it }
            }
            if (routes.active?.url == active.url && connection === current) invalidatePointer()
            routes.failed(active)
            excluded.add(active.url)
        }
        for (candidate in routes.choices(now(), excluded, false).take(4)) {
            if (remaining() < 400) break
            val confirmed = probe(candidate) ?: continue
            sample(confirmed, 1000)?.let { return it }
        }
        // Only authenticated route proofs authorize switching; POST is never replayed.
        return reply(if (error == "unauthorized") 401 else if (error == "pc_timeout") 504 else 503,
            """{"error":"$error"}""")
    }

    private fun readLimited(body: ResponseBody?, limit: Long = MAX_RESPONSE): ByteArray {
        if (body == null) throw InvalidMetricsResponse("Missing response")
        val source = body.source()
        val buffer = Buffer()
        while (true) {
            val n = source.read(buffer, minOf(8192L, limit + 1 - buffer.size))
            if (n == -1L) return buffer.readByteArray()
            if (buffer.size > limit) throw InvalidMetricsResponse("Response too large")
        }
    }

    private fun reply(code: Int, json: String) = WebResourceResponse(
        "application/json", "UTF-8", code, "DeskPanel response",
        mapOf("Cache-Control" to "no-store"), ByteArrayInputStream(json.toByteArray(Charsets.UTF_8))
    )

    @Deprecated("Legacy platform callback used for API 26 compatibility")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        val scanned = IntentIntegrator.parseActivityResult(requestCode, resultCode, data)
        if (scanned != null) {
            val value = scanned.contents
            if (value != null) {
                val valid = runCatching { PairingAddress.parse(value) }.getOrNull()
                if (valid?.code != null && (value.startsWith("http://") || value.startsWith("https://") || value.startsWith("deskpanel://"))) {
                    showSetup("${valid.origin}#pair=${valid.code}", scan = true)
                } else {
                    setupStatus?.text = "DeskPanel 일회용 페어링 QR을 스캔하세요."
                }
            }
            immersive()
            return
        }
        if (requestCode == AppUpdater.REQUEST_INSTALL_PERMISSION) {
            updater.onInstallPermissionResult()
            return
        }
        if (requestCode == PICK_GIF) {
            val uri = data?.data?.takeIf { it.scheme == "content" }
            picker?.onReceiveValue(if (resultCode == RESULT_OK && uri != null) arrayOf(uri) else null)
            picker = null
            immersive()
        }
    }

    @Suppress("DEPRECATION")
    private fun immersive() {
        // getDecorView installs the decor if it has not been created yet.
        val decor = window.decorView
        if (Build.VERSION.SDK_INT >= 30) {
            window.setDecorFitsSystemWindows(false)
            // The view controller may be null until attachment; onWindowFocusChanged retries.
            decor.windowInsetsController?.apply {
                systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                hide(WindowInsets.Type.systemBars())
            }
        } else {
            decor.systemUiVisibility = (
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or View.SYSTEM_UI_FLAG_FULLSCREEN or
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or
                View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_LAYOUT_STABLE)
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == WeatherController.REQUEST_LOCATION && weatherDelegate.isInitialized()) weather.onPermissionResult()
    }

    override fun onResume() {
        super.onResume()
        resumed = true
        startBattery()
        publishBattery()
        connection?.routes?.invalidate()
        routeListener.start()
        if (pageReady) weather.start()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        immersive()
        if (::web.isInitialized) web.onResume()
        requestKick()
    }
    override fun onPause() {
        resumed = false
        invalidatePointer()
        stopBattery()
        routeListener.stop()
        if (weatherDelegate.isInitialized()) weather.stop()
        if (::web.isInitialized) web.onPause()
        super.onPause()
    }
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) immersive()
    }
    @Deprecated("Legacy platform callback used for API 26 compatibility")
    override fun onBackPressed() {
        if (!pageReady) { super.onBackPressed(); return }
        web.evaluateJavascript("(function(){if(window.deskpanel.cancelPowerConfirmation && window.deskpanel.cancelPowerConfirmation())return true;if(window.deskpanel.state().drawerOpen){window.deskpanel.closeDrawer();return true;}return false;})()") {
            if (it != "true") finish()
        }
    }
    override fun onDestroy() {
        pageReady = false
        stopBattery()
        routeListener.stop()
        if (weatherDelegate.isInitialized()) weather.close()
        if (updaterDelegate.isInitialized()) updater.close()
        if (callbackRegistered) connectivity.unregisterNetworkCallback(networkCallback)
        picker?.onReceiveValue(null)
        picker = null
        http.dispatcher.cancelAll()
        invalidatePointer()
        pointerWorker.shutdownNow()
        worker.shutdownNow()
        layoutWorker.shutdownNow()
        iconWorker.shutdownNow()
        setupDialog?.dismiss()
        if (::web.isInitialized) {
            web.removeJavascriptInterface("DeskPanelNative")
            web.stopLoading()
            web.destroy()
        }
        super.onDestroy()
    }

    companion object {
        private const val APP_HOST = "appassets.androidplatform.net"
        private const val APP_URL = "https://appassets.androidplatform.net/assets/index.html"
        private const val PICK_GIF = 701
        private const val MAX_RESPONSE = 131072L
        private const val MAX_LAYOUT_RESPONSE = 524288L
    }
}
