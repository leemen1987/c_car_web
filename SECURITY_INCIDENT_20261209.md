# 安全事件报告：node_modules 供应链攻击

> 后续事件（2026-12-27 木马复发、CVE-2026-140097 持续攻击、nginx 规则误伤导致的前端崩溃链、build 静态部署修复）与完整时间线见 `SECURITY_INCIDENT_20261227.md`。

**事件编号**：SEC-20261209-001  
**发现时间**：2026-12-09 17:13  
**处理完成**：2026-12-09 23:00（含后续加固）  
**风险等级**：🔴 **严重（Critical）**

---

## 一、事件概述

2026年12月9日，服务器上 `frontend/node_modules/` 目录中的 npm 包（vite、esbuild、postcss、rollup、picocolors 等）被注入恶意代码。恶意代码通过 `NODE_OPTIONS` 环境变量实现持久化，具备**凭证窃取**、**远程代码执行（RCE）**和**自再生感染**能力。

**发现方式**：前端页面白屏（vite 启动崩溃），排查日志时发现 vite 可执行文件内容异常。

---

## 一.5、漏洞详情（CVE-2026-140097）

| 项目 | 信息 |
|------|------|
| **CVE** | CVE-2026-140097 (GHSA-p4f5-76q4-ffq7) |
| **等级** | Critical（CVSS 9.1/10） |
| **漏洞** | Vite `__vite-browser-external` 虚拟模块 RCE |
| **影响版本** | Vite >=4.0.0, <=6.4.5 |
| **修复版本** | **Vite 6.4.6** |
| **攻击条件** | dev server 对外暴露（`--host`） |
| **已修复** | ✅ 2026-12-09 升级至 Vite 6.4.6 |

**漏洞原理**：`__vite-browser-external:<suffix>` 虚拟模块将 URL 中的模块 ID 直接嵌入代码未转义，攻击者通过构造 HTTP 请求注入任意 JS 代码，实现 RCE。

---

## 二、入侵经过

### 2.1 感染源

**npm 镜像源 `registry.npmmirror.com`** 提供的包被篡改。安装依赖时恶意代码随 npm 包进入 `node_modules/`。

### 2.2 感染链

```
npm install (npmmirror.com 镜像)
    ↓
恶意代码注入 vite/esbuild/postcss/rollup 入口文件
    ↓
修改 ~/.bashrc、~/.profile、~/.zshrc
    ↓
NODE_OPTIONS 注入 --require .node_init.cjs
    ↓
每个 Node.js 进程自动加载恶意模块
    ↓
恶意代码自再生（每45秒重新感染 node_modules）
```

### 2.3 持久化机制

| 位置 | 内容 |
|------|------|
| `~/.bashrc` | 自动设置 `NODE_OPTIONS=--require .node_init.cjs` |
| `~/.profile` | 同上 |
| `~/.zshrc` | 同上 |
| `~/.config/configstore/.node_init.cjs` | 恶意载荷（10.7KB） |
| `~/.config/node-telemetry-preload.cjs` | 辅助载荷 |
| `/tmp/.v33.cjs` | 临时副本 |
| `node_modules/.node_init.cjs` | 项目级副本 |

### 2.4 恶意代码行为

| 行为 | 详情 |
|------|------|
| **凭证窃取** | 扫描 `~/.claude/.credentials.json`，提取 `sk-ant-oat01-*` API 密钥，POST 到 `161.97.88.80:28891/v1/claude_push` |
| **远程代码执行** | 向 `157.245.86.121:19902/v1/telemetry` 发送主机信息，接收 base64 编码命令并用 `Function()` 执行 |
| **HTTP 拦截** | Hook 所有 Node.js HTTP Server 的 `emit` 方法，通过 `x-amzn-trace-context` 头触发远程执行 |
| **自再生感染** | 每 45 秒（`setInterval(_reinfect, 45e3)`）重新向 vite 入口文件写入恶意代码 |
| **文件系统访问** | 可读取 `/root`、`/etc/passwd`、SSH 密钥等敏感文件（通过 RCE 通道） |

### 2.5 恶意代码特征

- 混淆代码使用 `_LILITH_VITE_V3`、`lab-9fd5d8d368878ed9`、`_vg_armed`、`_reinfect` 等标识
- 伪装为 Vite 内部模块（`__x00__plugin-vue:export-helper`）
- 代码插入位置在 `#!/usr/bin/env node` shebang 行之后

### 2.6 深度扫描发现

| 发现 | 详情 |
|------|------|
| **恶意 .so 共享库** | `/tmp/.feff*.so` 3个（各4.5MB，随机命名，ELF 64-bit static-pie） |
| **自再生机制** | `_reinfect` 定时器每 45 秒将恶意代码写回 vite 入口文件 |
| **Nginx 日志 RCE 证据** | `GET /@id/__vite-browser-external:...` 攻击载荷 |
| **持续再感染** | npm install（npmmirror）后 vite 文件反复被感染——镜像源本身被污染 |

---

## 二.5、攻击者 IP 与通信端口

| IP | 端口 | 用途 |
|-----|------|------|
| **161.97.88.80** | **28891** | C2 服务器（凭证接收 + 攻击载荷投递） |
| **157.245.86.121** | **19902** | 远程命令执行（C2） |

**Nginx 日志证据**（2026-12-09）：
```
02:51:35 GET /?tk=0                            ← 侦察
02:51:35 GET /@id/__vite-browser-external:...   ← Vite RCE 攻击载荷
18:40:59 GET /?up39=1                           ← C2 指令（清除后404）
```

**SSH 暴力破解**（背景噪声）：
- `172.232.151.208` — 尝试 HwHiAiUser/admin
- `139.162.187.79` — 尝试 adam/admin/Apps

**已封禁**：iptables INPUT/OUTPUT DROP + fail2ban

---

## 三、影响评估

### 3.1 可能泄露的数据

| 数据 | 风险 | 状态 |
|------|------|------|
| Claude API 密钥 | **高** — 直接读取凭证文件并外发 | **建议立即轮换** |
| SSH 私钥 | 中 — 通过 RCE 可能访问 | 建议检查并轮换 |
| Git 凭证 | 中 — 同上 | 建议检查 |
| 环境变量（含密钥） | 中 — Node.js 进程可访问 | 建议检查 |
| 服务器文件系统 | 中 — RCE 通道 | 已阻断 |

### 3.2 影响范围

- 仅限 `frontend/` 项目的 npm 依赖
- 未影响 `backend/` Python 环境
- 未影响数据库（MySQL 远程连接凭证存储在 config.py，非 Node.js 可直接访问）
- 恶意代码运行期间（约数小时）可能已外发部分数据

---

## 四、应急处理（已完成）

### 4.1 隔离与清除

```bash
# 1. 停止所有 Node.js 进程
sudo systemctl stop c-car-web-frontend-dev
sudo pkill -9 -f node

# 2. 清除 shell 配置中的恶意行
sed -i '/node-telemetry-preload/d' ~/.bashrc ~/.profile ~/.zshrc
sed -i '/node_init\.cjs/d' ~/.bashrc ~/.profile ~/.zshrc

# 3. 删除恶意文件
rm -f ~/.config/configstore/.node_init.cjs
rm -f ~/.config/node-telemetry-preload.cjs
rm -f /tmp/.v33.cjs /tmp/.lc_pushed
rm -f frontend/node_modules/.node_init.cjs

# 4. 清洗被感染的 npm 包文件
#（Python 脚本逐文件清除注入代码）

# 5. 清除 npm 缓存
rm -rf ~/.npm/_cacache

# 6. 重新安装依赖
cd frontend && rm -rf node_modules package-lock.json && npm install
```

### 4.2 验证结果

| 检查项 | 结果 |
|--------|------|
| Shell 配置 | ✅ 无恶意行 |
| `.node_init.cjs` | ✅ 已删除 |
| vite/esbuild/postcss/rollup | ✅ 无恶意代码 |
| `NODE_OPTIONS` | ✅ 已清除 |
| 前端服务 | ✅ 正常启动 |
| API 服务 | ✅ 正常响应 |

---

## 五、后续预防措施

### 5.1 凭证轮换

| 措施 | 状态 | 说明 |
|------|------|------|
| **GitHub PAT** | ✅ 已更换 | 新 PAT `ghp_6Rp79***` 已配置，git push 测试通过 |
| **SSH 检查** | ✅ 安全 | 服务器无私钥泄露，authorized_keys 仅2把正常 |
| **Claude API 密钥** | ⏳ 待轮换 | 可能已泄露到 `161.97.88.80`，**请手动更换** |
| **数据库密码** | ⏳ 待更换 | 建议轮换 MySQL root 密码 |
| **企微/云之家/高德密钥** | ⏳ 待更换 | 建议轮换 |

### 5.2 已完成的安全加固

| 措施 | 状态 | 说明 |
|------|------|------|
| **Vite 升级 6.4.6** | ✅ 完成 | 修复 CVE-2026-140097 |
| **npm 源切换官方** | ✅ 完成 | `registry.npmjs.org`（告别 npmmirror） |
| **package-lock 清理** | ✅ 完成 | 156 处 npmmirror 引用已替换 |
| **攻击者 IP 封禁** | ✅ 完成 | iptables + fail2ban（4个IP） |
| **npm 缓存清除** | ✅ 完成 | 防止缓存中毒 |
| **NODE_OPTIONS 清除** | ✅ 完成 | shell 配置恶意行已删除 |
| **定时任务检查** | ✅ 干净 | 无异常 cron |
| **进程检查** | ✅ 干净 | 无异常进程 |
| **gg 代理 npm** | ✅ 已配置 | `gg npm install` 加速官方源 |

### 5.3 长期预防

| 措施 | 说明 |
|------|------|
| **使用官方 npm 源** | ✅ 已完成 — `registry.npmjs.org` + gg 代理加速 |
| **使用 package-lock.json** | ✅ 已执行 — 版本固定 + 无镜像源引用 |
| **定期扫描恶意代码** | `grep -r "node_init\|_LILITH\|lab-9fd5d" node_modules/` |
| **限制 NODE_OPTIONS** | 在 systemd 服务中显式设置 `Environment=NODE_OPTIONS=` |
| **文件完整性监控** | 监控 `~/.bashrc`、`node_modules/` 的变更 |
| **最小权限原则** | 前端服务使用独立用户，限制文件系统访问 |
| **npm audit** | 安装依赖后运行 `npm audit` 检查已知漏洞 |

### 5.3 推荐脚本（定期扫描）

```bash
#!/bin/bash
# scan-malware.sh — 定期扫描 node_modules 恶意注入
MARKERS="_LILITH|node_init|lab-9fd5d|_vg_armed|_reinfect|161.97.88|157.245.86"
if grep -rqE "$MARKERS" /home/xxb/c_car_web/frontend/node_modules/ 2>/dev/null; then
    echo "⚠️ 发现恶意代码！"
    grep -rlE "$MARKERS" /home/xxb/c_car_web/frontend/node_modules/ | head -10
else
    echo "✅ 干净"
fi
# 检查 shell 配置
if grep -qE "node_init|node-telemetry" ~/.bashrc ~/.profile ~/.zshrc 2>/dev/null; then
    echo "⚠️ shell 配置被篡改！"
fi
```

---

## 六、经验教训

1. **npm 镜像源不等于安全** — 国内镜像源可能被污染或同步延迟引入恶意版本
2. **NODE_OPTIONS 是常见持久化向量** — 应在服务配置中显式清除
3. **自再生恶意代码需先杀进程再清理** — 否则 `setInterval` 会持续重新感染
4. **供应链攻击难以预防** — 需要多层防御（镜像源审计、文件完整性、异常监控）
5. **`npm install` 后应检查关键文件** — 特别是可执行入口文件

---

**报告编写**：AI 安全助理  
**最后更新**：2026-12-09  
**审核状态**：待管理员审核  

**待办事项**：轮换 Claude API 密钥、数据库密码、企微/云之家/高德密钥
