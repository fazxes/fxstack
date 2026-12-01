export const store = {
  commit(x: number) {
    return x
  },
  load() {
    return 1
  },
}

export function wrap(): typeof store {
  return {
    commit(x: number) {
      return store.commit(x)
    },
    load: () => store.load(),
  }
}
