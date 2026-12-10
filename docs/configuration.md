# Configuration

Each viable-agent-system installation has a configuration file. This
is your view into your development world.

```yaml
work_tracker: github-issues   # which task system to sync with

sos: vms_default              # System of Systems design preset

repos:                        # repositories to monitor
  - name: iwillig/symbolic-systems
  - name: iwillig/system-prompt-builder

work_templates:               # reusable templates for kinds of work
  - name: research

keymap: emacs                 # emacs | vim — TUI keyboard scheme
                              # (motivated by keybinding-research.md)
```