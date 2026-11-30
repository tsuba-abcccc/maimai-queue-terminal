// The check-in that a scan of the terminal's codes has sent to the terminal (1.1.0): the scan page
// and the binding of an account that checks in afterwards wait for it in the same way and say the
// same. The player app does so in OnSiteCheckInFollower.

const POLL_INTERVAL = 1500
const POLL_ATTEMPTS = 40

// [readCommand] reads the command once and throws when it cannot. Returns how the check-in ended:
// { kind: 'DONE' }, or { kind: 'FAILED' | 'PENDING', title, detail }.
export async function followOnSiteCheckIn(readCommand) {
  for (let attempt = 0; attempt < POLL_ATTEMPTS; attempt += 1) {
    await new Promise((resolve) => { window.setTimeout(resolve, POLL_INTERVAL) })
    try {
      const command = await readCommand()
      if (command.status === 'PENDING') continue
      if (command.status === 'APPLIED') return { kind: 'DONE' }
      return {
        kind: 'FAILED',
        title: '操作未完成',
        detail: command.result_detail || '现场终端没有执行这次操作。'
      }
    } catch {
      // Read again a little later.
    }
  }
  return {
    kind: 'PENDING',
    title: '等待现场终端处理',
    detail: '操作仍在等待现场终端处理，请稍后刷新查看。'
  }
}
