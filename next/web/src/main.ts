import { createApp } from 'vue'
import App from './App.vue'
import '@fontsource-variable/geist'
import '@fontsource-variable/noto-sans-sc'
import './style.css'
import './workspace.css'
import { installTheme } from './theme'

installTheme()
createApp(App).mount('#app')
