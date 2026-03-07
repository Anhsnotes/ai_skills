# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Status

This repository (`ai_skills`) is newly initialized and currently empty. No source files, build system, or tooling have been added yet.

Update this file once the project structure and tooling are established.

## Personal Skills Library

Personal Claude Code skills (available across all projects) are stored at:

```
~/.claude/skills/
└── <skill-name>/
    └── SKILL.md    # Required entrypoint
```

### Adding a new skill

1. Copy the template: `cp -r ~/.claude/skills/template ~/.claude/skills/my-skill`
2. Edit `~/.claude/skills/my-skill/SKILL.md` — update `name`, `description`, and instructions
3. The skill is immediately available as `/my-skill` in any session

### Current personal skills

| Skill | Description |
|-------|-------------|
| `template` | Starter template to copy when creating new skills |
| `session-start-hook` | Set up SessionStart hooks for Claude Code on the web |
