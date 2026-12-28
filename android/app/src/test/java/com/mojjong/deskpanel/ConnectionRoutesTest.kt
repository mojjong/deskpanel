package com.mojjong.deskpanel

import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.security.MessageDigest

class ConnectionRoutesTest {
    private val token = "test-paired-device-token"
    private val key = MessageDigest.getInstance("SHA-256").digest(token.toByteArray())
    private val vpn = "http://100.100.12.5:8765/".toHttpUrl()
    private val usb = "http://192.168.42.10:8765/".toHttpUrl()
    private val lan = "http://192.168.0.20:8765/".toHttpUrl()

    @Test fun proofAndPriority() {
        val routes = ConnectionRoutes(vpn, token)
        val client = OkHttpClient.Builder().addInterceptor { chain ->
            val req=chain.request()
            assertNull(req.header("Authorization"))
            val nonce=req.url.queryParameter("nonce")!!
            assertEquals(ConnectionRoutes.signature(key,"deskpanel-route-request:$nonce"),req.url.queryParameter("proof"))
            val kind=when(req.url.host) { usb.host -> "usb"; lan.host -> "lan"; else -> "tailscale" }
            val payload=JSONObject().put("nonce",nonce).put("ip",req.url.host).put("port",req.url.port)
                .put("kind",kind).put("routes",JSONArray().put(JSONObject().put("ip",usb.host).put("kind","usb"))
                    .put(JSONObject().put("ip",lan.host).put("kind","lan"))).toString()
            val body=JSONObject().put("payload",payload).put("mac",ConnectionRoutes.signature(key,"deskpanel-route-response:$payload")).toString()
            Response.Builder().request(req).protocol(Protocol.HTTP_1_1).code(200).message("OK").body(body.toResponseBody()).build()
        }.build()
        val v=routes.prove(PcRoute(vpn,"tailscale"),client,10000,800)!!
        routes.accept(v)
        assertTrue(routes.verified)
        assertEquals(usb,routes.choices(10001,emptySet(),true).first().url)
        val u=routes.prove(PcRoute(usb,"usb"),client,10002,800)!!
        routes.accept(u)
        assertTrue(routes.choices(10003,emptySet(),true).isEmpty())
        routes.failed(u)
        assertEquals(lan,routes.choices(10004,setOf(usb),false).first().url)
        val l=routes.prove(PcRoute(lan,"lan"),client,10004,800)!!
        routes.accept(l);routes.failed(l)
        assertEquals(vpn,routes.choices(10005,setOf(usb,lan),false).first().url)
        val restored=ConnectionRoutes(vpn,token,routes.serialized(),true)
        assertEquals(usb,restored.choices(10005,emptySet(),false).first().url)
    }

    @Test fun forgedAndLegacyResponses() {
        val routes=ConnectionRoutes(vpn,token)
        routes.learn(usb.host,8765)
        val bad=OkHttpClient.Builder().addInterceptor { c ->
            Response.Builder().request(c.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
                .body("""{"payload":"spoof","mac":"fake"}""".toResponseBody()).build()
        }.build()
        assertNull(routes.prove(PcRoute(usb,"lan"),bad,10000,800))
        assertFalse(routes.verified)
        val legacy=OkHttpClient.Builder().addInterceptor { c ->
            Response.Builder().request(c.request()).protocol(Protocol.HTTP_1_1).code(404).message("Not found").body("".toResponseBody()).build()
        }.build()
        assertNull(routes.prove(PcRoute(usb,"lan"),legacy,10000,800))
        assertNotNull(routes.prove(PcRoute(vpn,"tailscale"),legacy,10000,800))
        assertNull(ConnectionRoutes(vpn,token,"",true).prove(PcRoute(vpn,"tailscale"),legacy,10000,800))
        routes.learn("8.8.8.8",8765)
        assertFalse(routes.choices(20000,emptySet(),false).any { it.url.host=="8.8.8.8" })
    }
}
