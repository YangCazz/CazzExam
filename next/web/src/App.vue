<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { ApiError, get, type Concept, type ConceptSummary, type Qualification, type Collection, type Topic } from './api'
import { accountSessionChanged, getAccount, type LocalAccount } from './account'
import AppNav from './AppNav.vue'
import BankView from './BankView.vue'
import type { BankQualification } from './bankApi'
import ConceptStudy from './ConceptStudy.vue'
import ExploreNext from './ExploreNext.vue'
import PerspectiveSelect from './PerspectiveSelect.vue'
import PracticeView from './PracticeView.vue'
import ReadingPath from './ReadingPath.vue'
import SettingsView from './SettingsView.vue'
import StudyLibrary from './StudyLibrary.vue'
import TopicPracticeLink from './TopicPracticeLink.vue'
import TopicView from './TopicView.vue'
import { studyScopeChanged } from './study'
import { isDarkTheme, setThemePreference, themePreference } from './theme'
import UiIcon from './UiIcon.vue'
const illustrationDirectory = import.meta.env.BASE_URL + 'assets/ui/illustrations/'
const topics = [
 { name: '软件架构', description: '从职责边界理解服务如何组织和演进。', slug: 'service-decomposition', illustration: 'topic-software-architecture.webp' },
 { name: '分布式系统', description: '理解跨服务协作中的一致性与取舍。', slug: 'transaction-consistency', illustration: 'topic-distributed-systems.webp' },
 { name: '系统可靠性', description: '从可观测性入手，定位跨服务故障。', slug: 'observability', illustration: 'topic-reliability.webp' },
]
const consistencyTopic = 'cross-service-consistency'
const knownTopicTitles: Record<string, string> = { [consistencyTopic]: '跨服务一致性' }
const subjectKey = 'cazzexam-subject'

function initialRoute() {
 if (location.hash) return location.hash.slice(1) || '/'
 try {
  const subject = localStorage.getItem(subjectKey)
  if (subject) {
   const path = '/?' + new URLSearchParams({ qualification: subject })
   history.replaceState(history.state, '', '#' + path)
   return path
  }
 } catch {
  // The active URL still carries the current subject when browser storage is unavailable.
 }
 return '/'
}

const current = ref(initialRoute()), draft = ref(''), qualification = ref('')
const concepts = ref<ConceptSummary[]>([]), concept = ref<Concept | null>(null), topic = ref<Topic | null>(null), qualifications = ref<Qualification[]>([])
const loading = ref(true), error = ref(''), version = ref(''), qualificationError = ref(false)
const heading = ref<HTMLElement | null>(null)
const searchbox = ref<HTMLInputElement | null>(null)
const subjectControl = ref<HTMLElement | null>(null)
const account = ref<LocalAccount | null>(null)
const accountStatus = ref<'loading' | 'ready' | 'error'>('loading')
const accountSessionPending = ref(false)
const studyScope = computed(() => account.value?.id ?? 'guest')
// A stale ready session must not expose another scope's bank work while it is rechecked.
const bankScope = computed(() => accountStatus.value === 'ready' && !accountSessionPending.value ? studyScope.value : undefined)
let accountRequest: AbortController | undefined

function parseRoute(hash: string) {
 const [path, query] = hash.split('?')
 const params = new URLSearchParams(query)
 return {
  path: path || '/',
  q: params.get('q') || '',
  qualification: params.get('qualification') || '',
  practiceSlug: params.get('concept') || undefined,
  topic: params.get('topic') || undefined,
  questionId: params.get('question') || undefined,
  reviewVersion: params.get('review') || undefined,
  accountPanel: params.get('panel') === 'account',
 }
}
const route = computed(() => parseRoute(current.value))
// Bank data is only published for two qualifications; every other lens keeps
// the architect bank so the default route retains its existing endpoints.
const bankQualification = computed<BankQualification>(() => route.value.qualification === 'project-manager' ? 'project-manager' : 'architect')
const reading = computed(() => route.value.path.startsWith('/concept/'))
const isTopic = computed(() => route.value.path.startsWith('/topic/'))
const topicSlug = computed(() => route.value.path.slice('/topic/'.length))
const isMap = computed(() => route.value.path === '/map')
const isExplore = computed(() => route.value.path === '/')
const isPractice = computed(() => route.value.path === '/practice')
const isBank = computed(() => route.value.path === '/bank')
// The populated project-manager bank should not read as contentless in the toolbar.
const perspectiveOptions = computed<Qualification[]>(() => isBank.value
 ? qualifications.value.map(item => item.id === 'project-manager' ? { ...item, has_content: true } : item)
 : qualifications.value)
const isStudy = computed(() => route.value.path === '/study')
const isSettings = computed(() => route.value.path === '/settings')
const showGuide = computed(() => isExplore.value && !route.value.q && !route.value.qualification)
const showArchitectTopic = computed(() => isExplore.value && !showGuide.value && !route.value.q && route.value.qualification === 'architect')
const showExploreNext = computed(() => isExplore.value && !route.value.q && accountStatus.value === 'ready')
const contextQuery = computed(() => { const p = new URLSearchParams(); if (route.value.q) p.set('q', route.value.q); if (route.value.qualification) p.set('qualification', route.value.qualification); return p.size ? '?' + p : '' })
const homeHref = computed(() => '#/' + (route.value.qualification ? '?' + new URLSearchParams({ qualification: route.value.qualification }) : ''))
const exploreHref = computed(() => '#/' + contextQuery.value)
const mapHref = computed(() => '#/map' + contextQuery.value)
const practiceHref = computed(() => '#/practice' + contextQuery.value)
const bankHref = computed(() => '#/bank' + contextQuery.value)
const studyHref = computed(() => '#/study' + contextQuery.value)
const settingsHref = computed(() => '#/settings' + contextQuery.value)
const accountHref = computed(() => settingsHref.value + (contextQuery.value ? '&' : '?') + 'panel=account')
const navSection = computed(() => isSettings.value ? '' : isStudy.value ? 'study' : isPractice.value ? 'practice' : isBank.value ? 'bank' : isMap.value ? 'map' : 'explore')
const conceptHref = (slug: string) => '#/concept/' + encodeURIComponent(slug) + contextQuery.value
const topicHref = (slug: string) => '#/topic/' + encodeURIComponent(slug) + contextQuery.value
function topicChapterHref(slug: string) {
 const params = new URLSearchParams()
 if (route.value.q) params.set('q', route.value.q)
 if (route.value.qualification) params.set('qualification', route.value.qualification)
 const activeTopic = isTopic.value ? topicSlug.value : route.value.topic
 if (activeTopic) params.set('topic', activeTopic)
 return '#/concept/' + encodeURIComponent(slug) + (params.size ? '?' + params : '')
}
const conceptPracticeHref = (slug: string) => practiceHref.value + (contextQuery.value ? '&' : '?') + 'concept=' + encodeURIComponent(slug)
const reviewHref = (id: string, lastAnsweredAt: string) => practiceHref.value + (contextQuery.value ? '&' : '?') + new URLSearchParams({ question: id, review: lastAnsweredAt })
const topicPracticeHref = computed(() => {
 const params = new URLSearchParams({ topic: consistencyTopic })
 if (route.value.qualification) params.set('qualification', route.value.qualification)
 return '#/practice?' + params
})
const practiceTopic = computed(() => route.value.practiceSlug || route.value.questionId ? undefined : route.value.topic)
const practiceTopicTitle = computed(() => practiceTopic.value ? knownTopicTitles[practiceTopic.value] : undefined)
const practiceTopicHref = computed(() => practiceTopic.value ? topicHref(practiceTopic.value) : undefined)
const routeTopicTitle = computed(() => route.value.topic ? knownTopicTitles[route.value.topic] : '')
const routeTopicHref = computed(() => route.value.topic ? topicHref(route.value.topic) : '')
let controller: AbortController | null = null
const positions = new Map<string, number>()
let lastRoute = current.value
function syncRoute() { positions.set(lastRoute, window.scrollY); current.value = location.hash.slice(1) || '/'; lastRoute = current.value }
async function loadQualifications() { qualificationError.value = false; try { qualifications.value = (await get<Collection<Qualification>>('qualifications')).items } catch { qualificationError.value = true } }

async function refreshAccount() {
 accountRequest?.abort()
 const request = new AbortController()
 accountRequest = request
 if (accountStatus.value === 'error') accountStatus.value = 'loading'
 try {
  account.value = await getAccount(request.signal)
  accountStatus.value = 'ready'
 } catch {
  if (!request.signal.aborted) accountStatus.value = 'error'
 } finally {
  if (accountRequest === request && !request.signal.aborted) accountSessionPending.value = false
 }
}

function revalidateAccount() {
 accountSessionPending.value = true
 void refreshAccount()
}

function changeAccount(value: LocalAccount | null) {
 accountRequest?.abort()
 account.value = value
 accountStatus.value = 'ready'
 accountSessionPending.value = false
}

function syncAccount(event: StorageEvent) {
 if (event.key === accountSessionChanged) revalidateAccount()
 else if (event.key === null) refreshAccount()
}

function focusHeading(preventScroll = true) {
 const accountHeading = isSettings.value && route.value.accountPanel ? document.getElementById('account-title') : null
 const target = accountHeading ?? heading.value ?? document.querySelector<HTMLElement>('#main h1')
 if (target) {
  target.tabIndex = -1
  target.focus({ preventScroll })
 }
}
async function load() {
 controller?.abort(); const own = new AbortController(); controller = own
 loading.value = true; error.value = ''; concept.value = null; topic.value = null; concepts.value = []
 try {
  if (reading.value) { const slug = route.value.path.slice('/concept/'.length); if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) throw new Error('这个概念暂未收录。'); concept.value = await get<Concept>('concepts/' + slug, own.signal); version.value = concept.value.content_version; document.title = concept.value.title + ' · CazzExam' }
  else if (isTopic.value) { const slug = topicSlug.value; if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) throw new Error('这个专题暂未收录。'); const loaded = await get<Topic>('topics/' + slug, own.signal).catch((e: unknown) => { if (e instanceof ApiError && e.status === 404) throw new Error('这个专题暂未收录。'); throw e }); topic.value = loaded; version.value = loaded.content_version; document.title = loaded.title + ' · CazzExam' }
  else if (isExplore.value || isMap.value) { const p = new URLSearchParams(); if (route.value.q) p.set('q', route.value.q); if (route.value.qualification) p.set('qualification', route.value.qualification); const result = await get<Collection<ConceptSummary>>('concepts?' + p, own.signal); concepts.value = result.items; version.value = result.content_version; document.title = (isMap.value ? '知识地图' : '架构知识库') + ' · CazzExam' }
  else if (isSettings.value) { document.title = '设置 · CazzExam' }
  else if (isPractice.value || isStudy.value) { document.title = (isStudy.value ? '学习记录' : route.value.questionId ? '错题回练' : '自由练习') + ' · CazzExam' }
  else if (isBank.value) { document.title = bankQualification.value === 'project-manager' ? '信息系统项目管理师题库 · CazzExam' : '题库 · CazzExam' }
  else { error.value = '这个页面不存在。你可以回到探索。' }
 } catch (e) { if (own.signal.aborted) return; error.value = e instanceof Error && e.name !== 'TypeError' ? e.message : '知识库暂时无法读取，请检查服务是否启动。' }
 finally {
  if (!own.signal.aborted) {
   loading.value = false
   await nextTick()
   // A list response must not interrupt a search draft or a native IME session.
   if (!own.signal.aborted && document.activeElement !== searchbox.value && !subjectControl.value?.contains(document.activeElement)) {
    focusHeading()
    if (isSettings.value && route.value.accountPanel && !positions.has(current.value)) {
     document.getElementById('account-settings')?.scrollIntoView({ block: 'start' })
    } else {
     window.scrollTo(0, positions.get(current.value) ?? 0)
    }
   }
  }
 }
}
function setRoute(path: string, q: string, lens: string) {
 const params = new URLSearchParams()
 if (q) params.set('q', q)
 if (lens) params.set('qualification', lens)
 const hash = '#' + path + (params.size ? '?' + params : '')
 if (location.hash !== hash) { location.hash = hash; return true }
 return false
}
function search() {
 const q = draft.value.trim()
 draft.value = q
 if (!setRoute(isMap.value ? '/map' : '/', q, qualification.value)) load()
}
function clearSearchField() {
 draft.value = ''
 searchbox.value?.focus()
 setRoute(isMap.value ? '/map' : '/', '', route.value.qualification)
}
function rememberSubject(value: string) {
 try {
  if (value) localStorage.setItem(subjectKey, value)
  else localStorage.removeItem(subjectKey)
 } catch {
  // The current selection is still present in the URL.
 }
}
function selectPerspective() {
 const [path, query] = current.value.split('?')
 const params = new URLSearchParams(query)
 if (qualification.value) params.set('qualification', qualification.value)
 else params.delete('qualification')
 rememberSubject(qualification.value)
 location.hash = '#' + path + (params.size ? '?' + params : '')
}
function clearPerspective() {
 draft.value = route.value.q
 rememberSubject('')
 setRoute(route.value.path, route.value.q, '')
}
function clearSearch() {
 draft.value = ''
 rememberSubject('')
 setRoute(isMap.value ? '/map' : '/', '', '')
}
watch(current, (_, previous) => {
 const previousRoute = parseRoute(previous)
 qualification.value = route.value.qualification
 // Changing only the perspective re-filters the committed query, not the draft.
 if (previousRoute.path !== route.value.path || previousRoute.q !== route.value.q) {
  draft.value = route.value.q
 }
 // The detail API returns every mapping for a concept. Keep the rendered
 // article (including an open mapping and focus) across lens-only history.
 if (reading.value && previousRoute.path === route.value.path) return
 if (isSettings.value && previousRoute.path === route.value.path && previousRoute.accountPanel === route.value.accountPanel) return
 load()
})
onMounted(() => {
 draft.value = route.value.q
 qualification.value = route.value.qualification
 window.addEventListener('hashchange', syncRoute)
 window.addEventListener('storage', syncAccount)
 window.addEventListener('focus', refreshAccount)
 window.addEventListener(accountSessionChanged, revalidateAccount)
 window.addEventListener(studyScopeChanged, refreshAccount)
 refreshAccount()
 loadQualifications()
 load()
})
onUnmounted(() => {
 window.removeEventListener('hashchange', syncRoute)
 window.removeEventListener('storage', syncAccount)
 window.removeEventListener('focus', refreshAccount)
 window.removeEventListener(accountSessionChanged, revalidateAccount)
 window.removeEventListener(studyScopeChanged, refreshAccount)
 accountRequest?.abort()
 controller?.abort()
})
const visibleMappings = computed(() => concept.value?.mappings.filter(m => !route.value.qualification || m.qualification === route.value.qualification) || [])
</script>

<template>
 <a class="skip" href="#main" @click.prevent="focusHeading(false)">跳到正文</a>
 <div class="shell">
  <aside class="sidebar">
   <a class="brand" :href="homeHref" aria-label="CazzExam 首页">
    <UiIcon name="brand" :size="35" />
    <span>CazzExam<small>软考学习工作台</small></span>
   </a>
   <AppNav label="主要导航" :active="navSection" :explore-href="exploreHref" :map-href="mapHref" :practice-href="practiceHref" :bank-href="bankHref" :study-href="studyHref" />
   <p class="workspace-notice">学习记录保存在本机</p>
  </aside>
  <div class="workspace">
   <header class="workspace-toolbar" aria-label="工作台工具栏">
    <a class="brand toolbar-brand" :href="homeHref" aria-label="CazzExam 首页"><UiIcon name="brand" :size="30" />CazzExam</a>
    <div ref="subjectControl" class="toolbar-subject">
     <PerspectiveSelect v-model="qualification" :options="perspectiveOptions" :unavailable="qualificationError || !qualifications.length" @change="selectPerspective" />
    </div>
    <div class="toolbar-actions">
     <button class="toolbar-action" type="button" :aria-label="isDarkTheme ? '切换到浅色主题' : '切换到深色主题'" @click="setThemePreference(isDarkTheme ? 'light' : 'dark')">
      <span class="theme-indicator" :class="{ 'theme-indicator-light': isDarkTheme }" aria-hidden="true"></span>
      {{ isDarkTheme ? '浅色' : '深色' }}
     </button>
     <a class="toolbar-action" :href="accountHref" :aria-current="isSettings && route.accountPanel ? 'page' : undefined">
      账户<span v-if="accountStatus === 'ready' && account" class="toolbar-account-name">{{ account.username }}</span>
     </a>
     <a class="toolbar-action" :href="settingsHref" :aria-current="isSettings && !route.accountPanel ? 'page' : undefined">设置</a>
    </div>
   </header>
   <div v-if="qualificationError" class="notice" role="alert">科目暂未加载。<button @click="loadQualifications"><UiIcon name="retry" />重试加载</button></div>
   <main id="main" :aria-busy="loading">
    <SettingsView v-if="isSettings" :account="account" :account-status="accountStatus" :theme="themePreference" @account-change="changeAccount" @refresh-account="refreshAccount" @theme-change="setThemePreference" />
    <BankView v-else-if="isBank" :key="bankQualification" :practice-href="practiceHref" :scope="bankScope" :qualification="bankQualification" />
    <div v-else-if="(isStudy || isPractice) && accountStatus !== 'ready'" class="state">
     <h1>{{ isStudy ? '学习记录' : '自由练习' }}</h1>
     <p v-if="accountStatus === 'loading'" role="status">正在读取账户状态…</p>
     <p v-else role="alert">暂时无法确认账户。</p>
     <button v-if="accountStatus === 'error'" type="button" @click="refreshAccount">重试</button>
    </div>
    <StudyLibrary v-else-if="isStudy" :key="studyScope" :scope="studyScope" :concept-href="conceptHref" :practice-href="practiceHref" :explore-href="exploreHref" :review-href="reviewHref" />
    <PracticeView v-else-if="isPractice" :key="studyScope" :scope="studyScope" :qualification="route.practiceSlug || route.questionId || practiceTopic ? undefined : route.qualification" :slug="route.practiceSlug" :question-id="route.questionId" :review-version="route.reviewVersion" :topic="practiceTopic" :topic-title="practiceTopicTitle" :topic-href="practiceTopicHref" :concept-href="conceptHref" :library-href="studyHref" :explore-href="exploreHref" :bank-href="bankHref" />
    <template v-else>
     <section v-if="isExplore || isMap" class="search-section" :class="{'explore-home': showGuide}" aria-labelledby="explore-title">
      <div class="search-hero">
       <span v-if="showGuide" class="search-ribbon" aria-hidden="true"></span>
       <div class="search-copy">
        <h1 id="explore-title" ref="heading" tabindex="-1">{{isMap ? '知识地图' : route.q ? '搜索结果' : showGuide ? '从一个问题开始' : '架构知识库'}}</h1>
        <p v-if="showGuide" class="hero-intro">理解知识，发现联系</p>
        <p v-else-if="isMap" class="quiet">打开概念，查看相关模式、应用条件和取舍。</p>
        <form class="search" @submit.prevent="search" role="search">
         <UiIcon name="search" :size="21" />
         <input ref="searchbox" v-model="draft" aria-label="搜索问题、概念或主题" maxlength="120" :placeholder="showGuide ? '搜索问题、概念或主题' : '搜索概念、别名或缩写'" enterkeyhint="search">
         <button v-if="draft" type="button" class="search-clear" aria-label="清除搜索词" @click="clearSearchField"><UiIcon name="clear" :size="16" /></button>
         <button type="submit" class="primary">搜索</button>
        </form>
       </div>
      </div>
     </section>
    <div v-if="loading" class="state" role="status">
     正在展开知识库…
     <div class="state-skeleton" aria-hidden="true"><span></span><span></span></div>
    </div>
    <div v-else-if="error" class="state" role="alert"><h2 ref="heading" tabindex="-1">暂时没能打开</h2><p>{{error}}</p><button @click="load" class="primary"><UiIcon name="retry" />重试</button> <a :href="exploreHref">返回探索</a></div>
     <template v-else-if="isTopic && topic">
      <TopicView :topic="topic" :chapter-href="topicChapterHref" :scope="accountStatus === 'ready' ? studyScope : undefined" :practice-href="topicPracticeHref" :explore-href="exploreHref" />
     </template>
     <template v-else-if="reading && concept">
      <div class="reading-head">
       <div class="reading-tools">
        <a v-if="route.topic" :href="routeTopicHref" class="back"><UiIcon name="back" :size="15" />返回{{ routeTopicTitle ? routeTopicTitle + '专题' : '专题' }}</a>
        <a :href="exploreHref" class="back"><UiIcon name="back" :size="15" />{{ route.q ? '返回搜索结果' : '返回探索' }}</a>
       </div>
      <h1 ref="heading" tabindex="-1">{{concept.title}}</h1>
      <p class="lede">{{concept.summary}}</p>
     </div>
     <div class="reading-grid">
      <article>
       <section v-for="section in concept.sections" :key="section.heading" class="prose">
        <h2>{{section.heading}}</h2><p>{{section.body}}</p>
       </section>
       <footer class="reading-end">
        <a :href="conceptPracticeHref(concept.slug)" class="primary">去练习此概念<UiIcon name="open" :size="16" /></a>
        <p class="reading-credit">{{concept.source_label}}，版本 {{concept.content_version}}</p>
       </footer>
      </article>
      <aside class="related" aria-labelledby="related-title">
       <h2 id="related-title">关联概念</h2>
       <a v-for="relation in concept.relations" :key="relation.slug" :href="conceptHref(relation.slug)" class="relation">
        <span class="relation-title"><strong>{{relation.title}}</strong><span class="relation-type">{{relation.kind}}</span><UiIcon name="open" :size="16" /></span>
        <p>{{relation.reason}}</p>
       </a>
       <p v-if="!concept.relations.length" class="quiet">暂未收录关联概念。</p>
       <details class="mapping">
        <summary><UiIcon name="select" :size="14" />资格视角与内容来源</summary>
        <p>当前映射为编辑选题参考，官方考纲覆盖仍待核验。</p>
        <div v-for="mapping in visibleMappings" :key="mapping.qualification">
         <strong>{{qualifications.find(q => q.id === mapping.qualification)?.name || mapping.qualification}}</strong>
         <p>{{mapping.label}}，{{mapping.evidence_status === 'editorial_topic' ? '编辑主题关联，未核考纲' : mapping.evidence_status}}</p>
         <a v-if="mapping.source_url" :href="mapping.source_url" target="_blank" rel="noopener noreferrer">查看参考来源</a>
        </div>
        <p v-if="!visibleMappings.length">此视角暂无已记录的主题映射。你仍可阅读当前概念。</p>
       </details>
      </aside>
      <ConceptStudy v-if="accountStatus === 'ready'" :key="studyScope + ':' + concept.slug" :scope="studyScope" :slug="concept.slug" />
      <div v-else class="state">
       <p v-if="accountStatus === 'loading'" role="status">正在读取学习记录…</p>
       <p v-else role="alert">暂时无法读取个人学习记录。</p>
       <button v-if="accountStatus === 'error'" type="button" @click="refreshAccount">重试</button>
      </div>
     </div>
    </template>
    <template v-else-if="isExplore || isMap">
     <template v-if="showGuide && concepts.length">
      <section class="featured-question" aria-labelledby="featured-title">
       <div class="featured-copy">
        <h2 id="featured-title">为什么系统拆分之后反而<span class="featured-ending">更复杂？</span></h2>
        <p>拆分让服务能独立演进，也让原本一次提交的操作跨越多个服务。由谁维护数据，哪些约束必须同步成立？</p>
        <a :href="conceptHref('service-decomposition')" class="primary">展开阅读<UiIcon name="open" :size="16" /></a>
       </div>
       <img :src="illustrationDirectory + 'feature-decomposition.webp'" alt="" width="900" height="600" fetchpriority="high" class="feature-art">
      </section>
      <section class="explore-topics" aria-labelledby="topic-title">
       <div class="topic-heading">
        <h2 id="topic-title">主题探索</h2>
        <a :href="topicHref(consistencyTopic)" class="topic-feature">跨服务一致性专题</a>
       </div>
       <div class="topic-grid">
        <a v-for="topic in topics" :key="topic.slug" :href="conceptHref(topic.slug)" class="topic-link">
         <img :src="illustrationDirectory + topic.illustration" class="topic-art" alt="" width="600" height="600">
         <span class="topic-copy"><strong>{{topic.name}}</strong><span>{{topic.description}}</span></span>
        </a>
       </div>
      </section>
     </template>
     <a v-if="showArchitectTopic" :href="topicHref(consistencyTopic)" class="topic-quick">
      <UiIcon name="select" :size="16" />
      <span class="topic-quick-label">跨服务一致性专题</span>
      <UiIcon name="open" :size="15" />
     </a>
     <ExploreNext v-if="showExploreNext" :key="studyScope" :scope="studyScope" :concept-href="conceptHref" />
     <TopicPracticeLink v-if="isExplore && !route.q && accountStatus === 'ready'" class="topic-quick" :scope="studyScope" :topic="consistencyTopic" :href="topicPracticeHref" />
     <div v-if="!concepts.length" class="state"><h2>还没有找到这个方向</h2><p>试试更短的关键词<span v-if="route.qualification">，或取消考试视角后继续搜索</span>。</p><button v-if="route.qualification" @click="clearPerspective" class="primary">取消考试视角</button> <button @click="clearSearch" :class="{ primary: !route.qualification }">查看全部概念</button></div>
     <template v-else>
      <div class="catalog" :class="{'with-guide': showGuide, 'search-catalog': route.q}">
       <section class="results" aria-labelledby="results-title">
        <div class="section-title"><h2 id="results-title">{{route.q ? '匹配概念' : '概念索引'}}</h2><span class="quiet">{{concepts.length}} 个概念</span></div>
        <ul class="concept-index" role="list">
         <li v-for="item in concepts" :key="item.id">
          <a :href="conceptHref(item.slug)" class="concept-card">
           <span v-if="route.q" class="concept-emblem"><UiIcon name="study-records" :size="22" /></span>
           <div class="concept-identity">
            <h3>{{item.title}}</h3>
            <p v-if="!item.match_reason && item.aliases.length" class="concept-aliases">{{item.aliases.slice(0, 2).join('、')}}</p>
           </div>
           <div class="concept-description">
            <p>{{item.summary}}</p>
            <p v-if="item.match_reason" class="concept-match">{{item.match_reason}}</p>
           </div>
           <UiIcon name="open" :size="16" class="concept-arrow" />
          </a>
         </li>
        </ul>
       </section>
       <ReadingPath v-if="showGuide" :concept-href="conceptHref" />
      </div>
     </template>
     <p class="source">本站原创知识主题，考纲覆盖仍待核验。<span v-if="version">内容版本 {{version}}</span></p>
    </template>
    </template>
   </main>
  </div>
 </div>
 <AppNav class="mobile-nav" label="手机导航" :active="navSection" :explore-href="exploreHref" :map-href="mapHref" :practice-href="practiceHref" :study-href="studyHref" />
</template>

<style scoped>
.topic-heading {
 display: flex;
 align-items: baseline;
 justify-content: space-between;
 gap: 12px;
 min-width: 0;
}

.topic-feature {
 color: var(--blue);
 font-size: .875rem;
 font-weight: 650;
 white-space: nowrap;
 text-decoration: underline;
 text-underline-offset: .19em;
}

.topic-feature:hover {
 text-decoration-thickness: 2px;
}

.topic-quick {
 display: inline-flex;
 align-items: center;
 gap: 7px;
 min-height: 44px;
 margin-top: 12px;
 padding: 6px 13px;
 border: 1px solid var(--border);
 border-radius: var(--control);
 background: var(--surface);
 color: var(--ink);
 font-size: .9rem;
 font-weight: 650;
}

.topic-quick:hover {
 border-color: var(--highlight-border);
 background: var(--tint);
 color: var(--blue);
}

.topic-quick-label {
 min-width: 0;
 overflow-wrap: anywhere;
}

.reading-tools .back + .back {
 margin-left: 14px;
}

@media (max-width: 47.5rem) {
 .topic-feature {
  font-size: .8rem;
 }

 .topic-quick {
  min-height: 44px;
  margin-top: 10px;
 }

 .reading-tools .back + .back {
  margin-left: 10px;
 }
}

@media (max-width: 23rem) {
 .topic-feature {
  white-space: normal;
  text-align: right;
 }
}
</style>
