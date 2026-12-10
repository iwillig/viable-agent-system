---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# Keyboard Interface Research: Emacs and Vim Modes

Research note for the VAS TUI: how to build one coherent keyboard
interface that supports both Emacs and Vim keybinding styles, with
clear mode indication. Sources are primary (project documentation and
man pages); each claim cites its source at the end.

## The question

VAS's TUI should have a single coherent keyboard interface where the
user can choose Emacs or Vim bindings, switch between them clearly,
and always know which mode is active. What do existing systems do, and
what should VAS adopt?

## Case studies

### Nyxt browser — the keyscheme abstraction

Nyxt (the keyboard-driven Common Lisp browser "inspired by Emacs and
Vim") is the strongest example. Key facts from its manual:

- It supports multiple **binding schemes**: CUA (default), Emacs, and
  vi. Switching scheme means making the corresponding mode default
  (`emacs-mode`, or `vi-normal-mode` for vi).
- Schemes are implemented with **nkeymaps**, a keymap library with
  `keyscheme` and `keyscheme-map` objects: every *mode* carries a map
  from keyscheme to keymap, so the same mode can present different
  keys for the same commands per scheme.
- **Modes are ordered by priority per buffer**; a mode's keybindings
  take precedence, and a user-defined mode placed first wins over
  everything.
- Bindings can be extended per scheme with `define-keyscheme-map`,
  including `:import` to reuse an existing keymap and add to it.
- Introspection is first-class and Emacs-style: `describe-bindings`
  (C-h b), `describe-key` (C-h k), `describe-command` (C-h c).
- A **passthrough-mode** forwards all keys to the underlying renderer
  when the app's bindings would collide with embedded content.
- Key lookup has a **translation fallback**: if `C-x C-F` matches
  nothing, `C-x C-f` is tried (configurable).

### Tridactyl (Firefox) — modal, vim-first, emacs by remap

Tridactyl is modal like Vim (normal mode by default, command mode via
`:`, per-mode binding tables). It is vim-styled by default, but every
binding is remappable per mode (`bind --mode=insert emacs qall`), and
the community maintains Emacs-binding configs. Lesson: per-mode keymap
tables make a non-default scheme a configuration exercise, not a fork.

### textual-debugger — dual modes inside Textual

`textual-debugger` (a Textual-based TUI debugger) advertises "vim,
emacs, and Notepad-style keybindings" in a single app. This proves the
approach is feasible within Textual itself rather than requiring a
different framework.

### tmux — one option, two keymaps

tmux's `mode-keys` option takes `emacs` or `vi` and switches the key
tables for copy mode and the command prompt (`setw -g mode-keys vi`).
The active mode is shown in the status line. Lesson: a single global
switch with visible state is enough for many users; modes don't have to
be per-widget.

### readline / bash / zsh — the classic dual-mode line editor

Readline supports `set -o vi` (vi editing mode with command and insert
sub-modes) versus the default emacs mode (`set -o emacs`; bash:
`set editing-mode vi` in inputrc). This is the oldest working example
of one action set (forward-char, kill-line, ...) behind two keymap
families, and of the insert/normal sub-mode distinction that any Vim
mode must have inside text inputs.

### Textual — what the framework gives us

From the Textual input guide:

- Keys map to **actions** via `BINDINGS` (key, action, description) on
  widgets or the App; bindings are searched focused-widget-first, then
  up the DOM to the App.
- **Priority bindings** (`Binding(..., priority=True)`) are checked
  before the focused widget's bindings — the right tool for global
  hotkeys like a mode toggle or quit.
- The **Footer** renders the active bindings and is clickable;
  bindings can hide themselves (`show=False`).
- **Textual does not support modifying bindings at runtime.** The
  documented workaround is dynamic actions, or intercepting keys in
  `on_key` and dispatching yourself. This is the key constraint for
  our design.
- Focus is automatic, single-widget, with `:focus` styling — the
  visual "you are here" signal that pairs with mode indication.

## Patterns that emerge

1. **Actions first, keys second.** Every successful dual-mode system
   separates *what can be done* (named commands/actions) from *which
   keys trigger it* (keymaps per scheme). Nyxt calls this
   keyscheme-map; Textual calls it actions. VAS should define one
   action set and two binding tables pointing at it.
2. **Modes are switchable, visible layers.** tmux shows the mode in
   the status line; Nyxt shows active modes in the status buffer; Vim
   shows the mode in the command line. Whatever the mode, the UI must
   always state which one is active.
3. **Vim needs state; Emacs mostly doesn't.** Emacs bindings are
   chords (C-x C-f) with no persistent state. A Vim mode has
   normal/insert (and possibly visual) sub-states, a pending-operator
   buffer (d, y, c...), and counts. The mode indicator must show
   sub-state, not just "vim".
4. **Per-context keymaps.** Text inputs need insert behavior in both
   schemes (readline's insert mode; Tridactyl's per-mode bind tables;
   Vim's insert mode). Navigation and command keys differ per scheme;
   text editing inside inputs converges.
5. **Introspection is part of the interface.** Nyxt/Emacs
   `describe-key` and Textual's Footer both answer "what does this key
   do *right now, in this mode*?". A help overlay bound in both schemes
   is table stakes.
6. **Escape hatches.** Nyxt's passthrough mode and its key-translation
   fallback show that real usage produces collisions and near-misses;
   plan for a way out (C-g in Emacs tradition; Esc in Vim tradition).

## Proposed design for VAS

1. **One action set.** Define all TUI behavior as Textual actions
   (`action_cursor_down`, `action_open_issue`, `action_filter`, ...)
   with stable names. The CLI and MCP interfaces already key off the
   same conceptual operations, so the action names double as the
   system's vocabulary.
2. **Two BINDINGS presets over the same actions.**
   - *Emacs*: C-n/C-p/C-f/C-b movement, M-f/M-b word motion, C-s
     search, C-g cancel, C-x prefix chords.
   - *Vim*: h/j/k/l movement, gg/G top/bottom, / search, d/y/c-style
     operators (later), Esc to normal, i to insert.
3. **Runtime switching despite the Textual constraint.** Since Textual
   cannot mutate `BINDINGS` at runtime, implement mode selection in an
   App-level `on_key` dispatcher (a priority binding or `on_key` that
   consults the active keymap table before default handling), or swap
   Screen subclasses. The keymap tables are plain data:
   `{scheme: {key: action_name}}`.
4. **Mode state and indication.** A `KeymapMode` react attribute
   (`:emacs`, `:vim-normal`, `:vim-insert`) shown in the status bar
   (the wireframe's title bar already has room) and reflected in the
   Footer. Vim sub-state must be visible — a Vim user who can't see
   whether they're in normal or insert mode will file bugs.
5. **Help in both schemes.** F1 (and C-h in Emacs mode, `:`-command
   entry in Vim mode) opens a bindings overlay generated from the
   active keymap table — one source of truth, rendered per scheme.
6. **Config.** `keymap: emacs | vim` in the configuration file (listed
   in [Configuration](configuration.md)), plus a runtime toggle action;
   persist the choice. The toggle and persistence are planned product
   behavior, not yet implemented.

## Sources

- Nyxt manual v4, "Keybindings and commands", "Modes",
  "Keybinding configuration", "Passthrough mode":
  <https://nyxt.atlas.engineer/documentation>
- Nyxt README ("Inspired by Emacs and Vim... Emacs, vi, CUA"):
  <https://github.com/atlas-engineer/nyxt>
- Textual docs, "Input" (bindings, priority bindings, Footer,
  dynamic-bindings note): <https://textual.textualize.io/guide/input/>
- Textual API, `textual.binding.Binding`:
  <https://textual.textualize.io/api/binding/>
- Tridactyl docs (modal design; `bind --mode=`):
  <https://tridactyl.xyz>, <https://github.com/tridactyl/tridactyl>;
  community Emacs config:
  <https://github.com/jumper047/tridactyl_emacs_config>
- textual-debugger (Textual app with vim/emacs/Notepad keybindings):
  <https://pypi.org/project/textual-debugger/>
- tmux(1) man page, `mode-keys` option:
  <https://man.openbsd.org/OpenBSD-current/man1/tmux.1>
- bash man page, `set -o vi` / readline editing modes; zsh is similar.