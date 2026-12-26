// Every picture in the app is a PNG made with pixel-art-studio + codixel (design/pixel-art).
export const sprite = (name) => `${import.meta.env.BASE_URL}sprites/${name}.png`

// Customers get a stable face from their phone number (7 customer portraits).
const FACES = ['priya', 'mohan', 'kamla', 'ramesh', 'sunita', 'hari', 'arjun']
export function faceFor(key) {
  const s = String(key || '?')
  let h = 0
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return FACES[h % FACES.length]
}
export const SELLER_FACES = ['lakshmi', 'sunita', 'kamla', 'priya', 'ramesh', 'mohan', 'hari', 'arjun']

// Product -> item sprite, from the English name or its Hindi aliases.
export function productSprite(name = '') {
  const n = name.toLowerCase()
  if (/lemon|nimbu|lime/.test(n)) return 'jar_lemon'
  if (/papad/.test(n)) return 'papad'
  if (/masala|powder|spice|mirch|haldi/.test(n)) return 'tin'
  return 'jar'
}
