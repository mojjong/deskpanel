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

    @Test fun changedIpRotatesAllStaleCandidatesAndAcceptsFreshHint() {
        val stale = JSONArray()
        for (i in 10..20) stale.put(JSONObject().put("ip", "192.168.42.$i").put("port",8765).put("kind","usb"))
        stale.put(JSONObject().put("ip",vpn.host).put("port",8765).put("kind","tailscale"))
        val routes = ConnectionRoutes(usb,token,stale.toString(),true)
        val attempted = mutableSetOf<okhttp3.HttpUrl>()
        repeat(4) { round ->
            routes.choices(1000L+round*5000,emptySet(),false).take(4).forEach {
                attempted.add(it.url); routes.markAttempt(it.url,1000L+round*5000)
            }
        }
        assertTrue("VPN must be tried despite many stale USB addresses", vpn in attempted)
        assertTrue(routes.learn("192.168.43.77",8765))
        val next = routes.choices(25000,emptySet(),false).first()
        assertEquals("192.168.43.77",next.url.host)
        assertFalse(routes.learn("192.168.43.77",8765))
        val client=OkHttpClient.Builder().addInterceptor { chain ->
            val req=chain.request()
            assertNull(req.header("Authorization"))
            val nonce=req.url.queryParameter("nonce")!!
            assertEquals(ConnectionRoutes.signature(key,"deskpanel-route-request:$nonce"),req.url.queryParameter("proof"))
            val inventory=JSONArray().put(JSONObject().put("ip",next.url.host).put("kind","usb"))
            val payload=JSONObject().put("nonce",nonce).put("ip",next.url.host).put("port",8765)
                .put("kind","usb").put("routes",inventory).toString()
            val body=JSONObject().put("payload",payload).put("mac",ConnectionRoutes.signature(key,"deskpanel-route-response:$payload")).toString()
            Response.Builder().request(req).protocol(Protocol.HTTP_1_1).code(200).message("OK").body(body.toResponseBody()).build()
        }.build()
        val confirmed=routes.prove(next,client,25000,1000)!!
        routes.accept(confirmed)
        assertEquals(next.url,routes.active!!.url)
        assertTrue(routes.serialized().contains(next.url.host))
        assertFalse(routes.serialized().contains("192.168.42.10"))
    }

    @Test fun fullPoolStillAdmitsNewAddressAndRejectsWrongPc() {
        val routes=ConnectionRoutes(vpn,token)
        for (i in 1..40) routes.learn("192.168.42.$i",8765)
        assertTrue(routes.learn("192.168.43.99",8765))
        val newRoute=routes.choices(10000,emptySet(),false).first { it.url.host=="192.168.43.99" }
        val reject=OkHttpClient.Builder().addInterceptor { chain ->
            assertNull(chain.request().header("Authorization"))
            Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(401).message("Unauthorized").body("".toResponseBody()).build()
        }.build()
        assertNull(routes.prove(newRoute,reject,10000,800,allowLegacy=false))
        assertEquals("route_unverified",routes.lastProofError)
        assertNull(routes.active)
        assertFalse(routes.serialized().contains(newRoute.url.host))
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
