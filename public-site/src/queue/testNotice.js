// A test sync of the terminal (docs/plans/test-sync-plan-2026-12.md): the page shows its data, and
// nothing done meanwhile is kept. The mobile app says the same (player-client TestNotice).
export const TEST_NOTICE_TITLE = '现场正在测试，操作不会保留'
export const TEST_NOTICE_TEXT = '当前显示的是测试数据，测试结束后会回到正式队列。'
/** In a dialog that offers operations, where the page's own notice is covered. */
export const TEST_NOTICE_LINE = `${TEST_NOTICE_TITLE}。`
/** A registration made in a test, once the test is over. */
export const TEST_ENDED_TITLE = '测试已结束'
export const TEST_ENDED_JOIN_TEXT = '现场的测试已结束，这份线上登记没有保留。'
/** A registration of the venue's queue, while a test hides it. */
export const TEST_BEGUN_TITLE = '现场正在测试'
export const TEST_BEGUN_JOIN_TEXT = '现场正在测试，这份线上登记不受影响，测试结束后会重新显示。'
