# The changelog entry

Write `changelog.md` in the release folder in this shape. Leave out the release markers; `release cut` adds them
when it puts the entry in the changelog file.

```markdown
## <version>

**<2 to 4 short sentences: the release's headline gains, with their measured numbers against the previous release.>**

### <the release's focus first, as one of the setup's sections>

- <What the reader gets, in one plain sentence, with the number and what it's compared with.>
- <The next change.>

### <the next section>

- <One plain sentence.>
```

And `coverage.json` beside it, with every PR `start` listed:

```json
{
  "101": "in",
  "102": "in",
  "103": "out: only changes the test fixtures"
}
```
