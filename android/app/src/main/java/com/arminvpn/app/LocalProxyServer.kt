package com.arminvpn.app

import android.util.Base64
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.Executors
import javax.net.ssl.SSLSocket

class LocalProxyServer(
    private val listenPort: Int,
    private val upstreamHost: String,
    private val upstreamPort: Int,
    private val email: String,
    private val password: String
) {
    @Volatile
    private var running = false
    private var serverSocket: ServerSocket? = null
    private val pool = Executors.newCachedThreadPool()
    private val authHeader = "Basic " + Base64.encodeToString(
        "$email:$password".toByteArray(Charsets.UTF_8),
        Base64.NO_WRAP
    )

    fun start(): Int {
        if (running) return serverSocket?.localPort ?: listenPort
        running = true
        val srv = ServerSocket(listenPort, 64, InetAddress.getByName("127.0.0.1"))
        serverSocket = srv
        Thread {
            while (running) {
                try {
                    val client = srv.accept()
                    pool.execute { handleClient(client) }
                } catch (_: Exception) {
                    if (!running) break
                }
            }
        }.start()
        return srv.localPort
    }

    fun stop() {
        running = false
        try {
            serverSocket?.close()
        } catch (_: Exception) {
        }
        serverSocket = null
        pool.shutdownNow()
    }

    private fun handleClient(client: Socket) {
        var upstream: SSLSocket? = null
        try {
            client.soTimeout = 15000
            val cin = client.getInputStream()
            val headerBytes = readHeaders(cin) ?: return
            val headerText = String(headerBytes, Charsets.ISO_8859_1)
            val lines = headerText.split("\r\n", "\n").filter { it.isNotEmpty() }
            if (lines.isEmpty()) return

            val parts = lines[0].split(" ")
            if (parts.size < 2) return
            val method = parts[0].uppercase()
            var target = parts[1]

            val raw = Socket()
            raw.connect(InetSocketAddress(upstreamHost, upstreamPort), 12000)
            raw.soTimeout = 15000
            val ssl = ServerRepository.trustAllSslContext().socketFactory
                .createSocket(raw, upstreamHost, upstreamPort, true) as SSLSocket
            ssl.startHandshake()
            upstream = ssl

            val uin = ssl.getInputStream()
            val uout = ssl.getOutputStream()
            val cout = client.getOutputStream()

            if (method == "CONNECT") {
                if (!target.contains(":")) target = "$target:443"
                val req = "CONNECT $target HTTP/1.1\r\nHost: $target\r\nProxy-Authorization: $authHeader\r\nProxy-Connection: keep-alive\r\n\r\n"
                uout.write(req.toByteArray(Charsets.ISO_8859_1))
                uout.flush()

                val respHdr = readHeaders(uin) ?: return
                val first = String(respHdr, Charsets.ISO_8859_1).lineSequence().firstOrNull().orEmpty()
                if (first.contains(" 200")) {
                    cout.write("HTTP/1.1 200 Connection Established\r\n\r\n".toByteArray(Charsets.ISO_8859_1))
                    cout.flush()
                    client.soTimeout = 0
                    ssl.soTimeout = 0
                    relay(cin, cout, uin, uout)
                } else {
                    cout.write(respHdr)
                    cout.flush()
                }
            } else {
                val filtered = lines.drop(1).filterNot {
                    val l = it.lowercase()
                    l.startsWith("proxy-authorization:") || l.startsWith("proxy-connection:") || l.startsWith("connection:")
                }
                val rebuilt = buildString {
                    append(lines[0]).append("\r\n")
                    filtered.forEach { append(it).append("\r\n") }
                    append("Proxy-Authorization: ").append(authHeader).append("\r\n")
                    append("Connection: close\r\n\r\n")
                }
                uout.write(rebuilt.toByteArray(Charsets.ISO_8859_1))
                uout.flush()
                client.soTimeout = 0
                ssl.soTimeout = 0
                relay(cin, cout, uin, uout)
            }
        } catch (_: Exception) {
        } finally {
            try { client.close() } catch (_: Exception) {}
            try { upstream?.close() } catch (_: Exception) {}
        }
    }

    private fun readHeaders(input: InputStream): ByteArray? {
        val buf = ArrayList<Byte>(1024)
        while (buf.size < 65536) {
            val b = input.read()
            if (b == -1) break
            buf.add(b.toByte())
            val n = buf.size
            if (n >= 4 && buf[n - 4] == 13.toByte() && buf[n - 3] == 10.toByte() &&
                buf[n - 2] == 13.toByte() && buf[n - 1] == 10.toByte()
            ) {
                return buf.toByteArray()
            }
        }
        return if (buf.isEmpty()) null else buf.toByteArray()
    }

    private fun relay(cIn: InputStream, cOut: OutputStream, uIn: InputStream, uOut: OutputStream) {
        val t1 = Thread { copyStream(cIn, uOut) }
        val t2 = Thread { copyStream(uIn, cOut) }
        t1.start()
        t2.start()
        t1.join()
        t2.join()
    }

    private fun copyStream(src: InputStream, dst: OutputStream) {
        val buf = ByteArray(16384)
        try {
            while (true) {
                val n = src.read(buf)
                if (n <= 0) break
                dst.write(buf, 0, n)
                dst.flush()
            }
        } catch (_: Exception) {
        }
    }
}
