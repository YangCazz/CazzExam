import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const apiDir = fileURLToPath(new URL('../../api/', import.meta.url))
const venvPython = join(apiDir, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const python = existsSync(venvPython) ? venvPython : 'python'
const backend = spawn(python, [
  '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1', '--port', process.env.CAZZEXAM_TEST_API_PORT,
], { cwd: apiDir, stdio: 'inherit' })

backend.on('error', error => {
  console.error('Could not start the test API:', error.message)
  process.exitCode = 1
})
backend.on('exit', code => { process.exitCode = code ?? 1 })
