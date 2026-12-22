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

class ArminVpnService : VpnService() {

    companion object {
        const val ACTION_START = "com.arminvpn.app.START"
        const val ACTION_STOP = "com.arminvpn.app.STOP"
        const val EXTRA_HOST = "host"
        const val EXTRA_PORT = "port"
        const val EXTRA_EMAIL = "email"
        const val EXTRA_PASSWORD = "password"
        const val EXTRA_LABEL = "label"
        const val CHANNEL_ID = "armin_vpn_channel"
        const val NOTIF_ID = 1001

        @Volatile
        var isRunning = false
            private set

        var statusListener: ((Boolean) -> Unit)? = null
    }

    private var vpnInterface: ParcelFileDescriptor? = null
    private var proxyServer: LocalProxyServer? = null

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

        if (host.isBlank() || email.isBlank() || password.isBlank()) {
            stopVpn()
            return START_NOT_STICKY
        }

        startForeground(NOTIF_ID, buildNotification("Connecting to $label..."))

        try {
            proxyServer?.stop()
            val srv = LocalProxyServer(8080, host, port, email, password)
            val boundPort = srv.start()
            proxyServer = srv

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
            statusListener?.invoke(isRunning)
            startForeground(NOTIF_ID, buildNotification("Connected • $label (127.0.0.1:$boundPort)"))
        } catch (_: Exception) {
            stopVpn()
        }

        return START_STICKY
    }

    private fun stopVpn() {
        isRunning = false
        try {
            proxyServer?.stop()
        } catch (_: Exception) {
        }
        proxyServer = null
        try {
            vpnInterface?.close()
        } catch (_: Exception) {
        }
        vpnInterface = null
        statusListener?.invoke(false)
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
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
