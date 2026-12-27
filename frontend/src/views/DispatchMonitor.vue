<template>
  <div>
    <el-card>
      <template #header>
        <div style="display:flex;justify-content:space-between;align-items:center">
          <span style="font-size:18px;font-weight:bold">🚌 调度API监控</span>
          <el-button @click="checkHealth" :loading="checking">刷新状态</el-button>
        </div>
      </template>

      <!-- 服务状态 -->
      <el-descriptions :column="3" border style="margin-bottom:20px">
        <el-descriptions-item label="服务状态">
          <el-tag v-if="healthStatus === 'ok'" type="success">正常</el-tag>
          <el-tag v-else-if="healthStatus === 'error'" type="danger">异常</el-tag>
          <el-tag v-else type="info">检测中...</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="服务名称">{{ healthData.service || '-' }}</el-descriptions-item>
        <el-descriptions-item label="最后检测">{{ lastCheck || '-' }}</el-descriptions-item>
      </el-descriptions>

      <!-- API 接口检测 -->
      <el-divider>API 接口检测</el-divider>
      <el-table :data="apiTests" border style="width:100%">
        <el-table-column prop="name" label="接口" width="250" />
        <el-table-column prop="path" label="路径" min-width="280" />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.status === 'ok'" type="success" size="small">正常</el-tag>
            <el-tag v-else-if="row.status === 'error'" type="danger" size="small">异常</el-tag>
            <el-tag v-else-if="row.status === 'auth'" type="warning" size="small">需认证</el-tag>
            <el-tag v-else type="info" size="small">待检测</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="response" label="响应" width="120" />
      </el-table>

      <!-- Token 管理 -->
      <el-divider>Token 测试</el-divider>
      <div style="display:flex;gap:10px;align-items:center">
        <el-button type="primary" @click="testLogin">获取测试Token</el-button>
        <el-button @click="testRoutes" :disabled="!testToken">测试线路接口</el-button>
        <el-button @click="testRealtime" :disabled="!testToken">测试实时发车</el-button>
      </div>
      <div v-if="testToken" style="margin-top:12px">
        <el-input v-model="testToken" type="textarea" :rows="2" readonly />
        <div style="margin-top:8px">
          <span style="color:#909399;font-size:13px">Token 有效期：{{ tokenExpiry }}秒</span>
        </div>
      </div>
      <div v-if="testResult" style="margin-top:12px">
        <el-input v-model="testResult" type="textarea" :rows="6" readonly />
      </div>
      <!-- 访问量图表 -->
      <el-divider>访问量统计</el-divider>
      <div style="margin-bottom:12px;display:flex;gap:10px;align-items:center">
        <el-date-picker v-model="statRange" type="daterange" format="YYYY-MM-DD" value-format="YYYY-MM-DD"
          start-placeholder="开始日期" end-placeholder="结束日期" clearable class="monitor-date-range" />
        <el-radio-group v-model="statGroup" @change="loadStats">
          <el-radio value="hour">按小时</el-radio>
          <el-radio value="day">按天</el-radio>
        </el-radio-group>
        <el-button size="small" @click="loadStats">刷新</el-button>
      </div>
      <div style="overflow-x:auto;background:#f8fafc;border-radius:6px;padding:10px">
        <svg :viewBox="'0 0 ' + chartW + ' 220'" :width="chartW" height="220" style="display:block">
          <!-- Y轴参考线 -->
          <line v-for="tick in yTicks" :key="'g'+tick.val" :x1="chartPad.left" :x2="chartW - chartPad.right" :y1="tick.y" :y2="tick.y" stroke="#e4e7ed" stroke-dasharray="4,3" />
          <text v-for="tick in yTicks" :key="'t'+tick.val" :x="chartPad.left - 6" :y="tick.y + 4" text-anchor="end" font-size="10" fill="#909399">{{ tick.val }}</text>
          <!-- 折线 -->
          <polyline :points="linePoints" fill="none" stroke="#409eff" stroke-width="2" stroke-linejoin="round" />
          <!-- 数据点 + 数值 -->
          <g v-for="(p, i) in chartPoints" :key="i">
            <circle :cx="p.x" :cy="p.y" r="4" fill="#409eff" stroke="#fff" stroke-width="1.5" />
            <text :x="p.x" :y="p.y - 10" text-anchor="middle" font-size="11" font-weight="bold" fill="#303133">{{ p.count }}</text>
            <text :x="p.x" :y="chartH - 8" text-anchor="middle" font-size="10" fill="#909399">{{ p.label }}</text>
          </g>
        </svg>
      </div>

      <!-- 调用记录 -->
      <el-divider>API 调用记录</el-divider>
      <div style="margin-bottom:12px;display:flex;gap:10px;align-items:center">
        <el-date-picker v-model="logRange" type="daterange" format="YYYY-MM-DD" value-format="YYYY-MM-DD"
          start-placeholder="开始日期" end-placeholder="结束日期" clearable class="monitor-date-range" />
        <el-input v-model="logEndpoint" placeholder="接口模糊搜索（如 bus-realtime）" clearable size="small" style="width:220px" @keyup.enter="doSearchLogs" />
        <el-button size="small" @click="doSearchLogs">查询</el-button>
      </div>
      <el-table :data="logs" border stripe size="small" style="width:100%" max-height="300">
        <el-table-column prop="created_at" label="时间" width="160" />
        <el-table-column prop="endpoint" label="接口" min-width="250" show-overflow-tooltip />
        <el-table-column prop="method" label="方法" width="70" align="center" />
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="row.status_code < 300 ? 'success' : (row.status_code < 500 ? 'warning' : 'danger')" size="small">{{ row.status_code }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="耗时" width="80" align="right">
          <template #default="{ row }">{{ row.duration_ms }}ms</template>
        </el-table-column>
        <el-table-column prop="client_ip" label="IP" width="130" />
      </el-table>
      <el-pagination
        v-model:current-page="logPage"
        :total="logTotal"
        :page-size="50"
        layout="total, prev, pager, next"
        style="margin-top:12px;justify-content:flex-end"
        @current-change="loadLogs"
      />
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../utils/api'

const healthStatus = ref('')
const healthData = ref({})
const lastCheck = ref('')
const checking = ref(false)
const testToken = ref('')
const tokenExpiry = ref(0)
const testResult = ref('')

const apiTests = ref([
  { name: '健康检查', path: '/api/dispatch/health', status: '', response: '' },
  { name: '登录获取Token', path: '/api/dispatch/login (POST)', status: '', response: '' },
  { name: '线路列表', path: '/api/dispatch/routes', status: '', response: '' },
  { name: '实时发车', path: '/api/dispatch/routes/:id/bus-realtime', status: '', response: '' },
  { name: '线路详情', path: '/api/dispatch/routes/:id/full', status: '', response: '' }
])

const checkHealth = async () => {
  checking.value = true
  try {
    const res = await fetch('/api/dispatch/health')
    const data = await res.json()
    healthStatus.value = data.code === 200 ? 'ok' : 'error'
    healthData.value = data.data || {}
    lastCheck.value = new Date().toLocaleString()
  } catch (e) {
    healthStatus.value = 'error'
    healthData.value = {}
    lastCheck.value = new Date().toLocaleString()
  }
  // Test other endpoints
  await testAllEndpoints()
  checking.value = false
}

const testAllEndpoints = async () => {
  // Login
  try {
    const res = await fetch('/api/dispatch/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: 'dispatch_admin', password: 'DUGkaGS2*EP7akrkYxaqi&' })
    })
    const data = await res.json()
    apiTests.value[1].status = data.code === 200 ? 'ok' : 'error'
    apiTests.value[1].response = data.code === 200 ? 'Token获取成功' : data.message
  } catch (e) {
    apiTests.value[1].status = 'error'
    apiTests.value[1].response = '连接失败'
  }

  // Health
  try {
    const res = await fetch('/api/dispatch/health')
    const data = await res.json()
    apiTests.value[0].status = data.code === 200 ? 'ok' : 'error'
    apiTests.value[0].response = data.code === 200 ? 'OK' : '异常'
  } catch (e) {
    apiTests.value[0].status = 'error'
    apiTests.value[0].response = '连接失败'
  }

  // Routes (no token = 401 expected)
  try {
    const res = await fetch('/api/dispatch/routes')
    const data = await res.json()
    apiTests.value[2].status = data.code === 401 ? 'auth' : (data.code === 200 ? 'ok' : 'error')
    apiTests.value[2].response = data.code === 401 ? '需认证(正常)' : data.code
  } catch (e) {
    apiTests.value[2].status = 'error'
    apiTests.value[2].response = '连接失败'
  }

  // Realtime (no token = 401 expected)
  try {
    const res = await fetch('/api/dispatch/routes/190823233229868/bus-realtime')
    const data = await res.json()
    apiTests.value[3].status = data.code === 401 ? 'auth' : (data.code === 200 ? 'ok' : 'error')
    apiTests.value[3].response = data.code === 401 ? '需认证(正常)' : data.code
  } catch (e) {
    apiTests.value[3].status = 'error'
    apiTests.value[3].response = '连接失败'
  }

  // Full (no token = 401 expected)
  try {
    const res = await fetch('/api/dispatch/routes/190823233229868/full')
    const data = await res.json()
    apiTests.value[4].status = data.code === 401 ? 'auth' : (data.code === 200 ? 'ok' : 'error')
    apiTests.value[4].response = data.code === 401 ? '需认证(正常)' : data.code
  } catch (e) {
    apiTests.value[4].status = 'error'
    apiTests.value[4].response = '连接失败'
  }
}

const testLogin = async () => {
  try {
    const res = await fetch('/api/dispatch/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: 'dispatch_admin', password: 'DUGkaGS2*EP7akrkYxaqi&' })
    })
    const data = await res.json()
    if (data.code === 200) {
      testToken.value = data.data.token
      tokenExpiry.value = data.data.expires_in
      ElMessage.success('Token 获取成功')
    } else {
      ElMessage.error(data.message)
    }
  } catch (e) {
    ElMessage.error('请求失败')
  }
}

const testRoutes = async () => {
  try {
    const res = await fetch('/api/dispatch/routes', {
      headers: { 'Authorization': 'Bearer ' + testToken.value }
    })
    const data = await res.json()
    testResult.value = JSON.stringify(data, null, 2).slice(0, 2000)
  } catch (e) {
    testResult.value = '请求失败: ' + e.message
  }
}

const testRealtime = async () => {
  try {
    const res = await fetch('/api/dispatch/routes/190823233229868/bus-realtime', {
      headers: { 'Authorization': 'Bearer ' + testToken.value }
    })
    const data = await res.json()
    testResult.value = JSON.stringify(data, null, 2).slice(0, 2000)
  } catch (e) {
    testResult.value = '请求失败: ' + e.message
  }
}

// 访问量统计
const _today = new Date().toISOString().slice(0, 10)
const statRange = ref([_today, _today])
const statGroup = ref('hour')
const logStats = ref([])

const statLabel = (time) => {
  return statGroup.value === 'hour' ? time.slice(11, 16) : time.slice(5, 10)
}

// SVG 折线图
const chartH = 220
const chartPad = { top: 25, right: 20, bottom: 35, left: 45 }
const chartW = computed(() => Math.max(600, logStats.value.length * 60))
const chartMax = computed(() => Math.max(...logStats.value.map(s => s.count), 1))
const chartPoints = computed(() => {
  const n = logStats.value.length
  if (!n) return []
  const step = (chartW.value - chartPad.left - chartPad.right) / Math.max(n - 1, 1)
  return logStats.value.map((s, i) => ({
    x: chartPad.left + i * step,
    y: chartPad.top + (1 - s.count / chartMax.value) * (chartH - chartPad.top - chartPad.bottom),
    count: s.count,
    label: statLabel(s.time)
  }))
})
const linePoints = computed(() => chartPoints.value.map(p => `${p.x},${p.y}`).join(' '))
const yTicks = computed(() => {
  const max = chartMax.value
  return [0, Math.round(max / 2), max].map(val => ({
    val,
    y: chartPad.top + (1 - val / max) * (chartH - chartPad.top - chartPad.bottom)
  }))
})

const loadStats = async () => {
  try {
    const params = { group: statGroup.value }
    if (statRange.value && statRange.value.length === 2) {
      params.start_date = statRange.value[0]
      params.end_date = statRange.value[1]
    }
    const res = await fetch('/api/dispatch/logs/stats?' + new URLSearchParams(params), {
      headers: { 'Authorization': 'Bearer ' + testToken.value }
    })
    const data = await res.json()
    if (data.code === 200) logStats.value = data.data.stats
  } catch (e) {}
}

// 调用记录
const logRange = ref(null)
const logEndpoint = ref('')
const logPage = ref(1)
const logTotal = ref(0)
const logs = ref([])

const doSearchLogs = () => {
  logPage.value = 1
  loadLogs()
}

const loadLogs = async () => {
  try {
    const params = { page: logPage.value, page_size: 50 }
    if (logEndpoint.value.trim()) {
      params.endpoint = logEndpoint.value.trim()
    }
    if (logRange.value && logRange.value.length === 2) {
      params.start_date = logRange.value[0]
      params.end_date = logRange.value[1]
    }
    const res = await fetch('/api/dispatch/logs?' + new URLSearchParams(params), {
      headers: { 'Authorization': 'Bearer ' + testToken.value }
    })
    const data = await res.json()
    if (data.code === 200) {
      logs.value = data.data.list
      logTotal.value = data.data.total
    }
  } catch (e) {}
}

const autoGetToken = async () => {
  try {
    const res = await fetch('/api/dispatch/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: 'dispatch_admin', password: 'DUGkaGS2*EP7akrkYxaqi&' })
    })
    const data = await res.json()
    if (data.code === 200) testToken.value = data.data.token
  } catch (e) {}
}

onMounted(async () => {
  checkHealth()
  await autoGetToken()
  loadStats()
  loadLogs()
})
</script>

<style scoped>
:deep(.monitor-date-range) {
  width: 220px !important;
  max-width: 220px !important;
}
:deep(.monitor-date-range .el-range-input) {
  font-size: 12px;
  width: 72px !important;
  min-width: 60px !important;
}
:deep(.monitor-date-range .el-range-separator) {
  width: 20px !important;
  padding: 0 !important;
}
</style>
