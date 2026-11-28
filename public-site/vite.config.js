import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const projectRoot = fileURLToPath(new URL('.', import.meta.url))
// The page knows its own version, so that 机厅与系统 can tell when an open page is older than
// the one this venue has deployed (docs/releases/version-api-plan.md).
const siteVersion = JSON.parse(
  readFileSync(resolve(projectRoot, 'public/queue-client-version.json'), 'utf8')
).version

export default defineConfig({
  plugins: [vue()],
  define: {
    __QUEUE_SITE_VERSION__: JSON.stringify(siteVersion)
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    rollupOptions: {
      input: {
        index: resolve(projectRoot, 'index.html'),
        queueStatus: resolve(projectRoot, 'queue-status/index.html')
      }
    }
  }
})
