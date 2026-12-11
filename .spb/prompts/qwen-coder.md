---
name: Qwen coder
version: 1.1.0
rationale: Tau system prompt for viable-agent-system, tuned for Qwen4-35B-A3B on local llama.cpp. Short imperative rules, explicit tool discipline, and loop guards for a small-active-parameter MoE model.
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
