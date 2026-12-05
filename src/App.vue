<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import logoUrl from './assets/logo.png'
import { api, errorText, type MountStatus, type RemoteSpec, type SettingsView } from './api'
import RemoteForm from './components/RemoteForm.vue'

const settings = ref<SettingsView | null>(null)
const editing = ref<RemoteSpec | null>(null)
const isNew = ref(false)
const selected = ref<string | null>(null)
const busy = ref<string | null>(null)
const saving = ref(false)
const message = ref<{ kind: 'ok' | 'err' | 'info'; text: string } | null>(null)
const logName = ref<string | null>(null)
const logText = ref('')
const pendingDelete = ref<string | null>(null)
const filter = ref<'all' | 'mounted' | 'error'>('all')

let statusTimer: number | undefined
let logTimer: number | undefined
let deleteTimer: number | undefined
let messageTimer: number | undefined

const remotes = computed(() => settings.value?.remotes ?? [])
const platform = computed(() => settings.value?.platform ?? 'windows')
const winfspOk = computed(() => settings.value?.winfspOk ?? true)
const winfspWarning = computed(
  () => !!settings.value && settings.value.winfspRequired && !settings.value.winfspOk,
)

const counts = computed(() => {
  let mounted = 0
  let error = 0
  for (const remote of remotes.value) {
    const state = statusOf(remote.name)?.state
    if (state === 'mounted') mounted += 1
    else if (state === 'error') error += 1
  }
  return {
    total: remotes.value.length,
    mounted,
    error,
  }
})

const filtered = computed(() => {
  if (filter.value === 'mounted') {
    return remotes.value.filter((remote) => statusOf(remote.name)?.state === 'mounted')
  }
  if (filter.value === 'error') {
    return remotes.value.filter((remote) => statusOf(remote.name)?.state === 'error')
  }
  return remotes.value
})

const selectedRemote = computed(
  () => remotes.value.find((remote) => remote.name === selected.value) ?? null,
)

function notify(kind: 'ok' | 'err' | 'info', text: string) {
  message.value = { kind, text }
  window.clearTimeout(messageTimer)
  messageTimer = window.setTimeout(() => (message.value = null), 6000)
}

function statusOf(name: string): MountStatus | undefined {
  return settings.value?.statuses.find((status) => status.name === name)
}

function stateClass(name: string): string {
  const state = statusOf(name)?.state
  if (state === 'mounted') return 'ok'
  if (state === 'error') return 'err'
  return 'idle'
}

function stateText(name: string): string {
  const state = statusOf(name)?.state
  if (state === 'mounted') return '已挂载'
  if (state === 'error') return '异常'
  return '未挂载'
}

function isMounted(name: string): boolean {
  return statusOf(name)?.state === 'mounted'
}

async function refresh() {
  try {
    settings.value = await api.settings()
    if (selected.value && !remotes.value.some((remote) => remote.name === selected.value)) {
      selected.value = null
    }
  } catch (e) {
    notify('err', `读取配置失败：${errorText(e)}`)
  }
}

async function refreshStatuses() {
  try {
    const list = await api.statuses()
    if (settings.value) settings.value = { ...settings.value, statuses: list }
  } catch {
    /* 后台轮询失败不打扰用户 */
  }
}

function startNew() {
  isNew.value = true
  editing.value = {
    name: '',
    url: '',
    vendor: '',
    user: '',
    mountPoint: platform.value === 'windows' ? 'X:' : '/mnt/remote',
    subPath: '',
    extraFlags: [],
    autoMount: false,
    networkMode: false,
  }
}

function startEdit(remote: RemoteSpec) {
  isNew.value = false
  editing.value = { ...remote, extraFlags: [...remote.extraFlags] }
}

function cancelEdit() {
  editing.value = null
  if (isNew.value) isNew.value = false
}

async function save(spec: RemoteSpec, pass: string | null) {
  saving.value = true
  try {
    const saved = await api.saveRemote({ spec, pass })
    notify('ok', `已保存 ${saved.name}`)
    editing.value = null
    isNew.value = false
    selected.value = saved.name
    await refresh()
  } catch (e) {
    notify('err', `保存失败：${errorText(e)}`)
  } finally {
    saving.value = false
  }
}

async function mount(name: string) {
  busy.value = name
  notify('info', `正在挂载 ${name}…`)
  try {
    const status = await api.mount(name)
    if (status.state === 'mounted') notify('ok', `${name} 已挂载到 ${status.mountPoint}`)
    else notify('err', `${name} 挂载失败：${status.error ?? '未知原因'}`)
    await refresh()
  } catch (e) {
    notify('err', `${name} 挂载失败：${errorText(e)}`)
  } finally {
    busy.value = null
  }
}

async function unmount(name: string) {
  busy.value = name
  try {
    await api.unmount(name)
    notify('ok', `${name} 已卸载`)
    await refresh()
  } catch (e) {
    notify('err', `${name} 卸载失败：${errorText(e)}`)
  } finally {
    busy.value = null
  }
}

function askDelete(name: string) {
  if (pendingDelete.value === name) {
    void doDelete(name)
    return
  }
  pendingDelete.value = name
  notify('info', `再点一次「确认删除」才会移除 ${name}`)
  window.clearTimeout(deleteTimer)
  deleteTimer = window.setTimeout(() => (pendingDelete.value = null), 4000)
}

async function doDelete(name: string) {
  pendingDelete.value = null
  busy.value = name
  try {
    await api.deleteRemote(name)
    notify('ok', `已删除 ${name}`)
    if (editing.value?.name === name) editing.value = null
    if (selected.value === name) selected.value = null
    await refresh()
  } catch (e) {
    notify('err', `删除失败：${errorText(e)}`)
  } finally {
    busy.value = null
  }
}

async function openLog(name: string) {
  logName.value = name
  await loadLog()
}

async function loadLog() {
  if (!logName.value) return
  try {
    logText.value = await api.logTail(logName.value, 200)
  } catch (e) {
    logText.value = errorText(e)
  }
}

function closeLog() {
  logName.value = null
  logText.value = ''
}

async function toggleAutostart() {
  if (!settings.value) return
  try {
    settings.value = await api.setAutostart(!settings.value.autostart)
    notify('ok', settings.value.autostart ? '已开启开机自启（开机后缩在托盘）' : '已关闭开机自启')
  } catch (e) {
    notify('err', `设置自启失败：${errorText(e)}`)
  }
}

async function toggleAutoRemount() {
  if (!settings.value) return
  try {
    settings.value = await api.setAutoRemount(!settings.value.autoRemount)
    notify('ok', settings.value.autoRemount ? '已开启掉线自动重挂' : '已关闭掉线自动重挂')
  } catch (e) {
    notify('err', `设置失败：${errorText(e)}`)
  }
}

async function openDataDir() {
  try {
    await api.openDataDir()
  } catch (e) {
    notify('err', errorText(e))
  }
}

onMounted(async () => {
  await refresh()
  statusTimer = window.setInterval(refreshStatuses, 4000)
  logTimer = window.setInterval(() => {
    if (logName.value) void loadLog()
  }, 2500)
})

onBeforeUnmount(() => {
  window.clearInterval(statusTimer)
  window.clearInterval(logTimer)
  window.clearTimeout(deleteTimer)
  window.clearTimeout(messageTimer)
})
</script>

<template>
  <div class="app">
    <header class="app-header">
      <div class="brand">
        <img class="brand-logo" :src="logoUrl" alt="ylrclone" />
        <div class="brand-text">
          <div class="brand-title">ylrclone</div>
          <div class="brand-sub">WebDAV → 本地磁盘</div>
        </div>
      </div>

      <div class="header-status">
        <span class="chip" :class="settings?.rcloneFound ? 'ok' : 'err'">
          <span class="dot" />rclone {{ settings?.rcloneVersion || '未找到' }}
        </span>
        <span v-if="settings?.winfspRequired" class="chip" :class="winfspOk ? 'ok' : 'err'">
          <span class="dot" />WinFsp {{ winfspOk ? '已就绪' : '未安装' }}
        </span>
      </div>

      <div class="header-actions">
        <button
          class="switch"
          :class="{ on: settings?.autoRemount }"
          :title="settings?.autoRemount ? '进程意外退出会自动重挂' : '已关闭自动重挂'"
          @click="toggleAutoRemount"
        >
          <span class="switch-track"><span class="switch-thumb" /></span>
          <span>掉线重挂</span>
        </button>
        <button
          class="switch"
          :class="{ on: settings?.autostart }"
          :title="settings?.autostart ? '开机后自动缩到托盘' : '开机不自动启动'"
          @click="toggleAutostart"
        >
          <span class="switch-track"><span class="switch-thumb" /></span>
          <span>开机自启</span>
        </button>
        <button class="btn sm ghost" @click="openDataDir">数据目录</button>
      </div>
    </header>

    <div v-if="winfspWarning" class="banner">
      <span class="dot" />
      <span>
        Windows 上挂载需要先安装 WinFsp（免费开源）：
        <a href="https://winfsp.dev/rel/" target="_blank" rel="noreferrer">winfsp.dev/rel</a>
        —— 装完重开本程序即可。
      </span>
    </div>

    <div class="statbar">
      <div class="stat-tile">
        <b>{{ counts.total }}</b>
        <span>挂载项</span>
      </div>
      <div class="stat-tile ok">
        <b>{{ counts.mounted }}</b>
        <span>已挂载</span>
      </div>
      <div class="stat-tile" :class="{ err: counts.error > 0 }">
        <b>{{ counts.error }}</b>
        <span>异常</span>
      </div>

      <span class="grow" />

      <div class="filters">
        <button class="filter" :class="{ active: filter === 'all' }" @click="filter = 'all'">
          全部
        </button>
        <button
          class="filter"
          :class="{ active: filter === 'mounted' }"
          @click="filter = 'mounted'"
        >
          已挂载
        </button>
        <button class="filter" :class="{ active: filter === 'error' }" @click="filter = 'error'">
          异常
        </button>
      </div>
      <button class="btn primary" @click="startNew">＋ 新建挂载</button>
    </div>

    <main class="app-main">
      <section class="list-col">
        <div class="card list-panel">
          <article
            v-for="remote in filtered"
            :key="remote.name"
            class="remote-row"
            :class="[stateClass(remote.name), { selected: selected === remote.name }]"
            @click="selected = remote.name"
          >
            <span class="row-bar" />

            <div class="row-main">
              <div class="row-title">
                <span class="status-pill" :class="stateClass(remote.name)">
                  <span class="dot" />{{ stateText(remote.name) }}
                </span>
                <span class="remote-name">{{ remote.name }}</span>
                <span v-if="remote.autoMount" class="tag">自启</span>
                <span v-if="statusOf(remote.name)?.pid" class="tag muted">
                  PID {{ statusOf(remote.name)?.pid }}
                </span>
              </div>

              <div class="row-sub">
                <span class="remote-target">
                  <span class="mono strong">{{ remote.mountPoint }}</span>
                  <span class="arrow">←</span>
                  <span class="mono">{{ remote.name }}:{{ remote.subPath }}</span>
                </span>
                <span class="remote-url">{{ remote.url }}</span>
              </div>

              <div v-if="statusOf(remote.name)?.error" class="remote-error">
                {{ statusOf(remote.name)?.error }}
              </div>
            </div>

            <div class="remote-actions" @click.stop>
              <button
                v-if="!isMounted(remote.name)"
                class="btn primary sm"
                :disabled="busy === remote.name"
                @click="mount(remote.name)"
              >
                <span v-if="busy === remote.name" class="spin" />
                {{ busy === remote.name ? '挂载中…' : '挂载' }}
              </button>
              <button v-else class="btn sm" :disabled="busy === remote.name" @click="unmount(remote.name)">
                <span v-if="busy === remote.name" class="spin" />
                卸载
              </button>
              <button class="btn sm ghost" @click="startEdit(remote)">编辑</button>
              <button class="btn sm ghost" @click="openLog(remote.name)">日志</button>
              <button
                class="btn sm danger"
                :disabled="busy === remote.name"
                @click="askDelete(remote.name)"
              >
                {{ pendingDelete === remote.name ? '确认删除' : '删除' }}
              </button>
            </div>
          </article>

          <div v-if="filtered.length === 0" class="empty-state">
            <template v-if="counts.total === 0">
              <div class="empty-icon">＋</div>
              <b>还没有挂载项</b>
              <span>点「＋ 新建挂载」，填入 WebDAV 地址和挂载点就能用。</span>
              <button class="btn primary" @click="startNew">新建第一个挂载</button>
            </template>
            <template v-else>
              <div class="empty-icon">⌕</div>
              <b>这个筛选下没有内容</b>
              <span>切回「全部」看看其它挂载项。</span>
            </template>
          </div>

          <button class="add-row" @click="startNew">
            <span class="add-plus">＋</span>
            <span>新建挂载</span>
          </button>
        </div>
      </section>

      <aside class="side-col">
        <RemoteForm
          v-if="editing"
          :model-value="editing"
          :is-new="isNew"
          :platform="platform"
          :saving="saving"
          @submit="save"
          @cancel="cancelEdit"
        />

        <div v-else-if="selectedRemote" class="card panel">
          <div class="panel-head">
            <div class="panel-title">{{ selectedRemote.name }}</div>
            <span class="status-pill" :class="stateClass(selectedRemote.name)">
              <span class="dot" />{{ stateText(selectedRemote.name) }}
            </span>
          </div>

          <dl class="kv">
            <dt>挂载点</dt>
            <dd class="mono strong">{{ selectedRemote.mountPoint }}</dd>
            <dt>远端路径</dt>
            <dd class="mono">{{ selectedRemote.name }}:{{ selectedRemote.subPath }}</dd>
            <dt>开机挂载</dt>
            <dd>{{ selectedRemote.autoMount ? '开' : '关' }}</dd>
            <dt>网络模式</dt>
            <dd>{{ selectedRemote.networkMode ? '开' : '关' }}</dd>
            <dt>账号</dt>
            <dd>{{ selectedRemote.user || '—' }}</dd>
            <dt>类型</dt>
            <dd>WebDAV{{ selectedRemote.vendor ? ` · ${selectedRemote.vendor}` : '' }}</dd>
            <dt>服务器</dt>
            <dd class="break">{{ selectedRemote.url }}</dd>
          </dl>

          <div v-if="selectedRemote.extraFlags.length" class="flags">
            <div class="flags-title">额外参数</div>
            <code v-for="flag in selectedRemote.extraFlags" :key="flag">{{ flag }}</code>
          </div>

          <div v-if="statusOf(selectedRemote.name)?.error" class="remote-error">
            {{ statusOf(selectedRemote.name)?.error }}
          </div>

          <div class="panel-actions">
            <button
              v-if="!isMounted(selectedRemote.name)"
              class="btn primary"
              :disabled="busy === selectedRemote.name"
              @click="mount(selectedRemote.name)"
            >
              挂载
            </button>
            <button
              v-else
              class="btn"
              :disabled="busy === selectedRemote.name"
              @click="unmount(selectedRemote.name)"
            >
              卸载
            </button>
            <button class="btn ghost" @click="startEdit(selectedRemote)">编辑</button>
            <button class="btn ghost" @click="openLog(selectedRemote.name)">日志</button>
          </div>
        </div>

        <div v-else class="card panel guide">
          <div class="panel-head">
            <div class="panel-title">使用指南</div>
          </div>

          <ol class="steps">
            <li :class="{ done: winfspOk }">
              <b>装 WinFsp</b>
              <span>{{ winfspOk ? '已就绪' : 'Windows 挂载的前置依赖，去 winfsp.dev 装一下' }}</span>
            </li>
            <li :class="{ done: counts.total > 0 }">
              <b>新建挂载</b>
              <span>填 WebDAV 地址、账号密码，挂载点写个空闲盘符</span>
            </li>
            <li :class="{ done: counts.mounted > 0 }">
              <b>点挂载</b>
              <span>挂上后资源管理器里就是一块本地盘</span>
            </li>
          </ol>

          <div class="panel-actions">
            <button class="btn ghost" @click="openDataDir">打开数据目录</button>
          </div>

          <p class="panel-tip">
            启动后程序直接缩在托盘，点托盘图标才能打开窗口；关闭窗口也只缩回托盘，挂载不会断。
          </p>

          <div class="tip-box">
            <div class="tip-title">托盘里能干什么</div>
            <ul class="tip-list">
              <li>左键点托盘图标 → 打开窗口</li>
              <li>右键菜单 → 直接挂载 / 卸载</li>
              <li>「退出」会断开全部挂载</li>
            </ul>
          </div>
        </div>
      </aside>
    </main>

    <footer class="statusbar">
      <span v-if="message" class="msg" :class="message.kind">
        <span class="dot" />{{ message.text }}
      </span>
      <span v-else class="msg info">就绪</span>
      <span class="grow" />
      <span class="muted">{{ counts.mounted }}/{{ counts.total }} 已挂载</span>
      <button class="btn sm ghost" @click="api.hideWindow()">隐藏到托盘</button>
    </footer>

    <div v-if="logName" class="drawer">
      <div class="drawer-head">
        <span>日志 · {{ logName }}</span>
        <span class="grow" />
        <button class="btn sm ghost" @click="loadLog">刷新</button>
        <button class="btn sm ghost" @click="closeLog">关闭</button>
      </div>
      <pre class="log-body">{{ logText || '（暂无日志）' }}</pre>
    </div>
  </div>
</template>
