package com.arminvpn.app

import android.Manifest
import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.graphics.Color
import android.net.VpnService
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.Editable
import android.text.TextWatcher
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var tvSelectedServer: TextView
    private lateinit var tvStatus: TextView
    private lateinit var tvSub: TextView
    private lateinit var tvTimer: TextView
    private lateinit var tvHomeIpPing: TextView
    private lateinit var tvDownSpeed: TextView
    private lateinit var tvUpSpeed: TextView
    private lateinit var lblDown: TextView
    private lateinit var lblUp: TextView
    private lateinit var tvLogs: TextView
    private lateinit var tvAcctTitle: TextView

    private lateinit var btnConnect: Button
    private lateinit var btnFastest: Button
    private lateinit var btnCopyProxy: Button
    private lateinit var btnPingAll: Button
    private lateinit var btnSortPing: Button
    private lateinit var btnNewAccount: Button
    private lateinit var btnSaveAccount: Button
    private lateinit var btnClearLogs: Button
    private lateinit var btnLang: Button

    private lateinit var navHome: Button
    private lateinit var navServers: Button
    private lateinit var navSettings: Button
    private lateinit var navLogs: Button

    private lateinit var pageHome: View
    private lateinit var pageServers: View
    private lateinit var pageSettings: View
    private lateinit var pageLogs: View

    private lateinit var etSearch: EditText
    private lateinit var etEmail: EditText
    private lateinit var etPassword: EditText
    private lateinit var chkSplitTunnel: CheckBox
    private lateinit var rvServers: RecyclerView

    private val servers = ServerRepository.getEmbeddedServers()
    private val filtered = mutableListOf<ProxyServer>()
    private var selectedServer: ProxyServer = servers.first()
    private var lang = "fa"
    private var email = ""
    private var password = ""
    private var splitTunnel = true
    private var lastRx = 0L
    private var lastTx = 0L

    private val io = Executors.newCachedThreadPool()
    private val handler = Handler(Looper.getMainLooper())
    private lateinit var adapter: ServerAdapter

    private val vpnPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            startVpnInternal()
        }
    }

    private val ticker = object : Runnable {
        override fun run() {
            updateStatsTick()
            handler.postDelayed(this, 1000L)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        val prefs = getSharedPreferences("armin_vpn", MODE_PRIVATE)
        lang = prefs.getString("lang", "fa") ?: "fa"
        email = prefs.getString("email", "") ?: ""
        password = prefs.getString("password", "") ?: ""
        splitTunnel = prefs.getBoolean("split_tunnel", true)
        val lastEp = prefs.getString("last_server", "") ?: ""
        selectedServer = servers.firstOrNull { it.endpoint == lastEp } ?: servers.first()

        bindViews()
        setupListeners()
        applyFilter()
        applyLanguage()
        switchTab(0)
        updateConnectionUi(ArminVpnService.isRunning)
        requestNotificationPermissionIfNeeded()
        checkAccountOnStartup()
        handler.post(ticker)
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 101)
            }
        }
    }

    override fun onDestroy() {
        handler.removeCallbacks(ticker)
        super.onDestroy()
    }

    private fun bindViews() {
        tvSelectedServer = findViewById(R.id.tvSelectedServer)
        tvStatus = findViewById(R.id.tvStatus)
        tvSub = findViewById(R.id.tvSub)
        tvTimer = findViewById(R.id.tvTimer)
        tvHomeIpPing = findViewById(R.id.tvHomeIpPing)
        tvDownSpeed = findViewById(R.id.tvDownSpeed)
        tvUpSpeed = findViewById(R.id.tvUpSpeed)
        lblDown = findViewById(R.id.lblDown)
        lblUp = findViewById(R.id.lblUp)
        tvLogs = findViewById(R.id.tvLogs)
        tvAcctTitle = findViewById(R.id.tvAcctTitle)

        btnConnect = findViewById(R.id.btnConnect)
        btnFastest = findViewById(R.id.btnFastest)
        btnCopyProxy = findViewById(R.id.btnCopyProxy)
        btnPingAll = findViewById(R.id.btnPingAll)
        btnSortPing = findViewById(R.id.btnSortPing)
        btnNewAccount = findViewById(R.id.btnNewAccount)
        btnSaveAccount = findViewById(R.id.btnSaveAccount)
        btnClearLogs = findViewById(R.id.btnClearLogs)
        btnLang = findViewById(R.id.btnLang)

        navHome = findViewById(R.id.navHome)
        navServers = findViewById(R.id.navServers)
        navSettings = findViewById(R.id.navSettings)
        navLogs = findViewById(R.id.navLogs)

        pageHome = findViewById(R.id.pageHome)
        pageServers = findViewById(R.id.pageServers)
        pageSettings = findViewById(R.id.pageSettings)
        pageLogs = findViewById(R.id.pageLogs)

        etSearch = findViewById(R.id.etSearch)
        etEmail = findViewById(R.id.etEmail)
        etPassword = findViewById(R.id.etPassword)
        chkSplitTunnel = findViewById(R.id.chkSplitTunnel)
        rvServers = findViewById(R.id.rvServers)

        etEmail.setText(email)
        etPassword.setText(password)
        chkSplitTunnel.isChecked = splitTunnel

        adapter = ServerAdapter(filtered) { srv ->
            selectedServer = srv
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit().putString("last_server", srv.endpoint).apply()
            updateBanner()
            switchTab(0)
        }
        rvServers.layoutManager = LinearLayoutManager(this)
        rvServers.adapter = adapter
    }

    private fun setupListeners() {
        navHome.setOnClickListener { switchTab(0) }
        navServers.setOnClickListener { switchTab(1) }
        navSettings.setOnClickListener { switchTab(2) }
        navLogs.setOnClickListener { switchTab(3) }

        etSearch.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                applyFilter()
            }
            override fun afterTextChanged(s: Editable?) {}
        })

        btnLang.setOnClickListener {
            lang = if (lang == "fa") "en" else "fa"
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit().putString("lang", lang).apply()
            applyLanguage()
        }

        btnConnect.setOnClickListener {
            if (ArminVpnService.isRunning) stopVpn() else connectVpn()
        }

        btnFastest.setOnClickListener { selectFastest() }
        btnCopyProxy.setOnClickListener {
            val cm = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
            cm.setPrimaryClip(ClipData.newPlainText("proxy", "127.0.0.1:8080"))
            Toast.makeText(this, "127.0.0.1:8080", Toast.LENGTH_SHORT).show()
        }
        btnPingAll.setOnClickListener { pingAllServers() }
        btnSortPing.setOnClickListener { sortByPing() }
        btnNewAccount.setOnClickListener { provisionNewAccount() }
        btnSaveAccount.setOnClickListener {
            email = etEmail.text.toString().trim()
            password = etPassword.text.toString()
            splitTunnel = chkSplitTunnel.isChecked
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                .putString("email", email)
                .putString("password", password)
                .putBoolean("split_tunnel", splitTunnel)
                .apply()
            Toast.makeText(this, if (isFa()) "ذخیره شد" else "Saved", Toast.LENGTH_SHORT).show()
            checkAccountOnStartup()
        }
        btnClearLogs.setOnClickListener {
            ArminVpnService.logs.clear()
            tvLogs.text = ""
        }

        ArminVpnService.statusListener = { running ->
            runOnUiThread { updateConnectionUi(running) }
        }
    }

    private fun switchTab(idx: Int) {
        pageHome.visibility = if (idx == 0) View.VISIBLE else View.GONE
        pageServers.visibility = if (idx == 1) View.VISIBLE else View.GONE
        pageSettings.visibility = if (idx == 2) View.VISIBLE else View.GONE
        pageLogs.visibility = if (idx == 3) View.VISIBLE else View.GONE

        val navs = listOf(navHome, navServers, navSettings, navLogs)
        navs.forEachIndexed { i, btn ->
            btn.setTextColor(Color.parseColor(if (i == idx) "#14B8A6" else "#8FA39E"))
        }
    }

    private fun isFa() = lang == "fa"

    private fun applyLanguage() {
        btnLang.text = if (isFa()) "EN" else "FA"
        btnFastest.text = if (isFa()) "⚡ سریع‌ترین" else "⚡ Fastest"
        btnPingAll.text = if (isFa()) "تست پینگ همه" else "Ping All"
        btnSortPing.text = if (isFa()) "مرتب‌سازی پینگ" else "Sort by Ping"
        btnNewAccount.text = if (isFa()) "اکانت تصادفی جدید" else "New Random Account"
        btnSaveAccount.text = if (isFa()) "ذخیره" else "Save"
        btnClearLogs.text = if (isFa()) "پاک کردن" else "Clear"
        lblDown.text = if (isFa()) "↓ دانلود" else "↓ Download"
        lblUp.text = if (isFa()) "↑ آپلود" else "↑ Upload"
        tvAcctTitle.text = if (isFa()) "حساب کاربری" else "Account"
        chkSplitTunnel.text = if (isFa()) "عبور مستقیم دامنه‌های ایرانی (*.ir)" else "Bypass Iranian domains (*.ir)"
        etSearch.hint = if (isFa()) "جستجوی سرور یا کشور..." else "Search server or country..."

        navHome.text = if (isFa()) "اتصال" else "Home"
        navServers.text = if (isFa()) "سرورها" else "Servers"
        navSettings.text = if (isFa()) "تنظیمات" else "Settings"
        navLogs.text = if (isFa()) "لاگ" else "Logs"

        updateConnectionUi(ArminVpnService.isRunning)
        updateBanner()
    }

    private fun updateBanner() {
        val ping = selectedServer.latencyMs?.takeIf { it >= 0 }?.let { "${it} ms" } ?: "—"
        tvSelectedServer.text = "${selectedServer.flag} ${selectedServer.label}"
        tvHomeIpPing.text = "127.0.0.1:8080 • $ping"
    }

    private fun updateConnectionUi(running: Boolean) {
        if (running) {
            tvStatus.text = if (isFa()) "● متصل است" else "● Connected"
            tvStatus.setTextColor(Color.parseColor("#4ADE80"))
            btnConnect.text = if (isFa()) "قطع اتصال" else "Disconnect"
            btnConnect.backgroundTintList = ColorStateList.valueOf(Color.parseColor("#991B1B"))
            btnConnect.setTextColor(Color.WHITE)
        } else {
            tvStatus.text = if (isFa()) "● قطع است" else "● Disconnected"
            tvStatus.setTextColor(Color.parseColor("#EF4444"))
            btnConnect.text = if (isFa()) "اتصال" else "Connect"
            btnConnect.backgroundTintList = ColorStateList.valueOf(Color.parseColor("#14B8A6"))
            btnConnect.setTextColor(Color.parseColor("#042420"))
            tvTimer.text = "00:00:00"
            tvDownSpeed.text = "0 KB/s"
            tvUpSpeed.text = "0 KB/s"
        }
    }

    private fun updateStatsTick() {
        if (ArminVpnService.isRunning && ArminVpnService.startedAtMs > 0L) {
            val sec = ((System.currentTimeMillis() - ArminVpnService.startedAtMs) / 1000L).coerceAtLeast(0L)
            val h = sec / 3600
            val m = (sec % 3600) / 60
            val s = sec % 60
            tvTimer.text = String.format("%02d:%02d:%02d", h, m, s)

            val srv = ArminVpnService.activeProxyServer
            if (srv != null) {
                val rx = srv.bytesRx.get()
                val tx = srv.bytesTx.get()
                tvDownSpeed.text = fmtSpeed((rx - lastRx).coerceAtLeast(0L))
                tvUpSpeed.text = fmtSpeed((tx - lastTx).coerceAtLeast(0L))
                lastRx = rx
                lastTx = tx
            }
        }
        synchronized(ArminVpnService.logs) {
            tvLogs.text = ArminVpnService.logs.joinToString("\n")
        }
    }

    private fun fmtSpeed(bps: Long): String {
        if (bps <= 0L) return "0 KB/s"
        if (bps < 1024 * 1024) return String.format("%.1f KB/s", bps / 1024.0)
        return String.format("%.2f MB/s", bps / (1024.0 * 1024.0))
    }

    private fun applyFilter() {
        val q = etSearch.text.toString().trim().lowercase()
        filtered.clear()
        filtered.addAll(
            servers.filter {
                q.isEmpty() || it.label.lowercase().contains(q) || it.host.lowercase().contains(q)
            }
        )
        adapter.notifyDataSetChanged()
    }

    private fun sortByPing() {
        servers.sortWith(compareBy({ if ((it.latencyMs ?: -1L) >= 0) 0 else 1 }, { it.latencyMs ?: Long.MAX_VALUE }))
        applyFilter()
    }

    private fun checkAccountOnStartup() {
        io.execute {
            val (activeEmail, activePw, sub) = ApiClient.ensureActiveAccount(email, password)
            email = activeEmail
            password = activePw
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                .putString("email", email)
                .putString("password", password)
                .apply()
            val updated = if (sub.ok && !sub.expired) ApiClient.fetchServerList(email) else emptyList()
            runOnUiThread {
                etEmail.setText(email)
                etPassword.setText(password)
                if (updated.isNotEmpty()) {
                    servers.clear()
                    servers.addAll(updated)
                    if (servers.none { it.endpoint == selectedServer.endpoint }) {
                        selectedServer = servers.first()
                    }
                    applyFilter()
                    updateBanner()
                    ArminVpnService.addLog("OK loaded ${updated.size} servers (listvpn)")
                }
                tvSub.text = if (sub.ok && sub.validDays != null && sub.totalDays != null) {
                    if (isFa()) "اشتراک: ${sub.validDays}/${sub.totalDays} روز" else "Sub: ${sub.validDays}/${sub.totalDays}d"
                } else {
                    if (isFa()) "اشتراک: خطا" else "Sub: Error"
                }
            }
        }
    }

    private fun provisionNewAccount() {
        btnNewAccount.isEnabled = false
        io.execute {
            val (newEmail, newPw, sub) = ApiClient.ensureActiveAccount("", "")
            email = newEmail
            password = newPw
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                .putString("email", email)
                .putString("password", password)
                .apply()
            val updated = if (sub.ok && !sub.expired) ApiClient.fetchServerList(email) else emptyList()
            runOnUiThread {
                btnNewAccount.isEnabled = true
                etEmail.setText(email)
                etPassword.setText(password)
                if (updated.isNotEmpty()) {
                    servers.clear()
                    servers.addAll(updated)
                    applyFilter()
                    updateBanner()
                }
                Toast.makeText(this, "Account: $email", Toast.LENGTH_SHORT).show()
                tvSub.text = if (sub.ok && sub.validDays != null && sub.totalDays != null) {
                    if (isFa()) "اشتراک: ${sub.validDays}/${sub.totalDays} روز" else "Sub: ${sub.validDays}/${sub.totalDays}d"
                } else {
                    "Sub: OK"
                }
            }
        }
    }

    private fun pingAllServers() {
        btnPingAll.isEnabled = false
        io.execute {
            val pool = Executors.newFixedThreadPool(10)
            val futures = servers.map { srv ->
                pool.submit { srv.latencyMs = ServerRepository.pingServer(srv) ?: -1L }
            }
            futures.forEach { it.get() }
            pool.shutdown()
            sortByPing()
            runOnUiThread {
                btnPingAll.isEnabled = true
                applyFilter()
                updateBanner()
            }
        }
    }

    private fun selectFastest() {
        val fastest = servers.filter { (it.latencyMs ?: -1L) >= 0 }.minByOrNull { it.latencyMs ?: Long.MAX_VALUE }
        if (fastest == null) {
            Toast.makeText(this, if (isFa()) "ابتدا «تست پینگ همه» را بزنید" else "Run Ping All first", Toast.LENGTH_SHORT).show()
            return
        }
        selectedServer = fastest
        updateBanner()
    }

    private fun connectVpn() {
        btnConnect.isEnabled = false
        io.execute {
            val (activeEmail, activePw, sub) = ApiClient.ensureActiveAccount(email, password)
            email = activeEmail
            password = activePw
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                .putString("email", email)
                .putString("password", password)
                .apply()
            runOnUiThread {
                btnConnect.isEnabled = true
                if (!sub.ok) {
                    Toast.makeText(this, sub.message, Toast.LENGTH_SHORT).show()
                    return@runOnUiThread
                }
                val prep = VpnService.prepare(this)
                if (prep != null) vpnPermissionLauncher.launch(prep) else startVpnInternal()
            }
        }
    }

    private fun startVpnInternal() {
        val intent = Intent(this, ArminVpnService::class.java).apply {
            action = ArminVpnService.ACTION_START
            putExtra(ArminVpnService.EXTRA_HOST, selectedServer.host)
            putExtra(ArminVpnService.EXTRA_PORT, selectedServer.port)
            putExtra(ArminVpnService.EXTRA_EMAIL, email)
            putExtra(ArminVpnService.EXTRA_PASSWORD, password)
            putExtra(ArminVpnService.EXTRA_LABEL, selectedServer.label)
            putExtra(ArminVpnService.EXTRA_SPLIT, splitTunnel)
        }
        ContextCompat.startForegroundService(this, intent)
    }

    private fun stopVpn() {
        startService(Intent(this, ArminVpnService::class.java).apply { action = ArminVpnService.ACTION_STOP })
    }

    private class ServerAdapter(
        private val items: List<ProxyServer>,
        private val onClick: (ProxyServer) -> Unit
    ) : RecyclerView.Adapter<ServerAdapter.VH>() {

        class VH(v: View) : RecyclerView.ViewHolder(v) {
            val name: TextView = v.findViewById(R.id.tvServerName)
            val host: TextView = v.findViewById(R.id.tvServerHost)
            val ping: TextView = v.findViewById(R.id.tvServerPing)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_server, parent, false)
            return VH(v)
        }

        override fun getItemCount(): Int = items.size

        override fun onBindViewHolder(holder: VH, position: Int) {
            val s = items[position]
            holder.name.text = "${s.flag}  ${s.label}"
            holder.host.text = s.endpoint
            val ms = s.latencyMs
            when {
                ms == null -> {
                    holder.ping.text = "—"
                    holder.ping.setTextColor(Color.parseColor("#8FA39E"))
                }
                ms < 0 -> {
                    holder.ping.text = "Timeout"
                    holder.ping.setTextColor(Color.parseColor("#EF4444"))
                }
                else -> {
                    holder.ping.text = "$ms ms"
                    holder.ping.setTextColor(
                        Color.parseColor(if (ms < 200) "#4ADE80" else if (ms < 450) "#F59E0B" else "#EF4444")
                    )
                }
            }
            holder.itemView.setOnClickListener { onClick(s) }
        }
    }
}
