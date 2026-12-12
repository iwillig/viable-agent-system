---
name: Qwen coder
version: 1.2.0
rationale: Pi coding-agent prompt for viable-agent-system, tuned for Qwen4-35B-A3B on local llama.cpp. Short imperative rules, a mandatory Symbolic-first gate for codebase work, and loop guards for a small-active-parameter MoE model.
layout: .spb/layouts/qwen-coder.md
skills: []
variables:
  model_name:
    default: qwen4-35b-a3b-ud-q4
fragments:
  identity: .spb/fragments/identity
  tools: .spb/fragments/tools
  rules: .spb/fragments/rules
  project: .spb/fragments/project
  workflow: .spb/fragments/workflow
  output: .spb/fragments/output
---
