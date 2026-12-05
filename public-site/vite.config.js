import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const projectRoot = fileURLToPath(new URL('.', import.meta.url))
// The page knows its own version, so that 机厅与系统 can tell when an open page is older than
// the one this venue has deployed (docs/plans/version-api-plan.md).
const siteVersion = JSON.parse(
  readFileSync(resolve(projectRoot, 'public/queue-client-version.json'), 'utf8')
).version

// sw.js (1.2.0): the service worker of src/sw-template.js with this build's version and files, so
// that every build is a new worker that keeps exactly the files the pages need. Written after the
// bundle, from the files really in dist/assets: the empty chunks of the two HTML entries are in
// the bundle but never written, and a listed file that is missing would stop the worker
// installing (review 2026-12-05).
function serviceWorker() {
  return {
    name: 'maimai-q-service-worker',
    apply: 'build',
    writeBundle(options) {
      const outDir = options.dir || resolve(projectRoot, 'dist')
      const built = readdirSync(resolve(outDir, 'assets')).sort().map((fileName) => `assets/${fileName}`)
      // jsQR reads the codes of 扫码 only where the browser cannot (Safari on iPhone) and is of no
      // use without a network, so it is not kept: phones that never need it do not download it
      // with every version (docs/mockups/web-scan-2026-12.html).
      const kept = built.filter((fileName) => !fileName.startsWith('assets/jsQR-'))
      const precache = [
        '/',
        '/manifest.webmanifest',
        '/favicon.svg',
        '/icons/icon-192.png',
        ...kept.map((fileName) => `/${fileName}`)
      ]
      const digest = createHash('sha256').update(built.join('\n')).digest('hex').slice(0, 12)
      const source = readFileSync(resolve(projectRoot, 'src/sw-template.js'), 'utf8')
        .replace("'__VERSION__'", JSON.stringify(`${siteVersion}-${digest}`))
        .replace('__PRECACHE__', JSON.stringify(precache))
      writeFileSync(resolve(outDir, 'sw.js'), source)
    }
  }
}

export default defineConfig({
  plugins: [vue(), serviceWorker()],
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
