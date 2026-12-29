package com.mojjong.deskpanel

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.TimeUnit
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

internal data class PcRoute(val url: HttpUrl, val kind: String, val checked: Long = 0) {
    val priority get() = when (kind) { "usb" -> 0; "lan" -> 1; "tailscale" -> 2; else -> 3 }
}

/** The original paired address is the only legacy endpoint. Every alternate must prove possession
 * of the paired secret before any bearer is sent. All requests remain on the OS routing table. */
internal class ConnectionRoutes(val origin: HttpUrl, token: String, saved: String = "", alreadyVerified: Boolean = false) {
    private val key = MessageDigest.getInstance("SHA-256").digest(token.toByteArray(Charsets.UTF_8))
    private val random = SecureRandom()
    private val candidates = linkedMapOf<HttpUrl, PcRoute>()
    private val attempted = mutableMapOf<HttpUrl, Long>()
    private val trusted = mutableSetOf<HttpUrl>()
    private val freshHints = mutableSetOf<HttpUrl>()
    @Volatile var lastProofError = "route_unreachable"
        private set
    @Volatile var active: PcRoute? = null
        private set
    @Volatile var verified = alreadyVerified
        private set

    init {
        candidates[origin] = PcRoute(origin, kindOf(origin.host))
        runCatching {
            val array = JSONArray(saved)
            for (i in 0 until minOf(array.length(), 12)) {
                val item = array.getJSONObject(i)
                learn(item.getString("ip"), item.getInt("port"), item.getString("kind"))
                "http://${item.getString("ip")}:${item.getInt("port")}/".toHttpUrlOrNull()?.let { if (it in candidates) trusted.add(it) }
            }
        }
        freshHints.clear() // persisted addresses are not fresh network announcements
    }

    companion object {
        fun kindOf(ip: String): String {
            val p = ip.split('.').mapNotNull { it.toIntOrNull() }
            if (p.size != 4 || p.any { it !in 0..255 } || p.joinToString(".") != ip) return "other"
            return when {
                p[0] == 100 && p[1] in 64..127 -> "tailscale"
                p[0] == 10 || (p[0] == 192 && p[1] == 168) || (p[0] == 172 && p[1] in 16..31) -> "lan"
                else -> "other"
            }
        }
        private fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it.toInt() and 255) }
        fun signature(key: ByteArray, value: String): String {
            val mac = Mac.getInstance("HmacSHA256")
            mac.init(SecretKeySpec(key, "HmacSHA256"))
            return hex(mac.doFinal(value.toByteArray(Charsets.UTF_8)))
        }
    }

    // Bounded candidate pool. A newly discovered address can always displace a stale one.
    private fun roomFor(url: HttpUrl) {
        if (url in candidates || candidates.size < 24) return
        val victim = candidates.values.filter { it.url != origin && it.url != active?.url }
            .minWithOrNull(compareBy<PcRoute> { it.url in trusted }.thenBy { it.checked }.thenBy { attempted[it.url] ?: Long.MIN_VALUE })
        victim?.let { candidates.remove(it.url); attempted.remove(it.url); trusted.remove(it.url); freshHints.remove(it.url) }
    }

    @Synchronized fun learn(ip: String, port: Int, kind: String = kindOf(ip)): Boolean {
        if (origin.scheme != "http" || kindOf(ip) == "other" || port !in 1..65535 || kind !in listOf("usb", "lan", "tailscale", "other")) return false
        val url = "http://$ip:$port/".toHttpUrlOrNull() ?: return false
        // UDP is only an address hint; a fresh HMAC proof is mandatory before sending a bearer.
        if (url in candidates) return false
        roomFor(url)
        candidates[url] = PcRoute(url, kind)
        freshHints.add(url)
        return true
    }

    @Synchronized fun serialized(): String = JSONArray().apply {
        candidates.values.filter { it.url in trusted && kindOf(it.url.host) != "other" }
            .sortedWith(compareByDescending<PcRoute> { it.url == active?.url }.thenBy { it.priority }.thenByDescending { it.checked })
            .take(12).forEach {
                put(JSONObject().put("ip", it.url.host).put("port", it.url.port).put("kind", it.kind))
            }
    }.toString()

    @Synchronized fun choices(now: Long, exclude: Set<HttpUrl>, upgrade: Boolean): List<PcRoute> {
        val current = active
        val eligible = candidates.values.filter {
            it.url !in exclude && (!upgrade || now - (attempted[it.url] ?: -100000) >= 5000) &&
                (!upgrade || current == null || it.priority < current.priority ||
                    (it.checked == 0L && current.priority > 0 && it.url != current.url))
        }
        // Offline: rotate through the entire pool instead of retrying the four oldest USB/LAN
        // addresses forever. Fresh discovery hints get one early, authenticated attempt.
        return if (upgrade) eligible.sortedWith(compareBy<PcRoute> { it.priority }.thenBy { attempted[it.url] ?: Long.MIN_VALUE }.thenByDescending { it.checked })
        else eligible.sortedWith(compareByDescending<PcRoute> { it.url in freshHints }
            .thenBy { attempted[it.url] ?: Long.MIN_VALUE }.thenBy { it.priority }.thenByDescending { it.checked })
    }

    @Synchronized fun markAttempt(url: HttpUrl, now: Long) { attempted[url] = now; freshHints.remove(url) }
    @Synchronized fun invalidate() {
        active = null
        attempted.clear()
    }
    @Synchronized fun accept(route: PcRoute) { active = route; roomFor(route.url); candidates[route.url] = route }
    @Synchronized fun failed(route: PcRoute) { if (active?.url == route.url) active = null }

    // A 404 on the original endpoint is the only old-agent fallback, and only until the first
    // successful beta.27 proof. A revoked or wrong-device route never receives the bearer.
    fun prove(candidate: PcRoute, http: OkHttpClient, now: Long, timeout: Long, allowLegacy: Boolean = true): PcRoute? {
        markAttempt(candidate.url, now)
        lastProofError = "route_unreachable"
        val nonce = hex(ByteArray(16).also(random::nextBytes))
        val proof = signature(key, "deskpanel-route-request:$nonce")
        val req = Request.Builder().url(candidate.url.newBuilder().addPathSegments("api/v1/route")
            .addQueryParameter("nonce", nonce).addQueryParameter("proof", proof).build())
            .header("Connection", "close").header("Cache-Control", "no-store").build()
        return runCatching {
            val call = http.newCall(req)
            call.timeout().timeout(timeout, TimeUnit.MILLISECONDS)
            call.execute().use { res ->
                if (res.code == 404 && allowLegacy && candidate.url == origin && !verified)
                    return PcRoute(origin, kindOf(origin.host), now)
                if (res.code != 200) { if (res.code == 401) lastProofError = "route_unverified"; return null }
                lastProofError = "route_unverified"
                val source = res.body?.source() ?: return null
                if (source.request(16385)) return null
                val json = JSONObject(source.readUtf8())
                val payload = json.getString("payload")
                val expected = signature(key, "deskpanel-route-response:$payload")
                if (!MessageDigest.isEqual(expected.toByteArray(), json.getString("mac").toByteArray())) return null
                val data = JSONObject(payload)
                if (data.getString("nonce") != nonce || (data.getString("ip") != candidate.url.host && !(candidate.url == origin && kindOf(origin.host) == "other" && origin.host.any { it.isLetter() })) ||
                    data.getInt("port") != candidate.url.port) return null
                val kind = data.getString("kind")
                if (kind !in listOf("usb","lan","tailscale","other")) return null
                val routes = data.optJSONArray("routes") ?: JSONArray()
                synchronized(this) {
                    verified = true
                    // A signed inventory identifies the current addresses; keep old candidates
                    // only as low-cost untrusted fallbacks, never as persisted current routes.
                    val vpnFallbacks = candidates.values.filter { it.url in trusted && it.kind == "tailscale" }.sortedByDescending { it.checked }.take(2)
                    trusted.clear()
                    vpnFallbacks.forEach { trusted.add(it.url) }
                    for (i in 0 until minOf(routes.length(), 12)) {
                        val row = routes.optJSONObject(i) ?: continue
                        val ip = row.optString("ip")
                        val type = row.optString("kind")
                        if (origin.scheme != "http" || kindOf(ip) == "other" || type !in listOf("usb","lan","tailscale")) continue
                        val url = "http://$ip:${candidate.url.port}/".toHttpUrlOrNull() ?: continue
                        roomFor(url)
                        val previous = candidates[url]
                        candidates[url] = PcRoute(url, type, previous?.checked ?: 0)
                        trusted.add(url)
                    }
                    val route = PcRoute(candidate.url, kind, now)
                    roomFor(route.url)
                    candidates[route.url] = route
                    trusted.add(route.url)
                    lastProofError = ""
                    route
                }
            }
        }.getOrNull()
    }
}

/** Listen only while the app is visible. UDP is an untrusted address hint, not authentication. */
internal class RouteListener(private val onHint: (String, Int) -> Unit) {
    @Volatile private var socket: DatagramSocket? = null
    @Synchronized fun start() {
        if (socket != null) return
        val listener = runCatching {
            DatagramSocket(null).apply { reuseAddress = true; bind(InetSocketAddress(8766)) }
        }.getOrNull() ?: return
        socket = listener
        Thread {
            val data = ByteArray(256)
            while (!listener.isClosed) {
                try {
                    val packet = DatagramPacket(data, data.size)
                    listener.receive(packet)
                    val ip = packet.address.hostAddress ?: continue
                    if (ConnectionRoutes.kindOf(ip) == "other") continue
                    val obj = JSONObject(String(packet.data, 0, packet.length, Charsets.UTF_8))
                    val port = obj.optInt("port")
                    if (obj.optInt("deskpanel") == 1 && port in 1..65535) onHint(ip, port)
                } catch (_: Exception) { if (listener.isClosed) break }
            }
        }.apply { isDaemon = true; name = "DeskPanel-discovery"; start() }
    }
    @Synchronized fun stop() { socket?.close(); socket = null }
}
