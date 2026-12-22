package com.arminvpn.app

import java.net.InetSocketAddress
import java.net.Socket
import java.security.SecureRandom
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

data class ProxyServer(
    val code: String,
    val label: String,
    val host: String,
    val port: Int = 3128,
    var latencyMs: Long? = null
) {
    val endpoint: String get() = "$host:$port"
    val flag: String
        get() {
            val c = code.lowercase()
            if (c.length != 2) return "🌐"
            val norm = if (c == "uk") "gb" else c
            val first = Character.codePointAt(norm, 0) - 'a'.code + 0x1F1E6
            val second = Character.codePointAt(norm, 1) - 'a'.code + 0x1F1E6
            return String(Character.toChars(first)) + String(Character.toChars(second))
        }
}

object ServerRepository {
    private val RAW_SERVERS = """
        us|United States, New Jersey|newjersey.my-safe-net.com:3128
        ch|Switzerland, Lucerne|lucerne.protect-my-ip.com:3128
        se|Sweden, Stockholm|stockholm.protect-my-ip.com:3128
        us|United States, San Francisco|sanfrancisco.protect-my-ip.com:3128
        us|United States, Lenoir|lenoir.protect-my-ip.com:3128
        de|Germany, Berlin|berlin.my-safe-net.com:3128
        lv|Latvia, Riga|riga.protect-my-ip.com:3128
        fr|France, Paris #1|paris1.protect-my-ip.com:3128
        ru|Russia, Moscow #1|moscow.my-safe-net.com:3128
        de|Germany, Frankfurt|frankfurt.protect-my-ip.com:3128
        au|Australia, Sydney|sydney.protect-my-ip.com:3128
        jp|Japan, Tokyo|tokyo.protect-my-ip.com:3128
        uk|United Kingdom, London #1|london1.protect-my-ip.com:3128
        nl|Netherlands, Amsterdam #1|amsterdam1.protect-my-ip.com:3128
        us|United States, San Jose|sanjose.protect-my-ip.com:3128
        cz|Czech Republic, Ktis|ktis.my-safe-net.com:3128
        at|Austria, Vienna|vienna.protect-my-ip.com:3128
        kr|South Korea, Seoul|seoul.my-safe-net.com:3128
        nz|New Zealand, Auckland|auckland.protect-my-ip.com:3128
        at|Austria, Vienna #2|vienna2.my-safe-net.com:3128
        hu|Hungary, Budapest|budapest.protect-my-ip.com:3128
        pt|Portugal, Lisbon|lisbon.my-safe-net.com:3128
        ca|Canada, Vancouver|vancouver.protect-my-ip.com:3128
        in|India, Pune|pune.protect-my-ip.com:3128
        us|United States, Buffalo|buffalo.my-safe-net.com:3128
        us|United States, Tampa|tampa.my-safe-net.com:3128
        be|Belgium, Meerbeke|meerbeke.my-safe-net.com:3128
        it|Italy, Milan|milan.protect-my-ip.com:3128
        us|United States, Las Vegas|lasvegas.my-safe-net.com:3128
        ro|Romania, Bucharest|bucharest.protect-my-ip.com:3128
        lt|Lithuania, Siauliai|siauliai.protect-my-ip.com:3128
        us|United States, Miami #1|miami1.protect-my-ip.com:3128
        us|United States, Miami #2|miami2.protect-my-ip.com:3128
        nl|Netherlands, Dronten|dronten.protect-my-ip.com:3128
        no|Norway, Oslo|oslo.protect-my-ip.com:3128
        es|Spain, Madrid #1|madrid1.protect-my-ip.com:3128
        us|United States, Seattle|seattle.protect-my-ip.com:3128
        us|United States, Portland|portland.protect-my-ip.com:3128
        us|United States, Seattle #2|seattle2.protect-my-ip.com:3128
        us|United States, Los Angeles|losangeles.protect-my-ip.com:3128
    """.trimIndent()

    fun getEmbeddedServers(): MutableList<ProxyServer> {
        return RAW_SERVERS.lines().mapNotNull { line ->
            val parts = line.trim().split("|")
            if (parts.size < 3) return@mapNotNull null
            val ep = parts[2].split(":")
            ProxyServer(
                code = parts[0].trim(),
                label = parts[1].trim(),
                host = ep[0].trim(),
                port = ep.getOrNull(1)?.toIntOrNull() ?: 3128
            )
        }.toMutableList()
    }

    fun trustAllSslContext(): SSLContext {
        val tm = arrayOf<TrustManager>(object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) {}
            override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {}
            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        })
        return SSLContext.getInstance("TLS").apply {
            init(null, tm, SecureRandom())
        }
    }

    fun pingServer(server: ProxyServer, timeoutMs: Int = 5000): Long? {
        val start = System.currentTimeMillis()
        return try {
            val raw = Socket()
            raw.connect(InetSocketAddress(server.host, server.port), timeoutMs)
            raw.soTimeout = timeoutMs
            val ssl = trustAllSslContext().socketFactory.createSocket(raw, server.host, server.port, true) as SSLSocket
            ssl.startHandshake()
            ssl.close()
            System.currentTimeMillis() - start
        } catch (_: Exception) {
            null
        }
    }
}
