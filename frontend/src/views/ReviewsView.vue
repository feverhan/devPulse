<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { repoApi, reviewApi } from '@/api'
import type { CodeReview, Repo, ReviewTask } from '@/api/types'
import { formatDateTime } from '@/utils/format'

const router = useRouter()
const loading = ref(false)
const running = ref(false)
const tasks = ref<ReviewTask[]>([])
const rows = ref<CodeReview[]>([])
const repos = ref<Repo[]>([])

const repoId = ref<number | null>(null)

let timer: number | undefined

const TASK_STATUS: Record<string, string> = {
  pending: '排队中',
  running: '审核中',
  done: '已完成',
  failed: '失败',
  cancelled: '已取消',
}
const TASK_STATUS_CLASS: Record<string, string> = {
  pending: 'tag-muted',
  running: 'tag-accent',
  done: 'tag-success',
  failed: 'tag-danger',
  cancelled: 'tag-muted',
}
function taskLight(status: string): string {
  if (status === 'running') return 'is-cyan'
  if (status === 'done') return ''
  if (status === 'failed') return 'is-red'
  return 'is-violet'
}

function taskProgress(row: ReviewTask): number {
  const total = row.total || row.limit || 1
  return Math.min(100, Math.round((row.processed / total) * 100))
}

const activeTasks = computed(() =>
  tasks.value.filter((item) => item.status === 'pending' || item.status === 'running'),
)

async function loadTasks() {
  tasks.value = await reviewApi.listTasks()
}

async function loadReviews() {
  rows.value = await reviewApi.list({ repo_id: repoId.value })
}

async function load() {
  loading.value = true
  try {
    await Promise.all([loadTasks(), loadReviews()])
  } finally {
    loading.value = false
  }
}

function ensurePolling() {
  if (timer) return
  timer = window.setInterval(async () => {
    await loadTasks()
    if (!activeTasks.value.length) {
      await loadReviews()
      stopPolling()
    }
  }, 3000)
}

function stopPolling() {
  if (timer) {
    window.clearInterval(timer)
    timer = undefined
  }
}

async function createReview(onlyNew: boolean, count: number) {
  if (!repoId.value) return
  running.value = true
  try {
    await reviewApi.createTask({
      repo_id: repoId.value,
      limit: count,
      only_new: onlyNew,
    })
    ElMessage.success(onlyNew ? '审查任务已创建' : `已创建最近 ${count} 个提交的复查任务`)
    await loadTasks()
    ensurePolling()
  } finally {
    running.value = false
  }
}

function runNew() {
  void createReview(true, 10)
}

function runRecent(command: string) {
  const count = Number(command)
  if (Number.isFinite(count) && count > 0) {
    void createReview(false, count)
  }
}

async function cancel(task: ReviewTask) {
  await reviewApi.cancelTask(task.id)
  ElMessage.success('已取消')
  await loadTasks()
}

async function openDetail(row: CodeReview) {
  await router.push({ name: 'review-detail', params: { id: row.id } })
}

async function remove(row: CodeReview) {
  await ElMessageBox.confirm(`确认删除对提交 ${row.short_sha} 的审查记录？`, '删除审查记录', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消',
  })
  await reviewApi.remove(row.id)
  ElMessage.success('已删除')
  await loadReviews()
}

onMounted(async () => {
  repos.value = await repoApi.list()
  await load()
  if (activeTasks.value.length) ensurePolling()
})

onBeforeUnmount(stopPolling)
</script>

<template>
  <div>
    <div class="toolbar">
      <div class="toolbar-filters">
        <span class="toolbar-label">仓库</span>
        <el-select v-model="repoId" placeholder="选择仓库" style="width: 220px">
          <el-option v-for="item in repos" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
      </div>
      <div class="toolbar-actions">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-dropdown
          split-button
          type="primary"
          :disabled="!repoId || running"
          @click="runNew"
          @command="runRecent"
        >
          {{ running ? '正在创建…' : '审查新提交' }}
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="5">复查最近 5 个提交</el-dropdown-item>
              <el-dropdown-item command="10">复查最近 10 个提交</el-dropdown-item>
              <el-dropdown-item command="20">复查最近 20 个提交</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </div>

    <section class="panel panel-pad" style="margin-bottom: 14px">
      <h3 class="panel-title">审查任务</h3>
      <div class="table-scroll">
      <el-table v-loading="loading" :data="tasks" style="width: 100%; min-width: 900px">
        <el-table-column label="仓库" width="160">
          <template #default="{ row }">
            <span class="tag tag-platform">{{ row.repo_name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <span class="tag" :class="TASK_STATUS_CLASS[row.status] ?? 'tag-muted'">
              <span class="status-light" :class="taskLight(row.status)" />
              {{ TASK_STATUS[row.status] ?? row.status }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="进度" width="170">
          <template #default="{ row }">
            <div class="scan-bar">
              <div class="scan-bar__fill" :style="{ width: `${taskProgress(row)}%` }" />
            </div>
            <div class="scan-readout" style="margin-top: 6px">
              {{ row.processed }} / {{ row.total || row.limit }}
            </div>
          </template>
        </el-table-column>
        <el-table-column label="问题" width="80">
          <template #default="{ row }">
            <span class="num" :class="{ 'delta-plus': row.finding_count > 0 }">{{ row.finding_count }}</span>
          </template>
        </el-table-column>
        <el-table-column label="说明" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="table-subject is-muted">{{ row.message || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="160">
          <template #default="{ row }">
            <span class="num">{{ formatDateTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.status === 'pending' || row.status === 'running'"
              link
              type="danger"
              @click="cancel(row)"
            >
              取消
            </el-button>
            <span v-else class="table-subject is-muted">—</span>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty-hint">暂无数据</div>
        </template>
      </el-table>
      </div>
    </section>

    <section class="panel">
      <div class="table-scroll">
      <el-table v-loading="loading" :data="rows" style="width: 100%; min-width: 980px">
        <el-table-column label="仓库" width="150">
          <template #default="{ row }">
            <span class="tag tag-platform">{{ row.repo_name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="提交" min-width="280">
          <template #default="{ row }">
            <div class="table-subject">{{ row.commit_subject || '—' }}</div>
            <div class="table-subject is-muted mono">{{ row.short_sha }}</div>
          </template>
        </el-table-column>
        <el-table-column label="问题" width="80">
          <template #default="{ row }">
            <span class="num" :class="{ 'delta-plus': row.finding_count > 0 }">{{ row.finding_count }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <span
              class="tag"
              :class="row.status === 'completed' ? 'tag-success' : row.status === 'failed' ? 'tag-danger' : 'tag-muted'"
            >
              {{ row.status === 'completed' ? '已审查' : row.status === 'failed' ? '失败' : '已跳过' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="模型" width="130">
          <template #default="{ row }">
            <span class="table-subject is-muted">{{ row.model || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="审查时间" width="160">
          <template #default="{ row }">
            <span class="num">{{ formatDateTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">查看</el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty-hint">暂无数据</div>
        </template>
      </el-table>
      </div>
    </section>

  </div>
</template>

<style scoped>
.toolbar-label {
  color: var(--hud-text-mute);
  font-size: 12px;
  letter-spacing: 0.08em;
}

.toolbar-actions :deep(.el-dropdown) {
  display: inline-flex;
}

.toolbar-actions :deep(.el-dropdown__caret-button) {
  border-left-color: rgba(2, 6, 23, 0.35);
}

.table-scroll {
  overflow-x: auto;
}

@media (max-width: 720px) {
  .toolbar-filters,
  .toolbar-actions {
    width: 100%;
  }

  .toolbar-actions {
    margin-left: 0;
  }

  .toolbar-actions :deep(.el-dropdown) {
    flex: 1;
  }
}
</style>
