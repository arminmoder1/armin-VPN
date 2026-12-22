package com.arminvpn.app

import android.Manifest
import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.VpnService
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

class MainActivity : AppCompatActivity() {

    private lateinit var rootContainer: LinearLayout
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
    private lateinit var tvHeaderSub: TextView
    private lateinit var progressLoading: ProgressBar

    private lateinit var btnConnect: TextView
    private lateinit var btnFastest: Button
    private lateinit var btnCopyProxy: Button
    private lateinit var btnPingAll: Button
    private lateinit var btnSortPing: Button
    private lateinit var btnCheckAccount: Button
    private lateinit var btnNewAccount: Button
    private lateinit var btnSaveAccount: Button
    private lateinit var btnRefreshServers: Button
    private lateinit var btnShowPw: Button
    private lateinit var btnCopyLogs: Button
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

    private lateinit var countryChipsContainer: LinearLayout
    private lateinit var etSearch: EditText
    private lateinit var etEmail: EditText
    private lateinit var etPassword: EditText
    private lateinit var etPort: EditText
    private lateinit var chkSplitTunnel: CheckBox
    private lateinit var rvServers: RecyclerView

    private val servers = ServerRepository.getEmbeddedServers()
    private val filtered = mutableListOf<ProxyServer>()
    private var selectedServer: ProxyServer = servers.first()
    private var selectedCountry = "ALL"
    private var lang = "fa"
    private var email = ""
    private var password = ""
    private var localPort = 8080
    private var splitTunnel = true
    private var pwVisible = false
    private var lastRx = 0L
    private var lastTx = 0L
    private val loadingCount = AtomicInteger(0)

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
        localPort = prefs.getInt("local_port", 8080)
        splitTunnel = prefs.getBoolean("split_tunnel", true)
        val lastEp = prefs.getString("last_server", "") ?: ""
        selectedServer = servers.firstOrNull { it.endpoint == lastEp } ?: servers.first()

        bindViews()
        setupListeners()
        buildCountryChips()
        applyFilter()
        applyLanguage()
        switchTab(0)
        updateConnectionUi(ArminVpnService.isRunning)
        requestNotificationPermissionIfNeeded()
        checkAccountOnStartup()
        handler.post(ticker)
    }

    override fun onDestroy() {
        handler.removeCallbacks(ticker)
        super.onDestroy()
    }

    private fun pushLoading(active: Boolean) {
        val count = if (active) loadingCount.incrementAndGet() else loadingCount.decrementAndGet().coerceAtLeast(0)
        if (!active && count == 0) loadingCount.set(0)
        runOnUiThread {
            if (!isFinishing && !isDestroyed) {
                progressLoading.visibility = if (loadingCount.get() > 0) View.VISIBLE else View.GONE
            }
        }
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 101)
            }
        }
    }

    private fun bindViews() {
        rootContainer = findViewById(R.id.rootContainer)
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
        tvHeaderSub = findViewById(R.id.tvHeaderSub)
        progressLoading = findViewById(R.id.progressLoading)

        btnConnect = findViewById(R.id.btnConnect)
        btnFastest = findViewById(R.id.btnFastest)
        btnCopyProxy = findViewById(R.id.btnCopyProxy)
        btnPingAll = findViewById(R.id.btnPingAll)
        btnSortPing = findViewById(R.id.btnSortPing)
        btnCheckAccount = findViewById(R.id.btnCheckAccount)
        btnNewAccount = findViewById(R.id.btnNewAccount)
        btnSaveAccount = findViewById(R.id.btnSaveAccount)
        btnRefreshServers = findViewById(R.id.btnRefreshServers)
        btnShowPw = findViewById(R.id.btnShowPw)
        btnCopyLogs = findViewById(R.id.btnCopyLogs)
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

        countryChipsContainer = findViewById(R.id.countryChipsContainer)
        etSearch = findViewById(R.id.etSearch)
        etEmail = findViewById(R.id.etEmail)
        etPassword = findViewById(R.id.etPassword)
        etPort = findViewById(R.id.etPort)
        chkSplitTunnel = findViewById(R.id.chkSplitTunnel)
        rvServers = findViewById(R.id.rvServers)

        etEmail.setText(email)
        etPassword.setText(password)
        etPort.setText(localPort.toString())
        chkSplitTunnel.isChecked = splitTunnel

        adapter = ServerAdapter(filtered, { selectedServer.endpoint }) { srv ->
            selectedServer = srv
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit().putString("last_server", srv.endpoint).apply()
            updateBanner()
            adapter.notifyDataSetChanged()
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
            val addr = "127.0.0.1:$localPort"
            val cm = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
            cm.setPrimaryClip(ClipData.newPlainText("proxy", addr))
            Toast.makeText(this, addr, Toast.LENGTH_SHORT).show()
        }
        btnPingAll.setOnClickListener { pingAllServers() }
        btnSortPing.setOnClickListener { sortByPing() }
        btnCheckAccount.setOnClickListener { checkAccountManual() }
        btnNewAccount.setOnClickListener { provisionNewAccount() }
        btnRefreshServers.setOnClickListener { refreshServersManual() }

        btnShowPw.setOnClickListener {
            pwVisible = !pwVisible
            etPassword.inputType = if (pwVisible) {
                InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
            } else {
                InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            }
            etPassword.setSelection(etPassword.text.length)
            btnShowPw.text = if (pwVisible) (if (isFa()) "مخفی" else "Hide") else (if (isFa()) "نمایش" else "Show")
        }

        btnSaveAccount.setOnClickListener {
            email = etEmail.text.toString().trim()
            password = etPassword.text.toString()
            localPort = etPort.text.toString().toIntOrNull()?.takeIf { it in 1..65535 } ?: 8080
            splitTunnel = chkSplitTunnel.isChecked
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                .putString("email", email)
                .putString("password", password)
                .putInt("local_port", localPort)
                .putBoolean("split_tunnel", splitTunnel)
                .apply()
            updateBanner()
            Toast.makeText(this, if (isFa()) "ذخیره شد" else "Saved", Toast.LENGTH_SHORT).show()
            checkAccountOnStartup()
        }

        btnCopyLogs.setOnClickListener {
            val txt = synchronized(ArminVpnService.logs) { ArminVpnService.logs.joinToString("\n") }
            val cm = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
            cm.setPrimaryClip(ClipData.newPlainText("logs", txt))
            Toast.makeText(this, if (isFa()) "لاگ کپی شد" else "Logs copied", Toast.LENGTH_SHORT).show()
        }

        btnClearLogs.setOnClickListener {
            ArminVpnService.logs.clear()
            tvLogs.text = ""
        }

        ArminVpnService.statusListener = { running ->
            runOnUiThread {
                if (!isFinishing && !isDestroyed) updateConnectionUi(running)
            }
        }
    }

    private fun switchTab(idx: Int) {
        pageHome.visibility = if (idx == 0) View.VISIBLE else View.GONE
        pageServers.visibility = if (idx == 1) View.VISIBLE else View.GONE
        pageSettings.visibility = if (idx == 2) View.VISIBLE else View.GONE
        pageLogs.visibility = if (idx == 3) View.VISIBLE else View.GONE

        listOf(navHome, navServers, navSettings, navLogs).forEachIndexed { i, btn ->
            btn.setTextColor(Color.parseColor(if (i == idx) "#14B8A6" else "#8FA39E"))
        }
    }

    private fun isFa() = lang == "fa"

    private fun applyLanguage() {
        rootContainer.layoutDirection = if (isFa()) View.LAYOUT_DIRECTION_RTL else View.LAYOUT_DIRECTION_LTR
        btnLang.text = if (isFa()) "EN" else "FA"
        tvHeaderSub.text = if (isFa()) "v3.0.2 • تونل امن HTTPS" else "v3.0.2 • HTTPS / VpnService"
        btnFastest.text = if (isFa()) "⚡ سریع‌ترین" else "⚡ Fastest"
        btnPingAll.text = if (isFa()) "تست پینگ همه" else "Ping All"
        btnSortPing.text = if (isFa()) "مرتب‌سازی پینگ" else "Sort by Ping"
        btnCheckAccount.text = if (isFa()) "بررسی اکانت" else "Check Account"
        btnNewAccount.text = if (isFa()) "اکانت تصادفی جدید" else "New Random Account"
        btnSaveAccount.text = if (isFa()) "ذخیره" else "Save"
        btnRefreshServers.text = if (isFa()) "بروزرسانی سرورها" else "Refresh Servers"
        btnShowPw.text = if (pwVisible) (if (isFa()) "مخفی" else "Hide") else (if (isFa()) "نمایش" else "Show")
        btnCopyLogs.text = if (isFa()) "کپی لاگ" else "Copy Logs"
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

        buildCountryChips()
        updateConnectionUi(ArminVpnService.isRunning)
        updateBanner()
    }

    private fun buildCountryChips() {
        countryChipsContainer.removeAllViews()
        val counts = servers.groupingBy { it.label.substringBefore(",").trim() }.eachCount()
        val items = listOf("ALL" to servers.size) + counts.entries.sortedByDescending { it.value }.map { it.key to it.value }
        for ((key, cnt) in items) {
            val chip = Button(this).apply {
                text = if (key == "ALL") (if (isFa()) "همه ($cnt)" else "All ($cnt)") else "$key ($cnt)"
                textSize = 11f
                isAllCaps = false
                setPadding(24, 6, 24, 6)
                val active = selectedCountry == key
                setBackgroundColor(Color.parseColor(if (active) "#003731" else "#161D1B"))
                setTextColor(Color.parseColor(if (active) "#14B8A6" else "#8FA39E"))
                setOnClickListener {
                    selectedCountry = key
                    buildCountryChips()
                    applyFilter()
                }
            }
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, 96).apply {
                marginEnd = 12
            }
            countryChipsContainer.addView(chip, lp)
        }
    }

    private fun updateBanner() {
        val ping = selectedServer.latencyMs?.takeIf { it >= 0 }?.let { "${it} ms" } ?: "—"
        tvSelectedServer.text = "${selectedServer.flag} ${selectedServer.label}"
        tvHomeIpPing.text = "127.0.0.1:$localPort • $ping"
        btnCopyProxy.text = "127.0.0.1:$localPort"
    }

    private fun updateConnectionUi(running: Boolean) {
        if (running) {
            tvStatus.text = if (isFa()) "● متصل است" else "● Connected"
            tvStatus.setTextColor(Color.parseColor("#4ADE80"))
            btnConnect.text = if (isFa()) "قطع اتصال" else "Disconnect"
            btnConnect.setBackgroundResource(R.drawable.bg_power_on)
            btnConnect.setTextColor(Color.parseColor("#4ADE80"))
        } else {
            tvStatus.text = if (isFa()) "● قطع است" else "● Disconnected"
            tvStatus.setTextColor(Color.parseColor("#EF4444"))
            btnConnect.text = if (isFa()) "اتصال" else "Connect"
            btnConnect.setBackgroundResource(R.drawable.bg_power_off)
            btnConnect.setTextColor(Color.parseColor("#14B8A6"))
            tvTimer.text = "00:00:00"
            tvDownSpeed.text = "0 KB/s"
            tvUpSpeed.text = "0 KB/s"
        }
    }

    private fun updateStatsTick() {
        if (ArminVpnService.isRunning && ArminVpnService.startedAtMs > 0L) {
            val sec = ((System.currentTimeMillis() - ArminVpnService.startedAtMs) / 1000L).coerceAtLeast(0L)
            tvTimer.text = String.format("%02d:%02d:%02d", sec / 3600, (sec % 3600) / 60, sec % 60)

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
        val logTxt = synchronized(ArminVpnService.logs) { ArminVpnService.logs.joinToString("\n") }
        if (tvLogs.text.toString() != logTxt) {
            tvLogs.text = logTxt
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
                val countryOk = selectedCountry == "ALL" || it.label.substringBefore(",").trim() == selectedCountry
                val searchOk = q.isEmpty() || it.label.lowercase().contains(q) || it.host.lowercase().contains(q)
                countryOk && searchOk
            }
        )
        adapter.notifyDataSetChanged()
    }

    private fun sortByPing() {
        servers.sortWith(compareBy({ if ((it.latencyMs ?: -1L) >= 0) 0 else 1 }, { it.latencyMs ?: Long.MAX_VALUE }))
        applyFilter()
    }

    private fun checkAccountOnStartup() {
        pushLoading(true)
        io.execute {
            try {
                val (activeEmail, activePw, sub) = ApiClient.ensureActiveAccount(email, password)
                email = activeEmail
                password = activePw
                getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                    .putString("email", email)
                    .putString("password", password)
                    .apply()
                val updated = if (sub.ok && !sub.expired) ApiClient.fetchServerList(email) else emptyList()
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    etEmail.setText(email)
                    etPassword.setText(password)
                    if (updated.isNotEmpty()) {
                        servers.clear()
                        servers.addAll(updated)
                        if (servers.none { it.endpoint == selectedServer.endpoint }) selectedServer = servers.first()
                        buildCountryChips()
                        applyFilter()
                        updateBanner()
                    }
                    tvSub.text = if (sub.ok && sub.validDays != null && sub.totalDays != null) {
                        if (isFa()) "اشتراک: ${sub.validDays}/${sub.totalDays} روز" else "Sub: ${sub.validDays}/${sub.totalDays}d"
                    } else {
                        if (isFa()) "اشتراک: خطا" else "Sub: Error"
                    }
                }
            } finally {
                pushLoading(false)
            }
        }
    }

    private fun checkAccountManual() {
        email = etEmail.text.toString().trim()
        password = etPassword.text.toString()
        btnCheckAccount.isEnabled = false
        btnCheckAccount.text = if (isFa()) "در حال بررسی..." else "Checking..."
        pushLoading(true)
        io.execute {
            try {
                val (activeEmail, activePw, sub) = ApiClient.ensureActiveAccount(email, password)
                email = activeEmail
                password = activePw
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    etEmail.setText(email)
                    etPassword.setText(password)
                    tvSub.text = if (sub.ok && sub.validDays != null && sub.totalDays != null) {
                        if (isFa()) "اشتراک: ${sub.validDays}/${sub.totalDays} روز" else "Sub: ${sub.validDays}/${sub.totalDays}d"
                    } else {
                        if (isFa()) "اشتراک: خطا" else "Sub: Error"
                    }
                    Toast.makeText(this, sub.message, Toast.LENGTH_SHORT).show()
                }
            } finally {
                pushLoading(false)
                runOnUiThread {
                    if (!isFinishing && !isDestroyed) {
                        btnCheckAccount.isEnabled = true
                        btnCheckAccount.text = if (isFa()) "بررسی اکانت" else "Check Account"
                    }
                }
            }
        }
    }

    private fun provisionNewAccount() {
        btnNewAccount.isEnabled = false
        btnNewAccount.text = if (isFa()) "در حال ساخت..." else "Creating..."
        pushLoading(true)
        io.execute {
            try {
                val (newEmail, newPw, sub) = ApiClient.ensureActiveAccount("", "")
                email = newEmail
                password = newPw
                getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                    .putString("email", email)
                    .putString("password", password)
                    .apply()
                val updated = if (sub.ok && !sub.expired) ApiClient.fetchServerList(email) else emptyList()
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    etEmail.setText(email)
                    etPassword.setText(password)
                    if (updated.isNotEmpty()) {
                        servers.clear()
                        servers.addAll(updated)
                        buildCountryChips()
                        applyFilter()
                        updateBanner()
                    }
                    Toast.makeText(this, "Account: $email", Toast.LENGTH_SHORT).show()
                    tvSub.text = if (sub.ok && sub.validDays != null && sub.totalDays != null) {
                        if (isFa()) "اشتراک: ${sub.validDays}/${sub.totalDays} روز" else "Sub: ${sub.validDays}/${sub.totalDays}d"
                    } else "Sub: OK"
                }
            } finally {
                pushLoading(false)
                runOnUiThread {
                    if (!isFinishing && !isDestroyed) {
                        btnNewAccount.isEnabled = true
                        btnNewAccount.text = if (isFa()) "اکانت تصادفی جدید" else "New Random Account"
                    }
                }
            }
        }
    }

    private fun refreshServersManual() {
        btnRefreshServers.isEnabled = false
        btnRefreshServers.text = if (isFa()) "در حال دریافت..." else "Refreshing..."
        pushLoading(true)
        io.execute {
            try {
                val updated = ApiClient.fetchServerList(email)
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    if (updated.isNotEmpty()) {
                        servers.clear()
                        servers.addAll(updated)
                        buildCountryChips()
                        applyFilter()
                        Toast.makeText(this, "${updated.size} servers loaded", Toast.LENGTH_SHORT).show()
                    } else {
                        Toast.makeText(this, if (isFa()) "خطا در دریافت سرورها" else "Refresh failed", Toast.LENGTH_SHORT).show()
                    }
                }
            } finally {
                pushLoading(false)
                runOnUiThread {
                    if (!isFinishing && !isDestroyed) {
                        btnRefreshServers.isEnabled = true
                        btnRefreshServers.text = if (isFa()) "بروزرسانی سرورها" else "Refresh Servers"
                    }
                }
            }
        }
    }

    private fun pingAllServers() {
        btnPingAll.isEnabled = false
        btnPingAll.text = if (isFa()) "در حال پینگ..." else "Pinging..."
        pushLoading(true)
        io.execute {
            try {
                val pool = Executors.newFixedThreadPool(10)
                val futures = servers.map { srv ->
                    pool.submit { srv.latencyMs = ServerRepository.pingServer(srv) ?: -1L }
                }
                futures.forEach { it.get() }
                pool.shutdown()
                sortByPing()
            } finally {
                pushLoading(false)
                runOnUiThread {
                    if (!isFinishing && !isDestroyed) {
                        btnPingAll.isEnabled = true
                        btnPingAll.text = if (isFa()) "تست پینگ همه" else "Ping All"
                        applyFilter()
                        updateBanner()
                    }
                }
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
        adapter.notifyDataSetChanged()
    }

    private fun connectVpn() {
        btnConnect.isEnabled = false
        btnConnect.text = if (isFa()) "..." else "..."
        pushLoading(true)
        io.execute {
            try {
                val (activeEmail, activePw, sub) = ApiClient.ensureActiveAccount(email, password)
                email = activeEmail
                password = activePw
                getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                    .putString("email", email)
                    .putString("password", password)
                    .apply()
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    if (!sub.ok) {
                        updateConnectionUi(false)
                        Toast.makeText(this, sub.message, Toast.LENGTH_SHORT).show()
                        return@runOnUiThread
                    }
                    val prep = VpnService.prepare(this)
                    if (prep != null) vpnPermissionLauncher.launch(prep) else startVpnInternal()
                }
            } finally {
                pushLoading(false)
                runOnUiThread {
                    if (!isFinishing && !isDestroyed) btnConnect.isEnabled = true
                }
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
            putExtra(ArminVpnService.EXTRA_LOCAL_PORT, localPort)
        }
        ContextCompat.startForegroundService(this, intent)
    }

    private fun stopVpn() {
        startService(Intent(this, ArminVpnService::class.java).apply { action = ArminVpnService.ACTION_STOP })
    }

    private class ServerAdapter(
        private val items: List<ProxyServer>,
        private val getSelectedEndpoint: () -> String,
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
            val isSel = s.endpoint == getSelectedEndpoint()
            holder.name.text = "${s.flag}  ${s.label}"
            holder.name.setTextColor(Color.parseColor(if (isSel) "#14B8A6" else "#EEF2F1"))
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
