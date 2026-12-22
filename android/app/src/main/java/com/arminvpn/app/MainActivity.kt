package com.arminvpn.app

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.net.VpnService
import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var tvSelectedServer: TextView
    private lateinit var tvStatus: TextView
    private lateinit var tvSub: TextView
    private lateinit var btnConnect: Button
    private lateinit var btnFastest: Button
    private lateinit var btnPingAll: Button
    private lateinit var btnNewAccount: Button
    private lateinit var btnLang: Button
    private lateinit var etSearch: EditText
    private lateinit var rvServers: RecyclerView

    private val servers = ServerRepository.getEmbeddedServers()
    private val filtered = mutableListOf<ProxyServer>()
    private var selectedServer: ProxyServer = servers.first()
    private var lang = "fa"
    private var email = ""
    private var password = ""
    private val io = Executors.newCachedThreadPool()
    private lateinit var adapter: ServerAdapter

    private val vpnPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            startVpnInternal()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        val prefs = getSharedPreferences("armin_vpn", MODE_PRIVATE)
        lang = prefs.getString("lang", "fa") ?: "fa"
        email = prefs.getString("email", "") ?: ""
        password = prefs.getString("password", "") ?: ""
        val lastEp = prefs.getString("last_server", "") ?: ""
        selectedServer = servers.firstOrNull { it.endpoint == lastEp } ?: servers.first()

        tvSelectedServer = findViewById(R.id.tvSelectedServer)
        tvStatus = findViewById(R.id.tvStatus)
        tvSub = findViewById(R.id.tvSub)
        btnConnect = findViewById(R.id.btnConnect)
        btnFastest = findViewById(R.id.btnFastest)
        btnPingAll = findViewById(R.id.btnPingAll)
        btnNewAccount = findViewById(R.id.btnNewAccount)
        btnLang = findViewById(R.id.btnLang)
        etSearch = findViewById(R.id.etSearch)
        rvServers = findViewById(R.id.rvServers)

        adapter = ServerAdapter(filtered) { srv ->
            selectedServer = srv
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit().putString("last_server", srv.endpoint).apply()
            updateBanner()
        }
        rvServers.layoutManager = LinearLayoutManager(this)
        rvServers.adapter = adapter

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
            if (ArminVpnService.isRunning) {
                stopVpn()
            } else {
                connectVpn()
            }
        }

        btnPingAll.setOnClickListener { pingAllServers() }
        btnFastest.setOnClickListener { selectFastest() }
        btnNewAccount.setOnClickListener { provisionNewAccount() }

        ArminVpnService.statusListener = { running ->
            runOnUiThread { updateConnectionUi(running) }
        }

        applyFilter()
        applyLanguage()
        updateConnectionUi(ArminVpnService.isRunning)
        checkAccountOnStartup()
    }

    private fun isFa() = lang == "fa"

    private fun applyLanguage() {
        btnLang.text = if (isFa()) "EN" else "FA"
        btnFastest.text = if (isFa()) "سریع‌ترین" else "Fastest"
        btnPingAll.text = if (isFa()) "تست پینگ" else "Ping All"
        btnNewAccount.text = if (isFa()) "اکانت جدید" else "New Account"
        etSearch.hint = if (isFa()) "جستجوی سرور یا کشور..." else "Search server or country..."
        updateConnectionUi(ArminVpnService.isRunning)
        updateBanner()
    }

    private fun updateBanner() {
        val ping = selectedServer.latencyMs?.let { " • ${it} ms" } ?: ""
        tvSelectedServer.text = "${selectedServer.flag} ${selectedServer.label}$ping"
    }

    private fun updateConnectionUi(running: Boolean) {
        if (running) {
            tvStatus.text = if (isFa()) "● متصل است" else "● Connected"
            tvStatus.setTextColor(Color.parseColor("#10b981"))
            btnConnect.text = if (isFa()) "قطع اتصال" else "Disconnect"
            btnConnect.setBackgroundColor(Color.parseColor("#ef4444"))
        } else {
            tvStatus.text = if (isFa()) "● قطع است" else "● Disconnected"
            tvStatus.setTextColor(Color.parseColor("#ef4444"))
            btnConnect.text = if (isFa()) "اتصال" else "Connect"
            btnConnect.setBackgroundColor(Color.parseColor("#3b82f6"))
        }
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

    private fun checkAccountOnStartup() {
        io.execute {
            val (activeEmail, activePw, sub) = ApiClient.ensureActiveAccount(email, password)
            email = activeEmail
            password = activePw
            getSharedPreferences("armin_vpn", MODE_PRIVATE).edit()
                .putString("email", email)
                .putString("password", password)
                .apply()
            runOnUiThread {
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
            runOnUiThread {
                btnNewAccount.isEnabled = true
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
                pool.submit {
                    srv.latencyMs = ServerRepository.pingServer(srv) ?: -1L
                }
            }
            futures.forEach { it.get() }
            pool.shutdown()
            servers.sortWith(compareBy({ if ((it.latencyMs ?: -1L) >= 0) 0 else 1 }, { it.latencyMs ?: Long.MAX_VALUE }))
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
            Toast.makeText(
                this,
                if (isFa()) "ابتدا «تست پینگ» را بزنید" else "Run Ping All first",
                Toast.LENGTH_SHORT
            ).show()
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
                if (prep != null) {
                    vpnPermissionLauncher.launch(prep)
                } else {
                    startVpnInternal()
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
        }
        startService(intent)
    }

    private fun stopVpn() {
        val intent = Intent(this, ArminVpnService::class.java).apply {
            action = ArminVpnService.ACTION_STOP
        }
        startService(intent)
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
                    holder.ping.setTextColor(Color.parseColor("#8f9bb3"))
                }
                ms < 0 -> {
                    holder.ping.text = "Timeout"
                    holder.ping.setTextColor(Color.parseColor("#ef4444"))
                }
                else -> {
                    holder.ping.text = "$ms ms"
                    holder.ping.setTextColor(
                        Color.parseColor(if (ms < 200) "#10b981" else if (ms < 450) "#f59e0b" else "#ef4444")
                    )
                }
            }
            holder.itemView.setOnClickListener { onClick(s) }
        }
    }
}
