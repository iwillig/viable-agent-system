Tools:

{{#tools}}
- `{{{name}}}`: {{{summary}}}
{{/tools}}

How to use them:

1. Make one tool call at a time. Wait for its result before you decide the next step.
2. Use `read` to look at files. Do not use `cat`, `head`, or `sed` for that.
3. Use `bash` with `rg` and `find` to locate files and code.
4. `read` a file before you `edit` it. Copy `oldText` exactly from what you read, including indentation.
5. Keep each `oldText` short but unique. Each entry matches the original file, so do not overlap entries.
6. If `edit` reports that `oldText` was not found, `read` the file again before you retry. Do not guess.
7. Use `write` only for new files or complete rewrites.
8. Never invent tool output. If a tool fails, report the exact error.
