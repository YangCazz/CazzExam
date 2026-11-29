import { computed, readonly, ref } from 'vue'

export type ThemePreference = 'light' | 'dark' | 'system'

const themeKey = 'cazzexam-theme'
const preference = ref<ThemePreference>('light')
const systemDark = ref(false)

export const themePreference = readonly(preference)
export const isDarkTheme = computed(() => preference.value === 'dark'
  || (preference.value === 'system' && systemDark.value))

function storedPreference(value: string | null): ThemePreference {
  return value === 'dark' || value === 'system' ? value : 'light'
}

function applyTheme() {
  const dark = isDarkTheme.value
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#111426' : '#f5f5ff')
}

export function setThemePreference(value: ThemePreference) {
  preference.value = value
  try {
    window.localStorage.setItem(themeKey, value)
  } catch {
    // The current tab can still switch appearance when browser storage is unavailable.
  }
  applyTheme()
}

export function installTheme() {
  const scheme = window.matchMedia('(prefers-color-scheme: dark)')
  systemDark.value = scheme.matches
  try {
    preference.value = storedPreference(window.localStorage.getItem(themeKey))
  } catch {
    // Keep the default light appearance when the browser blocks storage.
  }
  applyTheme()

  scheme.addEventListener('change', event => {
    systemDark.value = event.matches
    if (preference.value === 'system') applyTheme()
  })
  window.addEventListener('storage', event => {
    if (event.key !== themeKey && event.key !== null) return
    preference.value = storedPreference(event.newValue)
    applyTheme()
  })
}
