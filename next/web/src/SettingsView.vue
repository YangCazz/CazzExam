<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { authenticateAccount, logoutAccount, type LocalAccount } from './account'
import UiIcon from './UiIcon.vue'

type Theme = 'light' | 'dark' | 'system'
type AuthMode = 'login' | 'register'

const props = defineProps<{
  account: LocalAccount | null
  accountStatus: 'loading' | 'ready' | 'error'
  theme: Theme
}>()
const emit = defineEmits<{
  'account-change': [account: LocalAccount | null]
  'refresh-account': []
  'theme-change': [theme: Theme]
}>()

const themeOptions = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'system', label: '跟随系统' },
] as const

const mode = ref<AuthMode>('login')
const isRegister = computed(() => mode.value === 'register')
const submitLabel = computed(() => isRegister.value ? '创建账户' : '登录')
const pendingLabel = computed(() => isRegister.value ? '正在创建…' : '正在登录…')
const username = ref('')
const password = ref('')
const showPassword = ref(false)
const busy = ref(false)
const failure = ref('')
const feedback = ref('')
const usernameInput = ref<HTMLInputElement | null>(null)
const passwordInput = ref<HTMLInputElement | null>(null)
const accountTitle = ref<HTMLElement | null>(null)

function clearMessages() {
  failure.value = ''
  feedback.value = ''
}

async function switchMode() {
  mode.value = isRegister.value ? 'login' : 'register'
  password.value = ''
  showPassword.value = false
  clearMessages()
  await nextTick()
  usernameInput.value?.focus()
}

async function submitCredentials() {
  if (busy.value) return
  clearMessages()
  const normalizedUsername = username.value.normalize('NFKC').trim()
  if (!/^[\p{L}\p{N}_-]{2,32}$/u.test(normalizedUsername)) {
    failure.value = '用户名须为 2–32 个字符，可使用文字、数字、下划线或短横线。'
    usernameInput.value?.focus()
    return
  }
  const passwordLength = [...password.value].length
  if (passwordLength < 8 || passwordLength > 128 || !password.value.trim()) {
    failure.value = '密码须为 8–128 个字符，至少包含一个非空白字符。'
    passwordInput.value?.focus()
    return
  }
  busy.value = true
  try {
    const account = await authenticateAccount(mode.value, { username: normalizedUsername, password: password.value })
    feedback.value = isRegister.value ? '账户已创建，当前已登录。' : '已登录。'
    username.value = ''
    password.value = ''
    showPassword.value = false
    emit('account-change', account)
    await nextTick()
    accountTitle.value?.focus({ preventScroll: true })
  } catch (error) {
    failure.value = error instanceof Error ? error.message : '暂时无法登录，请重试。'
  } finally {
    busy.value = false
  }
}

async function signOut() {
  if (busy.value) return
  clearMessages()
  busy.value = true
  try {
    await logoutAccount()
    mode.value = 'login'
    feedback.value = '已退出，当前显示访客记录。'
    emit('account-change', null)
    await nextTick()
    accountTitle.value?.focus({ preventScroll: true })
  } catch (error) {
    failure.value = error instanceof Error ? error.message : '暂时无法退出，请重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="settings-page" aria-labelledby="settings-title">
    <h1 id="settings-title" tabindex="-1">设置</h1>
    <div class="settings-grid">
      <section id="account-settings" class="settings-panel" aria-labelledby="account-title">
        <h2 id="account-title" ref="accountTitle" tabindex="-1">账户</h2>
        <div v-if="accountStatus === 'loading'" class="account-state" role="status">
          <p>正在读取账户状态…</p>
          <div class="account-skeleton" aria-hidden="true"><span></span><span></span></div>
        </div>
        <div v-else-if="accountStatus === 'error'" class="account-state">
          <p role="alert">暂时无法读取账户状态。</p>
          <button type="button" class="settings-button" @click="emit('refresh-account')">重试</button>
        </div>
        <template v-else>
          <div class="account-identity">
            <span v-if="account" class="account-avatar" aria-hidden="true">{{ [...account.username][0] }}</span>
            <div class="account-identity-copy">
              <strong>{{ account ? account.username : '访客模式' }}</strong>
              <p v-if="account">当前账户的收藏、笔记和练习记录保存在本机。</p>
              <p v-else>登录本机账户可单独保存收藏、笔记和练习记录。退出后可继续查看访客记录。</p>
            </div>
          </div>
          <p v-if="feedback" class="account-feedback" role="status"><UiIcon name="correct" :size="17" />{{ feedback }}</p>
          <template v-if="account">
            <button type="button" class="settings-button sign-out" :disabled="busy" @click="signOut">
              {{ busy ? '正在退出…' : '退出登录' }}
            </button>
            <p v-if="failure" class="account-failure" role="alert"><UiIcon name="incorrect" :size="17" />{{ failure }}</p>
          </template>
          <form v-else class="account-form" :aria-label="isRegister ? '创建本机账户' : '登录本机账户'" @submit.prevent="submitCredentials">
            <div class="account-field">
              <label for="account-username">用户名</label>
              <input id="account-username" ref="usernameInput" v-model="username" name="username"
                autocomplete="username" autocapitalize="none" spellcheck="false" required maxlength="64"
                :aria-describedby="isRegister ? 'account-username-hint' : undefined"
                :readonly="busy" @input="clearMessages">
              <small v-if="isRegister" id="account-username-hint" class="account-hint">2–32 个文字、数字、下划线或短横线。</small>
            </div>
            <div class="account-field">
              <label for="account-password">密码</label>
              <div class="password-field">
                <input id="account-password" ref="passwordInput" v-model="password" name="password"
                  :type="showPassword ? 'text' : 'password'" :autocomplete="isRegister ? 'new-password' : 'current-password'"
                  :aria-describedby="isRegister ? 'account-password-hint' : undefined"
                  autocapitalize="none" spellcheck="false" required maxlength="256" :readonly="busy" @input="clearMessages">
                <button type="button" class="password-visibility" :disabled="busy" @click="showPassword = !showPassword">
                  {{ showPassword ? '隐藏密码' : '显示密码' }}
                </button>
              </div>
              <p v-if="isRegister" id="account-password-hint" class="account-hint">使用 8–128 个字符。</p>
            </div>
            <p v-if="failure" class="account-failure" role="alert"><UiIcon name="incorrect" :size="17" />{{ failure }}</p>
            <div class="account-actions">
              <button class="primary" type="submit" :disabled="busy">
                {{ busy ? pendingLabel : submitLabel }}
              </button>
              <button class="switch-mode" type="button" :disabled="busy" @click="switchMode">
                {{ isRegister ? '返回登录' : '创建账户' }}
              </button>
            </div>
          </form>
        </template>
      </section>

      <section class="settings-panel" aria-labelledby="appearance-title">
        <h2 id="appearance-title">外观</h2>
        <p class="appearance-note">选择界面主题，偏好保存在当前浏览器。</p>
        <div class="theme-options" role="group" aria-labelledby="appearance-title">
          <label v-for="option in themeOptions" :key="option.value" class="theme-choice">
            <input type="radio" name="appearance-theme" :value="option.value" :checked="theme === option.value"
              @change="emit('theme-change', option.value)">
            <span class="theme-card">
              <span class="theme-preview" :class="`preview-${option.value}`" aria-hidden="true"><span></span></span>
              <span>{{ option.label }}</span>
            </span>
          </label>
        </div>
      </section>
    </div>
  </section>
</template>

<style scoped>
.settings-page { max-width: 61rem; }
.settings-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
  margin-top: 20px;
}
.settings-panel {
  min-width: 0;
  padding: clamp(14px, 2.5vw, 24px);
  border: 1px solid var(--border);
  border-radius: var(--panel-radius);
  background: var(--surface);
}
.account-identity {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
  padding: 12px;
  border-radius: var(--control);
  background: var(--surface-muted);
}
.account-avatar {
  display: grid;
  flex: 0 0 40px;
  height: 40px;
  place-items: center;
  border-radius: 50%;
  background: var(--tint);
  color: var(--blue);
  font-weight: 700;
  text-transform: uppercase;
}
.account-identity-copy { min-width: 0; overflow-wrap: anywhere; }
.account-identity p, .appearance-note, .account-hint { color: var(--muted); font-size: .875rem; }
.account-identity p { margin-top: 3px; }
.account-state { margin-top: 14px; color: var(--muted); }
.account-state button, .sign-out { margin-top: 12px; }
.account-skeleton { display: grid; gap: 8px; margin-top: 12px; }
.account-skeleton span { height: 12px; border-radius: 4px; background: var(--tint); }
.account-skeleton span:last-child { width: 65%; }
.account-form, .account-field { display: grid; min-width: 0; }
.account-form { gap: 12px; margin-top: 16px; }
.account-field { gap: 5px; font-weight: 600; }
.account-field input {
  width: 100%;
  min-width: 0;
  min-height: 44px;
  padding: 7px 10px;
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
  font-weight: 400;
}
.password-field { position: relative; }
.password-field input { padding-inline-end: 84px; }
.password-visibility {
  position: absolute;
  inset: 0 2px 0 auto;
  padding: 6px 10px;
  border: 0;
  background: transparent;
  font-size: .78rem;
  font-weight: 600;
}
.account-hint { font-weight: 400; }
.account-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.settings-button, .switch-mode { min-height: 44px; font-weight: 600; }
.switch-mode { border-color: transparent; }
.account-failure, .account-feedback { display: flex; align-items: flex-start; gap: 6px; padding: 8px 10px; border-radius: var(--control); font-size: .875rem; }
.account-failure .ui-icon, .account-feedback .ui-icon { margin-top: 3px; }
.account-failure { background: var(--surface-muted); color: var(--ink); }
.account-feedback { margin-top: 10px; background: var(--tint); color: var(--ink); }
.sign-out + .account-failure { margin-top: 8px; }
.appearance-note { margin-top: 4px; }
.theme-options { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px; margin-top: 16px; }
.theme-choice { position: relative; display: block; min-width: 0; cursor: pointer; }
.theme-choice input { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); }
.theme-card {
  display: grid;
  gap: 6px;
  height: 100%;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
  text-align: center;
  font-size: .8125rem;
  font-weight: 600;
}
.theme-choice:hover .theme-card { border-color: var(--rule); }
.theme-choice input:checked + .theme-card { border-color: var(--blue); background: var(--surface-muted); color: var(--blue); }
.theme-choice input:focus-visible + .theme-card { outline: 2px solid var(--blue); outline-offset: 3px; }
.theme-preview {
  position: relative;
  display: grid;
  place-items: center;
  min-height: 48px;
  overflow: hidden;
  border: 1px solid #a1aacc;
  border-radius: 5px;
  background: #eaeeff;
}
.theme-preview > span {
  width: 70%;
  height: 58%;
  border-radius: 3px;
  background: linear-gradient(#a7b4f5, #a7b4f5) 24% 36% / 52% 2px no-repeat,
              linear-gradient(#c2ccf6, #c2ccf6) 24% 67% / 62% 2px no-repeat, #fff;
}
.preview-dark { border-color: #636c99; background: #20253e; }
.preview-dark > span {
  background: linear-gradient(#9baaff, #9baaff) 24% 36% / 52% 2px no-repeat,
              linear-gradient(#707fad, #707fad) 24% 67% / 62% 2px no-repeat, #343a56;
}
.preview-system { background: linear-gradient(90deg, #eaeeff 50%, #20253e 50%); }
.preview-system > span {
  background: linear-gradient(90deg, #a7b4f5 50%, #9baaff 50%) center 36% / 54% 2px no-repeat,
              linear-gradient(90deg, #c2ccf6 50%, #707fad 50%) center 67% / 72% 2px no-repeat,
              linear-gradient(90deg, #fff 50%, #343a56 50%);
}
@media (max-width: 54rem) {
  .settings-grid { grid-template-columns: minmax(0, 1fr); }
  .theme-options { max-width: 23rem; }
}
@media (max-width: 47.5rem) {
  .settings-grid { margin-top: 14px; gap: 12px; }
}
</style>
