package com.mojjong.deskpanel

import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import kotlin.concurrent.thread

class PointerTransportTest {
    private fun line(input: InputStream): String {
        val out = ByteArrayOutputStream()
        while (true) {
            val b = input.read()
            if (b < 0) error("premature EOF")
            if (b == 10) return out.toString("UTF-8").trimEnd('\r')
            out.write(b)
            check(out.size() <= 8192)
        }
    }

    @Test fun closedHttp10SocketIsNotReusedForTheNextPointerPacket() {
        // Python BaseHTTPRequestHandler defaults to HTTP/1.0 with a closed
        // connection; legacy PC responses don't include an explicit close header.
        // Exercise the real request factory and exact OkHttp version, without
        // using an Android device or performing any actual pointer action.
        val operations = listOf("open", "clock", "move", "click", "move")
        val seen = mutableListOf<String>()
        val failure = AtomicReference<Throwable>()
        ServerSocket(0, 5, InetAddress.getByName("127.0.0.1")).use { server ->
            server.soTimeout = 4000
            val worker = thread(isDaemon = true) {
                try {
                    repeat(operations.size) {
                        server.accept().use { socket ->
                            socket.soTimeout = 3000
                            val input = socket.getInputStream().buffered()
                            assertEquals("POST /api/v1/control HTTP/1.1", line(input))
                            val headers = mutableMapOf<String,String>()
                            while (true) {
                                val h = line(input)
                                if (h.isEmpty()) break
                                headers[h.substringBefore(':').lowercase()] = h.substringAfter(':').trim()
                            }
                            assertEquals("close", headers["connection"]?.lowercase())
                            assertEquals("Bearer synthetic-test",headers["authorization"])
                            val n = checkNotNull(headers["content-length"]).toInt()
                            val body = input.readNBytes(n)
                            assertEquals(n,body.size)
                            seen.add(String(body, Charsets.UTF_8))
                            val result = """{"ok":true}""".toByteArray()
                            socket.getOutputStream().apply {
                                write("HTTP/1.0 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${result.size}\r\n\r\n".toByteArray())
                                write(result);flush()
                            }
                        }
                    }
                } catch (e:Throwable) { failure.set(e) }
            }
            val client = OkHttpClient.Builder().retryOnConnectionFailure(false)
                .followRedirects(false).followSslRedirects(false).callTimeout(3,TimeUnit.SECONDS).build()
            try {
                val origin="http://127.0.0.1:${server.localPort}/".toHttpUrl()
                for (operation in operations) {
                    val body="""{"pointer":"$operation"}"""
                    client.newCall(PointerTransport.request(origin,"synthetic-test",body)).execute().use { response ->
                        assertEquals(200,response.code)
                        assertEquals("""{"ok":true}""",response.body?.string())
                    }
                }
                worker.join(5000)
                failure.get()?.let { throw AssertionError("HTTP server failed",it) }
                assertFalse(worker.isAlive)
                assertEquals(operations.map { """{"pointer":"$it"}""" },seen)
                assertTrue(PointerTransport.handshake("open"))
                assertTrue(PointerTransport.handshake("clock"))
                assertFalse(PointerTransport.handshake("move"))
                assertFalse(PointerTransport.handshake("click"))
            } finally {
                client.dispatcher.executorService.shutdown()
                client.connectionPool.evictAll()
            }
        }
    }
}
