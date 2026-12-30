package com.mojjong.deskpanel

import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

/** Same one-request-per-socket contract as the normal control path. Never retry input. */
internal object PointerTransport {
    fun request(origin: HttpUrl, token: String, payload: String): Request =
        Request.Builder().url(origin.newBuilder().addPathSegments("api/v1/control").build())
            .header("Authorization", "Bearer $token")
            .header("Cache-Control", "no-store")
            .header("Connection", "close")
            .post(payload.toRequestBody("application/json".toMediaType())).build()

    fun handshake(op: String) = op == "open" || op == "clock"
}
