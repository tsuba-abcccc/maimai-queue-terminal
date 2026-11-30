// The four kinds of 排队通知 (docs/plans/notifications-plan-2026-11.md), with the names and lines the
// terminal and the player app show, in their order.
export const NOTIFICATION_KINDS = [
  { field: 'notify_turn', title: '轮到游玩', line: '即将轮到、进入游玩位置和撤回至等待顺序。' },
  { field: 'notify_check_in', title: '线上登记签到', line: '签到时限将到，以及未签到时轮空和自动移除。' },
  {
    field: 'notify_registration',
    title: '登记变动',
    line: '未到场、移除、转至其他机台、延后的结果，以及现场对这份登记的其他更改。'
  },
  { field: 'notify_venue', title: '机台和登记排队', line: '所在机台停止、恢复使用，以及登记排队关闭。' }
]

export const NOTIFICATIONS_LINE = '排队通知显示在移动端上；QQ Bot 恢复后，也会以私信发送。'
export const NOTIFICATIONS_SWITCH_TITLE = '接收排队通知'
export const NOTIFICATIONS_OFF_LINE = '关闭后，不会向这名玩家发送下列通知。'

const FIELDS = ['notification_enabled', ...NOTIFICATION_KINDS.map((kind) => kind.field)]

/** The settings in what the server sent of a profile, or in a draft; on where it says nothing. */
export function notificationSettings(source) {
  return Object.fromEntries(FIELDS.map((field) => [field, source?.[field] !== false]))
}
