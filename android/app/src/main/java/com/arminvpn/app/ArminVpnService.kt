package com.arminvpn.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.net.ProxyInfo
import android.net.VpnService
import android.os.Build
import android.os.ParcelFileDescriptor
import java.util.Collections

class ArminVpnService : VpnService() {

    companion object {
        const val ACTION_START = "com.arminvpn.app.START"
        const val ACTION_STOP = "com.arminvpn.app.STOP"
        const val EXTRA_HOST = "host"
        const val EXTRA_PORT = "port"
        const val EXTRA_EMAIL = "email"
        const val EXTRA_PASSWORD = "password"
        const val EXTRA_LABEL = "label"
        const val EXTRA_SPLIT = "split"
        const val EXTRA_LOCAL_PORT = "local_port"
        const val CHANNEL_ID = "armin_vpn_channel"
        const val NOTIF_ID = 1001

        @Volatile
        var isRunning = false
            private set

        @Volatile
        var startedAtMs: Long = 0L
            private set

        @Volatile
        var activeProxyServer: LocalProxyServer? = null
            private set

        val logs: MutableList<String> = Collections.synchronizedList(mutableListOf())
        var statusListener: ((Boolean) -> Unit)? = null

        fun addLog(line: String) {
            synchronized(logs) {
                logs.add(line)
                if (logs.size > 150) logs.removeAt(0)
            }
        }
    }

    private var vpnInterface: ParcelFileDescriptor? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopVpn()
            return START_NOT_STICKY
        }

        val host = intent?.getStringExtra(EXTRA_HOST).orEmpty()
        val port = intent?.getIntExtra(EXTRA_PORT, 3128) ?: 3128
        val email = intent?.getStringExtra(EXTRA_EMAIL).orEmpty()
        val password = intent?.getStringExtra(EXTRA_PASSWORD).orEmpty()
        val label = intent?.getStringExtra(EXTRA_LABEL) ?: host
        val split = intent?.getBooleanExtra(EXTRA_SPLIT, true) ?: true
        val localPort = intent?.getIntExtra(EXTRA_LOCAL_PORT, 8080) ?: 8080

        if (host.isBlank() || email.isBlank() || password.isBlank()) {
            stopVpn()
            return START_NOT_STICKY
        }

        startForeground(NOTIF_ID, buildNotification("Connecting to $label..."))
        addLog("INFO tun: starting Android VpnService -> $host:$port")

        try {
            activeProxyServer?.stop()
            val srv = LocalProxyServer(localPort, host, port, email, password, splitTunnel = split) { msg ->
                addLog(msg)
            }
            val boundPort = srv.start()
            activeProxyServer = srv

            val builder = Builder()
                .setSession("armin-vpn")
                .addAddress("10.8.0.2", 24)
                .addDnsServer("1.1.1.1")
                .setMtu(1500)

            try {
                builder.addDisallowedApplication(packageName)
            } catch (_: Exception) {
            }

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                builder.setHttpProxy(ProxyInfo.buildDirectProxy("127.0.0.1", boundPort))
            }

            vpnInterface?.close()
            vpnInterface = builder.establish()
            isRunning = vpnInterface != null
            if (isRunning) {
                startedAtMs = System.currentTimeMillis()
                addLog("OK connected: $label (127.0.0.1:$boundPort)")
            }
            statusListener?.invoke(isRunning)
            startForeground(NOTIF_ID, buildNotification("Connected • $label (127.0.0.1:$boundPort)"))
        } catch (e: Exception) {
            addLog("ERROR VpnService failed: ${e.message}")
            stopVpn()
        }

        return START_STICKY
    }

    private fun stopVpn() {
        isRunning = false
        startedAtMs = 0L
        try {
            activeProxyServer?.stop()
        } catch (_: Exception) {
        }
        activeProxyServer = null
        try {
            vpnInterface?.close()
        } catch (_: Exception) {
        }
        vpnInterface = null
        addLog("INFO VpnService stopped")
        statusListener?.invoke(false)
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onRevoke() {
        addLog("WARN VPN permission revoked by system")
        stopVpn()
        super.onRevoke()
    }

    override fun onDestroy() {
        stopVpn()
        super.onDestroy()
    }

    private fun buildNotification(content: String): Notification {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                nm.createNotificationChannel(
                    NotificationChannel(CHANNEL_ID, "armin-vpn", NotificationManager.IMPORTANCE_LOW)
                )
            }
        }
        val pi = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setContentTitle("armin-vpn")
            .setContentText(content)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentIntent(pi)
            .setOngoing(true)
            .build()
    }
}
