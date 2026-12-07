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
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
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

onMounted(() => {
  checkHealth()
})
</script>
