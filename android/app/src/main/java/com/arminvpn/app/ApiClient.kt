package com.arminvpn.app

import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.security.SecureRandom

data class SubscriptionResult(
    val ok: Boolean,
    val expired: Boolean,
    val validDays: Int?,
    val totalDays: Int?,
    val errorCode: String,
    val message: String
)

object ApiClient {
    private const val API_URL = "https://my-safe-net.com/misc/proxylistpro/action"
    private val LETTERS = "abcdefghijklmnopqrstuvwxyz"
    private val ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"
    private val rng = SecureRandom()

    fun generateRandomAccount(length: Int = 10): Pair<String, String> {
        val sb = StringBuilder()
        sb.append(LETTERS[rng.nextInt(LETTERS.length)])
        repeat(length - 1) {
            sb.append(ALNUM[rng.nextInt(ALNUM.length)])
        }
        val token = sb.toString()
        return "$token@gmail.com" to token
    }

    private fun post(params: Map<String, String>): String {
        val body = params.entries.joinToString("&") { (k, v) ->
            "${URLEncoder.encode(k, "UTF-8")}=${URLEncoder.encode(v, "UTF-8")}"
        }
        val conn = (URL(API_URL).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 10000
            readTimeout = 10000
            doOutput = true
            setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
            setRequestProperty("User-Agent", "Mozilla/5.0")
        }
        conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
        return conn.inputStream.bufferedReader().readText().trim()
    }

    fun checkSubscription(email: String, password: String): SubscriptionResult {
        return try {
            val resp = post(
                mapOf(
                    "op" to "check",
                    "source" to "CHV",
                    "email" to email.trim(),
                    "password" to password
                )
            )
            if (resp.startsWith("OK")) {
                val parts = resp.split(":")
                val valid = parts.getOrNull(1)?.toIntOrNull()
                val total = parts.getOrNull(2)?.toIntOrNull()
                val expired = valid != null && valid < 0
                SubscriptionResult(true, expired, valid, total, "", resp)
            } else {
                val code = resp.split(":").getOrNull(1)?.trim().orEmpty()
                SubscriptionResult(false, false, null, null, code, resp)
            }
        } catch (e: Exception) {
            SubscriptionResult(false, false, null, null, "", e.message ?: "Error")
        }
    }

    fun registerAccount(email: String, password: String): Boolean {
        return try {
            val resp = post(
                mapOf(
                    "op" to "add",
                    "source" to "CHV",
                    "email" to email.trim(),
                    "password" to password
                )
            )
            resp.startsWith("OK")
        } catch (_: Exception) {
            false
        }
    }

    fun ensureActiveAccount(email: String, password: String): Triple<String, String, SubscriptionResult> {
        if (email.isNotBlank() && password.isNotBlank()) {
            val sub = checkSubscription(email, password)
            if (sub.ok && !sub.expired) {
                return Triple(email, password, sub)
            }
        }
        repeat(5) {
            val (newEmail, newPw) = generateRandomAccount()
            if (registerAccount(newEmail, newPw)) {
                val sub = checkSubscription(newEmail, newPw)
                return Triple(newEmail, newPw, sub)
            }
        }
        return Triple(email, password, SubscriptionResult(false, false, null, null, "", "Account setup failed"))
    }

    fun fetchServerList(email: String): List<ProxyServer> {
        if (email.isBlank()) return emptyList()
        return try {
            val resp = post(
                mapOf(
                    "op" to "listvpn",
                    "source" to "CHV",
                    "email" to email.trim()
                )
            )
            resp.lines().mapNotNull { line ->
                val trimmed = line.trim()
                if (trimmed.isEmpty() || trimmed.startsWith("#")) return@mapNotNull null
                val parts = trimmed.split("|")
                if (parts.size < 3) return@mapNotNull null
                val ep = parts[2].trim().split(":")
                val host = ep[0].trim()
                if (host.isEmpty()) return@mapNotNull null
                ProxyServer(
                    code = parts[0].trim().lowercase(),
                    label = parts[1].trim(),
                    host = host,
                    port = ep.getOrNull(1)?.toIntOrNull() ?: 3128
                )
            }
        } catch (_: Exception) {
            emptyList()
        }
    }
}
