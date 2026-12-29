package com.mojjong.deskpanel

import android.content.SharedPreferences
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.*
import org.junit.Test
import java.lang.reflect.Proxy

class PcProfileStoreTest {
    // In-memory implementation of the small SharedPreferences API used by the store.
    private fun preferences(initial: Map<String, Any>): SharedPreferences {
        val values = initial.toMutableMap()
        return Proxy.newProxyInstance(SharedPreferences::class.java.classLoader,
            arrayOf(SharedPreferences::class.java)) { _, method, args ->
            when (method.name) {
                "contains" -> values.containsKey(args[0] as String)
                "getString", "getBoolean" -> values[args[0] as String] ?: args[1]
                "edit" -> {
                    val changes = mutableMapOf<String, Any?>()
                    Proxy.newProxyInstance(SharedPreferences.Editor::class.java.classLoader,
                        arrayOf(SharedPreferences.Editor::class.java)) { editor, action, a ->
                        when (action.name) {
                            "putString" -> { changes[a[0] as String] = a[1]; editor }
                            "remove" -> { changes[a[0] as String] = null; editor }
                            "commit" -> {
                                changes.forEach { (k,v) -> if (v == null) values.remove(k) else values[k] = v }
                                true
                            }
                            else -> error(action.name)
                        }
                    }
                }
                else -> error(method.name)
            }
        } as SharedPreferences
    }

    @Test fun migrationSwitchRestartAndRemove() {
        val prefs = preferences(mapOf("origin" to "http://192.168.0.10:8765/",
            "token" to "token-one", "routes" to "route-one", "route_verified" to true))
        val store = PcProfileStore(prefs)
        store.migrate()
        assertEquals("legacy", store.active()!!.id)
        assertEquals("token-one", store.active()!!.token)
        assertEquals("route-one", store.active()!!.routes)
        assertTrue(store.active()!!.verified)
        assertFalse(prefs.contains("token"))

        assertTrue(store.add("http://192.168.0.11:8765/".toHttpUrl(), "token-two"))
        val second = store.active()!!.id
        assertNotEquals("legacy", second)
        assertEquals("token-two", store.active()!!.token)
        assertFalse(store.active()!!.verified)
        store.saveRoutes(second, "route-two")

        assertTrue(store.select("legacy"))
        assertEquals("token-one", store.active()!!.token)
        assertEquals("route-one", store.active()!!.routes)
        assertTrue(store.rename("legacy", "Work PC"))
        val restarted = PcProfileStore(prefs)
        restarted.migrate()
        assertEquals("Work PC", restarted.active()!!.name)
        assertEquals(2, restarted.all().size)
        assertTrue(restarted.select(second))
        assertEquals("token-two", restarted.active()!!.token)
        assertEquals("route-two", restarted.active()!!.routes)
        assertTrue(restarted.remove(second))
        assertEquals("legacy", restarted.active()!!.id)
        assertEquals(1, restarted.all().size)
    }

    @Test fun verifiedAddressChangeKeepsProfileIdentityAndCredentials() {
        val prefs=preferences(emptyMap())
        val store=PcProfileStore(prefs)
        assertTrue(store.add("http://192.168.42.10:8765/".toHttpUrl(),"token-one"))
        val first=store.active()!!.id
        assertTrue(store.rename(first,"Desk PC"))
        assertTrue(store.add("http://192.168.0.20:8765/".toHttpUrl(),"token-two"))
        val second=store.active()!!.id
        assertTrue(store.select(first))
        val changed="http://192.168.43.77:8765/".toHttpUrl()
        assertTrue(store.saveRoutes(first,"new-signed-routes",changed))
        val reopened=PcProfileStore(prefs)
        assertEquals(first,reopened.active()!!.id)
        assertEquals("Desk PC",reopened.active()!!.name)
        assertEquals("token-one",reopened.active()!!.token)
        assertEquals(changed,reopened.active()!!.origin)
        assertTrue(reopened.active()!!.verified)
        assertEquals("new-signed-routes",reopened.active()!!.routes)
        assertTrue(reopened.select(second))
        assertEquals("token-two",reopened.active()!!.token)
        assertEquals("http://192.168.0.20:8765/".toHttpUrl(),reopened.active()!!.origin)
    }

    @Test fun sameAddressDoesNotOverwriteExistingCredential() {
        val store = PcProfileStore(preferences(emptyMap()))
        val origin = "http://192.168.0.10:8765/".toHttpUrl()
        assertTrue(store.add(origin, "first"))
        val first = store.active()!!.id
        assertTrue(store.add(origin, "second"))
        assertNotEquals(first, store.active()!!.id)
        assertTrue(store.select(first))
        assertEquals("first", store.active()!!.token)
    }
}
