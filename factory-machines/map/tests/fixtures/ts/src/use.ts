import { store, wrap } from './store'
import { other } from './other'

export function a() {
  return store.commit(1)
}

export function b() {
  return other.commit(2)
}

export function c() {
  const w = wrap()
  // store.commit(4) in a comment is not a call
  return w.commit(3)
}
