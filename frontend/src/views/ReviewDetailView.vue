<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Promotion } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { reviewApi } from '@/api'
import type { CodeReview, ReviewFinding } from '@/api/types'
import { formatDateTime } from '@/utils/format'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const review = ref<CodeReview | null>(null)
const loadError = ref('')
const pushingFinding = ref<number | null>(null)
const pushingAll = ref(false)

const SEVERITY_LABEL: Record<string, string> = { high: '严重', medium: '一般', low: '轻微' }
const SEVERITY_CLASS: Record<string, string> = {
  high: 'tag-danger',
  medium: 'tag-accent',
  low: 'tag-muted',
}
const FINDING_STATUS: Record<string, string> = {
  pending: '待推送',
  created: '已推送',
  ignored: '已忽略',
  failed: '推送失败',
}

const pushableCount = computed(
  () => review.value?.findings.filter((item) => item.status === 'pending' || item.status === 'failed').length ?? 0,
)

const failedCount = computed(
  () => review.value?.findings.filter((item) => item.status === 'failed').length ?? 0,
)

function findingText(finding: ReviewFinding): string {
  return finding.detail.split('\n\n推送失败：', 1)[0].trim()
}

function findingError(finding: ReviewFinding): string {
  const parts = finding.detail.split('\n\n推送失败：')
  return parts.length > 1 ? parts.slice(1).join('\n\n推送失败：').trim() : ''
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    review.value = await reviewApi.get(Number(route.params.id))
  } catch {
    review.value = null
    loadError.value = '审查记录不存在或无法读取'
  } finally {
    loading.value = false
  }
}

async function pushOne(finding: ReviewFinding) {
  pushingFinding.value = finding.id
  try {
    const result = await reviewApi.pushFinding(finding.id)
    if (result.created) {
      ElMessage.success('Issue 已推送')
    } else {
      ElMessage.error(result.error || 'Issue 推送失败')
    }
    await load()
  } finally {
    pushingFinding.value = null
  }
}

async function pushAll() {
  if (!review.value) return
  pushingAll.value = true
  try {
    const result = await reviewApi.pushIssues(review.value.id)
    if (result.created) {
      ElMessage.success(`已推送 ${result.created} 个 Issue`)
    }
    const error = result.errors?.[0]?.message || result.error
    if (error) ElMessage.error(error)
    await load()
  } finally {
    pushingAll.value = false
  }
}

async function ignore(finding: ReviewFinding) {
  await reviewApi.ignoreFinding(finding.id)
  await load()
}

function back() {
  router.push({ name: 'reviews' })
}

onMounted(load)
</script>

<template>
  <div class="review-page" v-loading="loading">
    <div class="detail-toolbar">
      <el-button :icon="ArrowLeft" link @click="back">代码审查</el-button>
      <el-button
        v-if="pushableCount > 0"
        type="primary"
        :icon="Promotion"
        :loading="pushingAll"
        @click="pushAll"
      >
        {{ failedCount ? `推送待处理 Issue（${pushableCount}）` : `推送全部 Issue（${pushableCount}）` }}
      </el-button>
    </div>

    <div v-if="loadError" class="detail-empty">
      <span>{{ loadError }}</span>
      <el-button @click="back">返回代码审查</el-button>
    </div>

    <template v-else-if="review">
      <header class="review-hero">
        <div class="review-kicker">
          <span class="tag tag-platform">{{ review.repo_name }}</span>
          <a
            v-if="review.commit_url"
            class="commit-link mono"
            :href="review.commit_url"
            target="_blank"
            rel="noreferrer"
          >
            {{ review.short_sha }}
          </a>
          <span v-else class="mono">{{ review.short_sha }}</span>
        </div>
        <h1>{{ review.commit_subject || review.short_sha }}</h1>
        <div class="review-meta">
          <span v-if="review.author_name">{{ review.author_name }}</span>
          <span>{{ review.model || '未知模型' }}</span>
          <span>{{ formatDateTime(review.created_at) }}</span>
          <span>{{ review.finding_count }} 个问题</span>
        </div>
      </header>

      <section class="findings">
        <div v-if="!review.findings.length" class="detail-empty">
          {{ review.message || '未发现明显质量问题' }}
        </div>

        <article v-for="(item, index) in review.findings" :key="item.id" class="finding-section">
          <header class="finding-head">
            <span class="finding-index mono">{{ String(index + 1).padStart(2, '0') }}</span>
            <div class="finding-title-wrap">
              <div class="finding-tags">
                <span class="tag" :class="SEVERITY_CLASS[item.severity] ?? 'tag-muted'">
                  {{ SEVERITY_LABEL[item.severity] ?? item.severity }}
                </span>
                <span v-if="item.category" class="tag tag-muted">{{ item.category }}</span>
              </div>
              <h2>{{ item.title }}</h2>
            </div>
          </header>

          <div v-if="item.file_path" class="finding-path mono">
            {{ item.file_path }}<span v-if="item.line">:{{ item.line }}</span>
          </div>

          <p class="finding-detail">{{ findingText(item) || item.title }}</p>

          <div v-if="findingError(item)" class="finding-error">
            <strong>推送错误</strong>
            <span>{{ findingError(item) }}</span>
          </div>

          <footer class="finding-foot">
            <span
              class="tag"
              :class="
                item.status === 'created'
                  ? 'tag-success'
                  : item.status === 'failed'
                    ? 'tag-danger'
                    : 'tag-muted'
              "
            >
              {{ FINDING_STATUS[item.status] ?? item.status }}
            </span>
            <a v-if="item.issue_url" :href="item.issue_url" target="_blank" rel="noreferrer">
              Issue #{{ item.issue_number }}
            </a>
            <div class="finding-actions">
              <el-button
                v-if="item.status === 'pending'"
                type="primary"
                :icon="Promotion"
                :loading="pushingFinding === item.id"
                @click="pushOne(item)"
              >
                推送 Issue
              </el-button>
              <el-button
                v-if="item.status === 'failed'"
                type="primary"
                :icon="Promotion"
                :loading="pushingFinding === item.id"
                @click="pushOne(item)"
              >
                重新推送
              </el-button>
              <el-button v-if="item.status === 'pending'" @click="ignore(item)">
                忽略
              </el-button>
            </div>
          </footer>
        </article>
      </section>
    </template>
  </div>
</template>

<style scoped>
.review-page {
  max-width: 1180px;
  min-height: 320px;
  margin: 0 auto;
}

.detail-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 18px;
}

.detail-toolbar :deep(.el-button.is-link) {
  font-size: 14px;
  letter-spacing: 0;
  color: var(--hud-text-dim);
}

.review-hero {
  padding: 8px 0 24px;
  border-bottom: 1px solid var(--hud-border);
}

.review-kicker {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  color: var(--hud-text-dim);
  font-size: 13px;
}

.commit-link {
  color: var(--hud-bright);
  text-decoration: none;
}

.commit-link:hover {
  text-decoration: underline;
}

.review-hero h1 {
  margin: 0;
  max-width: 980px;
  color: var(--hud-text);
  font-family: var(--hud-font);
  font-size: 28px;
  line-height: 1.35;
  font-weight: 700;
  letter-spacing: 0;
}

.review-meta {
  display: flex;
  align-items: center;
  gap: 8px 18px;
  flex-wrap: wrap;
  margin-top: 14px;
  color: var(--hud-text-mute);
  font-size: 13px;
  letter-spacing: 0;
}

.findings {
  display: flex;
  flex-direction: column;
}

.finding-section {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 28px 0 30px;
  border-bottom: 1px solid var(--hud-border-faint);
}

.finding-head {
  display: flex;
  align-items: flex-start;
  gap: 14px;
}

.finding-index {
  flex: 0 0 34px;
  padding-top: 2px;
  color: var(--hud-cyan);
  font-size: 13px;
}

.finding-title-wrap {
  min-width: 0;
  flex: 1;
}

.finding-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.finding-title-wrap h2 {
  margin: 0;
  color: var(--hud-text);
  font-family: var(--hud-font);
  font-size: 18px;
  line-height: 1.5;
  font-weight: 700;
  letter-spacing: 0;
}

.finding-path {
  margin-left: 48px;
  color: var(--hud-cyan);
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.finding-detail {
  max-width: 900px;
  margin: 0 0 0 48px;
  color: #e8f3ff;
  font-size: 15px;
  line-height: 1.85;
  letter-spacing: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.finding-error {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-left: 48px;
  padding: 12px 14px;
  border-left: 2px solid var(--hud-red);
  background: rgba(239, 68, 68, 0.08);
  color: #ffd5d5;
  font-size: 14px;
  line-height: 1.7;
  letter-spacing: 0;
  overflow-wrap: anywhere;
}

.finding-error strong {
  color: var(--hud-red);
  font-size: 12px;
}

.finding-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-left: 48px;
  color: var(--hud-text-dim);
  font-size: 13px;
}

.finding-foot a {
  color: var(--hud-bright);
  text-decoration: none;
}

.finding-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.detail-empty {
  display: flex;
  min-height: 240px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  color: var(--hud-text-dim);
  font-size: 14px;
  letter-spacing: 0;
}

@media (max-width: 720px) {
  .detail-toolbar {
    align-items: flex-start;
  }

  .review-hero {
    padding-top: 2px;
  }

  .review-hero h1 {
    font-size: 21px;
  }

  .finding-section {
    padding: 22px 0 24px;
  }

  .finding-index {
    display: none;
  }

  .finding-path,
  .finding-detail,
  .finding-error,
  .finding-foot {
    margin-left: 0;
  }

  .finding-title-wrap h2 {
    font-size: 17px;
  }

  .finding-detail {
    font-size: 15px;
  }

  .finding-actions {
    width: 100%;
    margin-left: 0;
  }
}
</style>
