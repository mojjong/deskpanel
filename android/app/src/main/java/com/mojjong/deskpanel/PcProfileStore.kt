package com.mojjong.deskpanel

import android.content.SharedPreferences
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

internal data class PcProfile(
    val id: String,
    val name: String,
    val origin: HttpUrl,
    val token: String,
    val routes: String = "",
    val verified: Boolean = false
)

// One atomic preference value keeps active selection and every credential together.
// Synchronize callers when replacing the active native Connection.
internal class PcProfileStore(private val prefs: SharedPreferences) {
    private data class Catalog(val active: String, val rows: List<PcProfile>)
    private val key = "pc_profiles_v1"

    private fun read(): Catalog {
        val raw = prefs.getString(key, null) ?: return Catalog("", emptyList())
        val data = JSONObject(raw)
        val rows = data.getJSONArray("profiles")
        return Catalog(data.optString("active"), (0 until rows.length()).map { i ->
            val row = rows.getJSONObject(i)
            PcProfile(row.getString("id"), row.getString("name"), row.getString("origin").toHttpUrlOrNull()
                ?: error("Invalid saved PC address"), row.getString("token"), row.optString("routes"), row.optBoolean("verified"))
        })
    }

    private fun write(catalog: Catalog, migrate: Boolean = false): Boolean {
        val rows = JSONArray()
        for (row in catalog.rows) rows.put(JSONObject()
            .put("id", row.id).put("name", row.name).put("origin", row.origin.toString())
            .put("token", row.token).put("routes", row.routes).put("verified", row.verified))
        val editor = prefs.edit().putString(key, JSONObject().put("active", catalog.active).put("profiles", rows).toString())
        if (migrate) editor.remove("origin").remove("token").remove("routes").remove("route_verified")
        return editor.commit()
    }

    fun migrate() {
        if (prefs.contains(key)) return
        val origin = prefs.getString("origin", null)?.toHttpUrlOrNull()
        val token = prefs.getString("token", null)
        if (origin != null && !token.isNullOrBlank()) {
            val old = PcProfile("legacy", origin.host, origin, token, prefs.getString("routes", "").orEmpty(),
                prefs.getBoolean("route_verified", false))
            write(Catalog(old.id, listOf(old)), migrate = true)
        }
    }

    fun all(): List<PcProfile> = read().rows
    fun active(): PcProfile? = read().let { catalog -> catalog.rows.firstOrNull { it.id == catalog.active } }

    fun add(origin: HttpUrl, token: String): Boolean {
        val catalog = read()
        // ID is intentionally independent of the address: IPs can be reused by
        // different PCs; never overwrite an existing token on a new pairing.
        val id = UUID.randomUUID().toString()
        val base = origin.host
        var name = base
        var n = 2
        while (catalog.rows.any { it.name == name }) name = "$base ($n)".also { n++ }
        val row = PcProfile(id, name, origin, token)
        return write(Catalog(id, catalog.rows + row))
    }

    fun select(id: String): Boolean {
        val catalog = read()
        if (catalog.rows.none { it.id == id }) return false
        return write(catalog.copy(active = id))
    }

    fun rename(id: String, name: String): Boolean {
        val catalog = read()
        if (catalog.rows.none { it.id == id }) return false
        return write(catalog.copy(rows = catalog.rows.map { if (it.id == id) it.copy(name = name) else it }))
    }

    fun remove(id: String): Boolean {
        val catalog = read()
        val rows = catalog.rows.filterNot { it.id == id }
        if (rows.size == catalog.rows.size) return false
        return write(Catalog(if (catalog.active == id) rows.firstOrNull()?.id.orEmpty() else catalog.active, rows))
    }

    fun saveRoutes(id: String, routes: String) {
        val catalog = read()
        val row = catalog.rows.firstOrNull { it.id == id } ?: return
        if (row.verified && row.routes == routes) return
        write(catalog.copy(rows = catalog.rows.map { if (it.id == id) it.copy(routes = routes, verified = true) else it }))
    }
}
