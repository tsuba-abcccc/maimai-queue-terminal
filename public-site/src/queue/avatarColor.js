// A player's avatar without a picture: the first character on one of six colours, chosen from
// the profile's id as the terminal and the player app choose it (PlayerAvatar: Java's
// String.hashCode, without the sign bit, modulo six).
const AVATAR_COLORS = ['#2F6B9A', '#3B7D5C', '#8B5E83', '#A05A4A', '#58677C', '#8A6A24']

export function avatarColor(seed) {
  const text = String(seed || '')
  let hash = 0
  for (let index = 0; index < text.length; index += 1) {
    hash = (Math.imul(hash, 31) + text.charCodeAt(index)) | 0
  }
  return AVATAR_COLORS[(hash & 0x7fffffff) % AVATAR_COLORS.length]
}

export function firstCharacter(text) {
  return Array.from(String(text || '').trim())[0] || ''
}
