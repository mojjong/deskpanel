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
                "http://${item.getString("ip")}:${item.getInt("port")}/".toHttpUrlOrNull()?.let { trusted.add(it) }
            }
        }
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

    @Synchronized fun learn(ip: String, port: Int, kind: String = kindOf(ip)) {
        if (origin.scheme != "http" || kindOf(ip) == "other" || port !in 1..65535 || kind !in listOf("usb", "lan", "tailscale", "other")) return
        val url = "http://$ip:$port/".toHttpUrlOrNull() ?: return
        // Untrusted presence packets cannot overwrite a known route's classification.
        if (url !in candidates) {
            if (candidates.size >= 16) candidates.keys.firstOrNull { it != origin && it !in trusted && it != active?.url }?.let { candidates.remove(it); attempted.remove(it) }
            if (candidates.size < 16) candidates[url] = PcRoute(url, kind)
        }
    }

    @Synchronized fun serialized(): String = JSONArray().apply {
        candidates.values.filter { it.url in trusted && kindOf(it.url.host) != "other" }.take(12).forEach {
            put(JSONObject().put("ip", it.url.host).put("port", it.url.port).put("kind", it.kind))
        }
    }.toString()

    @Synchronized fun choices(now: Long, exclude: Set<HttpUrl>, upgrade: Boolean): List<PcRoute> {
        val current = active
        return candidates.values.filter {
            it.url !in exclude && (!upgrade || now - (attempted[it.url] ?: -100000) >= 5000) &&
                (!upgrade || current == null || it.priority < current.priority ||
                    // USB may initially look like a LAN beacon until the signed challenge.
                    (it.checked == 0L && current.priority > 0 && it.url != current.url))
        }.sortedWith(compareBy<PcRoute> { it.priority }.thenByDescending { it.checked > 0 })
    }

    @Synchronized fun markAttempt(url: HttpUrl, now: Long) { attempted[url] = now }
    @Synchronized fun invalidate() {
        active = null
        attempted.clear()
    }
    @Synchronized fun accept(route: PcRoute) { active = route; candidates[route.url] = route }
    @Synchronized fun failed(route: PcRoute) { if (active == route) active = null }

    // A 404 on the original endpoint is the only old-agent fallback, and only until the first
    // successful beta.27 proof. A revoked or wrong-device route never receives the bearer.
    fun prove(candidate: PcRoute, http: OkHttpClient, now: Long, timeout: Long): PcRoute? {
        markAttempt(candidate.url, now)
        val nonce = hex(ByteArray(16).also(random::nextBytes))
        val proof = signature(key, "deskpanel-route-request:$nonce")
        val req = Request.Builder().url(candidate.url.newBuilder().addPathSegments("api/v1/route")
            .addQueryParameter("nonce", nonce).addQueryParameter("proof", proof).build())
            .header("Connection", "close").header("Cache-Control", "no-store").build()
        return runCatching {
            val call = http.newCall(req)
            call.timeout().timeout(timeout, TimeUnit.MILLISECONDS)
            call.execute().use { res ->
                if (res.code == 404 && candidate.url == origin && !verified)
                    return PcRoute(origin, kindOf(origin.host), now)
                if (res.code != 200) return null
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
                    candidates.keys.filter { it != origin && it != candidate.url && it !in trusted }.forEach { candidates.remove(it); attempted.remove(it) }
                    for (i in 0 until minOf(routes.length(), 12)) {
                        val row = routes.optJSONObject(i) ?: continue
                        val ip = row.optString("ip")
                        val type = row.optString("kind")
                        if (origin.scheme != "http" || kindOf(ip) == "other" || type !in listOf("usb","lan","tailscale")) continue
                        val url = "http://$ip:${candidate.url.port}/".toHttpUrlOrNull() ?: continue
                        if (candidates.size < 16 || url in candidates) {
                            val previous = candidates[url]
                            candidates[url] = PcRoute(url, type, previous?.checked ?: 0)
                            trusted.add(url)
                        }
                    }
                    val route = PcRoute(candidate.url, kind, now)
                    candidates[route.url] = route
                    trusted.add(route.url)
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
