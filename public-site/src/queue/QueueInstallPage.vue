<script setup>
// 添加到主屏幕, from 更多 (1.2.0, docs/mockups/web-frame-2026-12.html): Android browsers that
// can install show the button of the system's prompt; Safari on iPhone says where the share
// button is; inside QQ or WeChat the page says to open it in a browser first.
import { ArrowLeft, Share } from '@lucide/vue'
import { ref } from 'vue'
import { inAppBrowser, installPrompt, isIos, promptInstall } from './pwa.js'

const emit = defineEmits(['back'])
const copied = ref(false)
const insideApp = inAppBrowser()
const iphone = isIos()

async function copyAddress() {
  const address = `${window.location.origin}${window.location.pathname}`
  try {
    await navigator.clipboard.writeText(address)
    copied.value = true
  } catch {
    window.prompt('复制网页端地址', address)
  }
}

async function install() {
  if (await promptInstall()) emit('back')
}
</script>

<template>
  <div class="q-nav">
    <button class="q-back" type="button" @click="emit('back')"><ArrowLeft :size="18" aria-hidden="true" />返回</button>
  </div>
  <div class="q-page">
    <h1 class="q-page-title">添加到主屏幕</h1>
    <p class="q-intro">添加后，可以像应用一样从主屏幕打开网页端；没有网络时也能打开页面，恢复连接后自动刷新。</p>
    <div v-if="insideApp" class="q-card">
      <h4>请先在浏览器中打开</h4>
      <p>QQ 和微信内打开的网页不能添加到主屏幕。请点击右上角的“…”，选择在浏览器中打开，再按浏览器中的说明添加。</p>
      <button class="q-secondary" type="button" @click="copyAddress">{{ copied ? '已复制网页端地址' : '复制网页端地址' }}</button>
    </div>
    <template v-else>
      <div v-if="iphone" class="q-card">
        <h4>在 iPhone 上添加</h4>
        <p>在 Safari 中点击分享按钮 <Share class="q-inline-icon" :size="16" aria-label="分享" />，在列表中选择“添加到主屏幕”，再点击“添加”。</p>
      </div>
      <div v-else-if="installPrompt" class="q-card">
        <h4>在这台设备上添加</h4>
        <p>点击下方按钮后，在系统的确认中选择“安装”。</p>
        <button class="q-primary" type="button" @click="install">添加到主屏幕</button>
      </div>
      <div v-else class="q-card">
        <h4>当前浏览器不能直接添加</h4>
        <p>请在浏览器的菜单中查找“添加到主屏幕”或“安装应用”。</p>
      </div>
      <div class="q-card">
        <h4>添加以后</h4>
        <p>从主屏幕上的“maimai Q”打开，页面全屏显示。第一次从主屏幕打开时，需要重新登录玩家账户；在浏览器中标记为自己的登记不会带过去。</p>
      </div>
    </template>
  </div>
</template>
