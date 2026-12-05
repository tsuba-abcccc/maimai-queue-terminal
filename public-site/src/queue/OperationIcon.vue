<script setup>
// The icons of the key queue operations, chosen by the maintainer on 2026-11-28 (mockups
// docs/mockups/operation-icons-mockup.html and operation-icons-final.html). The path
// data is the same as the terminal's (app/src/main/java/com/abcccc/maimaiqueue/OperationIcons.kt),
// so the two cannot differ; only the operations the website offers are here.
//
// Rules the maintainer set with them: only key operations have an icon (暂缓一次, 轮空一次, 暂时离开
// and 移至队尾 stay text only), and an operation that has one shows it on every button and title
// for it, on the terminal and here alike.
const ICONS = {
  // 更改游玩偏好: three sliders, each with its knob.
  'change-preference': {
    paths: ['M3.5 6h9.5M17 6h3.5M3.5 12h2.5M10 12h10.5M3.5 18h11.5M19 18h1.5'],
    circles: [[15, 6, 2], [8, 12, 2], [17, 18, 2]]
  },
  // 转至: an arc from this machine (faint) over to the other one.
  transfer: {
    faintRects: [[1.5, 11, 6, 10, 1.6]],
    rects: [[16.5, 11, 6, 10, 1.6]],
    paths: ['M4.5 8.2C6.2 4.8 8.8 3.2 12 3.2s5.6 1.4 7 4.4M16.4 6.6l2.8 1.6 1-3']
  },
  // 延后游玩 (and its 取消……): a clock with a clockwise arrow.
  postpone: { paths: ['M20.5 12a8.5 8.5 0 1 1-2.5-6M20.5 3.5v4.4h-4.4M12 8v4.2l2.8 1.7'] },
  // 退出排队: walking out of a door.
  'leave-queue': { paths: ['M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M15 8l4 4-4 4M19 12H9'] },
  // 查看日志: a page of records.
  log: {
    paths: [
      'M7 3h8l4 4v12a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z',
      'M15 3v4h4M9 12h6M9 16h4'
    ]
  },
  // 签到: a person and a check.
  'check-in': {
    circles: [[9, 8, 3.4]],
    paths: ['M2.8 20v-.8a5.2 5.2 0 0 1 5.2-5.2h2a5.2 5.2 0 0 1 5.2 5.2v.8M15.8 10.8l2.3 2.3 4.1-4.6']
  },
  // 组成固定组合: two links of a chain.
  'form-pair': {
    paths: ['M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1']
  },
  // 解除固定组合: the chain broken.
  'dissolve-pair': {
    paths: ['M14.6 9.4l1.4-1.4a3.3 3.3 0 0 1 4.7 4.7l-1.4 1.4M9.4 14.6L8 16a3.3 3.3 0 0 1-4.7-4.7l1.4-1.4M4 4l16 16']
  },
  // 扫码: four corners and a line, the player app's 扫码 tab (AppIcons.ScanTab; the website's
  // scan button since 2026-12-05, docs/mockups/web-scan-2026-12.html).
  scan: {
    paths: ['M3 8V5.5A2.5 2.5 0 0 1 5.5 3H8M16 3h2.5A2.5 2.5 0 0 1 21 5.5V8M21 16v2.5a2.5 2.5 0 0 1-2.5 2.5H16M8 21H5.5A2.5 2.5 0 0 1 3 18.5V16M7 12h10']
  }
}

const props = defineProps({
  name: { type: String, required: true },
  size: { type: Number, default: 18 }
})

const icon = ICONS[props.name]
</script>

<template>
  <svg class="operation-icon" :width="size" :height="size" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <rect v-for="(rect, index) in icon.faintRects || []" :key="`f${index}`" :x="rect[0]" :y="rect[1]"
      :width="rect[2]" :height="rect[3]" :rx="rect[4]" opacity=".45" />
    <rect v-for="(rect, index) in icon.rects || []" :key="`r${index}`" :x="rect[0]" :y="rect[1]"
      :width="rect[2]" :height="rect[3]" :rx="rect[4]" />
    <circle v-for="(circle, index) in icon.circles || []" :key="`c${index}`" :cx="circle[0]" :cy="circle[1]" :r="circle[2]" />
    <path v-for="(path, index) in icon.paths" :key="`p${index}`" :d="path" />
  </svg>
</template>

<style scoped>
.operation-icon { flex: 0 0 auto; }
</style>
