# Adding a language

Read this when map doesn't read a language the question needs, or when `bin/map lang check` refuses a pack.

A pack tells map how to read one language. It is settings only, in `~/.map/languages/<name>/pack.toml`, used
for every repo; map's code never changes. `lib/mapping/packs.py` documents every key.

## Steps

1. `bin/map lang new <name> --ext .x [--ext .y] --grammar <language>`, from a checkout that has such files. The
   grammar is one of ast-grep's languages (the list is at https://ast-grep.github.io/reference/languages.html).
   map writes a pack guessed from the checkout and prints the node kinds that carry a name, most common first.
2. Fix the guesses:
   - `[[functions]]`: each node kind that declares a function or method, and the field holding its name. Add
     `value = [...]` when the kind is a function only with that value (`const f = () => ...`).
   - `[[containers]]`: kinds whose name prefixes what's inside (classes, structs, modules). `decl = false` for a
     block that only groups methods, such as Rust's `impl`.
   - `[tests]`: how a test is marked: `attributes = ["#[test]"]`, `name_prefix = "test"` (with
     `container_prefix`), or `files = ["*_test.go"]`.
   - `import_style`: `python-modules` or `tsconfig-paths` when the language imports that way; otherwise leave it
     `""` (the module map then has no edges for it).
3. `bin/map lang check <name>` until it says OK. It refuses a kind no grammar of the pack has, a field the nodes
   lack, a grammar that fails on most files, and a pack that finds no function. A kind that exists but isn't
   used in these files is only noted.
4. If the language has a SCIP indexer, add it, so calls are `exact` instead of `name-only`:

   ```toml
   [indexer]
   command = ["rust-analyzer", "scip", "{root}", "--output", "{out}"]
   env = { CARGO_TARGET_DIR = "{cache}/target" }
   install = "rustup component add rust-analyzer"
   ```

   The command runs in the checkout and must write the index to `{out}`. It must not write into the checkout:
   send build output to `{cache}`, and avoid options that create config files there. `{each:<glob>}` becomes
   one argument per checkout file matching the glob, such as each `tsconfig.json`. Indexers are listed at
   https://github.com/scip-code/scip#indexers.
5. `bin/map lang approve <name>` and the person's approval, as `SKILL.md` says. Then `bin/map refresh`, and
   check the header has no `NOTE` for the language.

## What an index can and can't do

- A call is `exact` when the indexer named its definition. A call the indexer couldn't link (some indexers give
  object-literal members a different local name in each file), a call inside a macro definition, or code built
  only for another platform stays `name-only`, listed and never dropped.
- Calls through a trait or interface name the trait's method, not each implementation.
- A file edited since the last index is `name-only` until the next refresh reindexes it.
