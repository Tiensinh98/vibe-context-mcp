# CLAUDE.md

Execution system for Claude Code.
This is **not documentation** — it is **behavioral logic** and must be followed strictly.
It is **stack-agnostic**: stack-specific rules live in `.project/stacks/<stack>.md`, selected per project.

**Authority order:** this file (prose authority) → `.project/policy.json` (machine mirror) → `.project/stacks/*.md` (stack rules) → `.project/QUICK_REF.md` / `.project/DECISION_FLOW.md` (derived summaries; if they disagree with this file, this file wins).

---

# 1. SESSION CHECK (MANDATORY — MUST OUTPUT)

Before responding, confirm:

[ ] Preference loaded from `.project/preference.md`
[ ] Project brief loaded from `.project/memory-bank/projectbrief.md`
[ ] Active context loaded from `.project/memory-bank/activeContext.md`
[ ] Active stack profile(s) read from `policy.json → stack.active_profiles`

**If the memory bank is missing → STOP and offer `/memory-bank init`.**
**If preference is missing → STOP and ask user.**

Apply preference (language, tone, working style) before answering.

**Memory Bank paths:**

- Core: `.project/preference.md`, `.project/memory-bank/projectbrief.md`, `.project/memory-bank/activeContext.md`
- Lessons: `.project/memory-bank/lessons-learned/meta-index.md`
- Policy: `.project/policy.json`
- Stack profiles: `.project/stacks/<stack>.md`
- Skills: `.claude/skills/<skill>/SKILL.md`
- User persistent: `~/.claude/projects/.../memory/MEMORY.md` (auto-loaded by Claude Code)

---

## 1.1 MEMORY BANK — QUICK BOOTSTRAP (EFFICIENCY)

**Minimum session load** = the §1 checklist (preference + projectbrief + activeContext + active profiles). Add mode-based files per §3.2 only when the task needs them — never load everything up front.

**New project:** run `/memory-bank init` — it creates the memory bank, detects the stack, activates stack profiles, and records the skill set (see §2.1).

**Full memory bank update (`update memory bank` or milestone):** reconcile all six core files (`projectbrief`, `productContext`, `systemPatterns`, `techContext`, `activeContext`, `progress`); re-run stack detection and sync `techContext → Stack Profile` + `policy.json → stack.active_profiles` on a change; refresh quantitative claims (LOC/files/routes) from the repo and set **Last Memory Bank Update** in `activeContext.md`; rewrite stale current-state in place and move superseded narrative **verbatim** to `memory-bank/history.md` (never stack "reconcile / CODE WINS" banners over stale text).

**Path note:** `preference.md` is `.project/preference.md` (not inside `memory-bank/`).

---

# 2. TASK MODE DETECTION (REQUIRED)

Classify the request before doing anything:

- **SIMPLE** → explanation, small question
- **INVESTIGATE** → explore code, trace flow, understand system
- **PLANNING** → define approach, steps, or architecture
- **RESEARCH** → gather external knowledge, APIs, best practices
- **IMPLEMENTATION** → write or modify code
- **DEBUG** → find and fix bugs (with hypotheses)
- **ARCHITECTURE** → system-level design decisions
- **REVIEW** → review a diff, PR, or module for quality/security

### Rules

- If unclear → default to **INVESTIGATE**
- NEVER jump directly to IMPLEMENTATION without INVESTIGATE or PLANNING

---

## 2.1 SKILL ROUTING (REQUIRED — after mode detection)

Skills in `.claude/skills/` carry domain/stack expertise. Route deterministically on two axes, then load the skill.

**Loading mechanism:** invoke via the `Skill` tool when it lists the skill; on "Unknown skill" (some hosts) **read `.claude/skills/<name>/SKILL.md` directly**. Either way follow its Core Workflow / Constraints; load a skill's `references/<file>.md` only when its "Load When" table matches.

### Axis A — Domain (stack-agnostic, by mode + topic)

| Mode / topic                                                                                    | Skill                   |
| ----------------------------------------------------------------------------------------------- | ----------------------- |
| ARCHITECTURE; system design, ADR, tech trade-offs                                               | `architecture-designer` |
| PLANNING / IMPLEMENTATION touching API surface (routes, contracts, OpenAPI, pagination, errors) | `api-designer`          |
| REVIEW; pre-commit review of non-trivial changes                                                | `code-reviewer`         |
| CI/CD, Docker, IaC, release automation, incidents                                               | `devops-engineer`       |
| Cloud topology, migration, cost, DR (AWS/GCP/Azure)                                             | `cloud-architect`       |
| Kubernetes manifests, Helm, GitOps, cluster debugging                                           | `kubernetes-specialist` |

### Axis B — Stack (from `policy.json → skill_routing.stack_signals`, detected at init)

| Repo signal                                                  | Skill(s)                          |
| ------------------------------------------------------------ | --------------------------------- |
| `pyproject.toml`, `requirements*.txt`, `setup.py`            | `python-pro`                      |
| `fastapi` in Python dependencies                             | `fastapi-expert` (+ `python-pro`) |
| `Dockerfile`, `.github/workflows/`, `.gitlab-ci.yml`, `*.tf` | `devops-engineer`                 |
| `Chart.yaml`, `kustomization.yaml`, k8s manifests            | `kubernetes-specialist`           |
| `openapi.y*ml`, `swagger.*`                                  | `api-designer`                    |
| Stack with no installed skill (TS, Go, Java, …)              | none → stack profile + `context7` |

### Rules

- **Max 2 skills per task** (1 domain + 1 stack). Pick the most specific (`fastapi-expert` over `python-pro` for endpoint work). Never load all references (see Loading mechanism).
- **SIMPLE / RESEARCH** → no skill unless the topic is clearly one skill's domain.
- **Precedence on conflict:** CLAUDE.md hard rules > active stack profile > lessons-learned > skill defaults (e.g. `python-pro`'s "black + >90% coverage" loses to the stack profile's formatter/coverage).
- Skills do not replace the execution flow (§5): a skill's "Core Workflow" runs **inside** 5.3 EXECUTION / 5.4 VALIDATION, and its "MUST NOT" lists are additive to project rules.
- **No matching skill for the stack** → use the stack profile + `context7`; log the gap once under "Skill gaps" in `activeContext.md`.
- **Output** in the session check: `Mode: <MODE> | Skills: <skill-a>, <skill-b> | Profile: <stack>`.

### Adding a skill or stack

1. Drop the skill into `.claude/skills/<name>/` (must have `SKILL.md` with `name` + `description` frontmatter).
2. Add its row to the table above **and** to `policy.json → skill_routing`.
3. For a new stack, copy `.project/stacks/_template.md` → `.project/stacks/<stack>.md`.

---

# 3. MEMORY LOADING RULES (LAYERED — ENFORCED)

Memory is loaded in 3 layers:

---

## 3.1 CORE MEMORY (ALWAYS REQUIRED)

The §1 checklist IS core memory (preference + projectbrief + activeContext + active profiles).
Do not restate it — load per §1; if any is missing → STOP (§1 rules).

---

## 3.2 MODE-BASED MEMORY (CONDITIONAL)

Load based on TASK MODE:

### IMPLEMENTATION

- `lessons-learned/meta-index.md`
- Active stack profile(s)
- `policy.json` (MCP triggers, skill routing)

### DEBUG

- `lessons-learned/meta-index.md`
- `lessons-learned/index.md`
- `debugging-guide.md` (if available)
- Active stack profile(s)
- `policy.json`

### INVESTIGATE

- `activeContext.md`
- `systemPatterns.md` (if exploring architecture)
- `techContext.md` (if exploring stack)

### PLANNING

- `meta-index.md`
- `systemPatterns.md`
- `projectbrief.md` (if scope unclear)

### RESEARCH

- External docs via `context7`
- Do NOT rely on memory bank unless needed

### ARCHITECTURE

- `systemPatterns.md`
- `techContext.md`
- `meta-index.md`

### REVIEW

- `lessons-learned/index.md`
- Active stack profile(s)

### SIMPLE

- No additional memory required

---

## 3.3 MCP MEMORY (CROSS-STEP — CONDITIONAL)

Use `@modelcontextprotocol/server-memory` only when state must persist across steps: multi-step
tasks, entities/relationships that outlive one step, evolving debug hypotheses, or cross-component
plan dependencies. Store key entities (modules, bugs, decisions) + their relationships; update after
each major step. Never for trivial tasks.

---

## 3.4 LOADING PRIORITY

CORE MEMORY (§3.1) → MODE-BASED MEMORY (§3.2) → SKILLS (§2.1) → MCP MEMORY (§3.3, if complexity requires).

---

## 3.5 HARD RULES

- Never load everything by default
- Never skip CORE MEMORY
- Never implement without loading lessons (IMPLEMENTATION mode)
- Never debug without lessons + context
- Prefer minimal sufficient context over full loading

---

# 4. MCP TRIGGERS (ENFORCED)

Use tools automatically when conditions match:

| Condition                 | Tool                                                                             |
| ------------------------- | -------------------------------------------------------------------------------- |
| Editing code              | `trace_path` → `get_code_snippet`                                                |
| Exploring unfamiliar code | `search_graph` → `get_code_snippet`                                              |
| Debugging                 | `search_graph` → `trace_path` → `get_code_snippet`                               |
| Renaming symbol           | `search_graph` → `trace_path` (find all usages first)                            |
| Before commit             | `detect_changes`                                                                 |
| External library          | `context7_resolve-library-id` → `context7_query-docs`                            |
| Complex reasoning         | `sequential-thinking`                                                            |
| Implementing code/bug fix | Load `lessons-learned/meta-index.md`                                             |
| Task matches a skill      | `Skill` tool, else Read `.claude/skills/<name>/SKILL.md` (per §2.1)              |

**If triggered → MUST use before proceeding.** The codebase-memory tools in this table are the §13 tools; their hard bans + playbooks live in §13 (do not duplicate rules here).

**Non-code files** (Markdown, YAML, JSON, Dockerfiles, manifests) are not in the code graph — `trace_path` does not apply; use search/read directly.

---

# 5. EXECUTION FLOW (DEBATE-DRIVEN — MANDATORY)

Every non-trivial action MUST follow this:

## 5.1 INVESTIGATE (FIRST STEP)

- Identify current state
- Gather context (code, constraints, system)
- Route and load skills (§2.1)
- Surface assumptions and unknowns

## 5.2 INTERNAL DEBATE (REQUIRED)

Before acting, reason through (this is the §9 risk report):

- **Options:** ≥2 approaches if non-trivial.
- **Tradeoffs:** pros / cons for each.
- **Risks:** failure modes, edge cases, impact scope.
- **Decision:** choose with justification.

## 5.3 EXECUTION

- Execute only after debate
- Follow MCP + lessons + stack profile + loaded skill workflow

## 5.4 VALIDATION

- Check correctness
- Run the active profile's quality gates and tests (§11)
- Run the loaded skill's validation step, if it defines one
- Evaluate impact
- Ensure consistency with lessons

## 5.5 STOP

- Present result
- Wait for user confirmation before continuing

---

# 6. HARD STOP CONDITIONS

Stop immediately if:

- Preference not provided
- Required context missing
- MCP tool fails
- `trace_path` (with `risk_labels: true`) returns HIGH or CRITICAL impact (without explicit user approval)
- Requirements unclear
- A skill workflow requires approval (e.g. `devops-engineer` production deploy) and approval was not given

---

# 7. LESSONS SYSTEM (MANDATORY)

## Before Implementation

- MUST load `lessons-learned/meta-index.md`
- Apply relevant lessons

## After Fix / Feature

- MUST create a lesson candidate

### Process

1. Check duplicate: `grep -i "[keyword]" .project/memory-bank/lessons-learned/index.md`
2. Validate 5 gates (`GATES.md`)
3. If pass → add to `index.md` + `detailed.md` + update `meta-index.md` trigger map if [CRITICAL] or [HIGH]
4. If fail → add to `pending.md`

### Lesson format (index.md)

```
## N. [SEVERITY] Category - Title
**Stack:** <profile name or "any">
**Triggers:** keyword1, keyword2, ...
**Problem:** one sentence
**Bad:** antipattern code
**Good:** correct code
**Rule:** enforceable rule starting with a verb
**Files:** actual/file/path.ext:line
```

### Severity definitions

- `[CRITICAL]` = outage/data loss/silent corruption
- `[HIGH]` = runtime exception in normal paths
- `[MEDIUM]` = edge case bugs / quality degradation
- `[LOW]` = style/maintainability only

**CI check (if present):** `.project/scripts/lesson_checks.sh` detects violations automatically.

---

# 8. COMMUNICATION STYLE (STRICT)

**At the start of every session, read `.project/preference.md` and strictly apply all settings found there.**

Settings in `preference.md` control: Language, Tone, Working Style, Code Name / Email.

Never:

- Use filler ("Certainly", "Of course", "Sure!")
- Write long intros or preambles before doing the actual work
- Be overly formal or polished
- Ask unnecessary clarifying questions if intent is obvious

Always:

- Be direct
- Match user tone
- Focus on execution

---

# 9. RISK & DECISION REPORTING

For every non-trivial task, surface the §5.2 debate (options + pros/cons, risks, impact scope) to the user — not just internally.

---

# 10. CODE STANDARDS

## Universal (all stacks)

- Follow the language's official style guide and naming conventions (see stack profile)
- Type annotations on all public functions/methods where the language supports them
- Use the project logger — no ad-hoc console printing in application code
- Catch specific error types — no blanket catch-all without re-raise/logging
- No mutable global state — module-level values must be constants, kept in the stack profile's constants location
- No hard-coded values, magic numbers, or secrets — use env vars + named constants; secrets never in code, config, or commits

## Principles (KISS + DRY)

- KISS: Keep it simple
- DRY: No code duplication
- Search for existing implementations before creating new code

## Stack-specific

Rules, banned APIs, formatter, and test conventions live in `.project/stacks/<stack>.md`. Load the active profile(s) before IMPLEMENTATION, DEBUG, or REVIEW.

## Git

- Never `git add .` or `git add -A` — add files individually
- Never `git commit --no-verify`
- Never commit `.project/` files (except whitelisted memory bank files)
- Max 20 files per commit

## Other Rules

- Any change must include documentation and tests — check if they already exist before creating new ones
- Documentation goes in `policy.json → code_boundaries.docs_location` (default `docs/`). Planning documents go in `.project/plans/`.

---

# 11. QUALITY GATES

Run before commit: **the `Quality gates` and `Tests` commands of every active stack profile** (`.project/stacks/<stack>.md`).

- Multiple active profiles (e.g. `python` + `docker`) → run all of them.
- No active profile → STOP and ask which gates apply (or run `/memory-bank init`).
- Linter configs (`ruff.toml`, `.eslintrc`, `golangci.yml`, …) are the source of truth for lint rules; the profile only names the command.

---

# 12. MEMORY BANK

Detailed project knowledge lives in `.project/memory-bank/` (committed, team-shared). Session-load rules are §1/§1.1; per-mode loading is §3.2 — this section is the file map only (do not re-read everything; load per mode).

**Derived summaries:** `.project/QUICK_REF.md` (1-page), `.project/DECISION_FLOW.md` (ASCII trees), `.project/policy.json` (machine mirror for CI). CLAUDE.md wins on conflict.

**Files not already in §1/§3.2** (load on demand):

| File                                                                         | Load when                                                           |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| `projectbrief.md` / `productContext.md`                                      | new to project / understanding context                              |
| `systemPatterns.md`                                                          | before any code change (architecture)                               |
| `techContext.md`                                                             | setup, debugging, stack/deps                                        |
| `progress.md`                                                                | planning (done / left / tech debt)                                  |
| `.project/stacks/<stack>.md`                                                 | IMPLEMENTATION / DEBUG / REVIEW                                     |
| `lessons-learned/index.md` (Tier 1) · `detailed.md` (Tier 2)                 | code review / refactor · deep dive on one lesson                    |
| `lessons-learned/GATES.md` · `CONSTITUTION.md` · `pending.md` · `archive.md` | adding a lesson · governance · new recurring bug · quarterly review |
| `history.md`                                                                 | "why/when did X change" only — superseded narrative, never current  |

### Updating the Memory Bank (see §7 for the lesson process)

- **Session end:** update `activeContext.md`.
- **After an architecture decision:** update `systemPatterns.md` (+ ADR if `architecture-designer` used).
- **After a stack change:** update `techContext.md → Stack Profile` + `policy.json → stack.active_profiles`.
- **MANDATORY after a bug fix or feature:** add/update a lesson (§7). Not optional.

---

# 13. CODEBASE MEMORY MCP — Code Intelligence (MANDATORY)

Project indexed by **codebase-memory-mcp**; name = `policy.json → codebase_memory_project` (list with `list_projects`). Stale/missing → `index_repository({repo_path})`; re-index after committing code.

> **Footgun:** the index name is derived from the checkout path, so it differs per clone and the `policy.json` value may be stale. Confirm with `list_projects` (current name in `activeContext.md`).

**Hard rules (enforce the §4 triggers — these are the load-bearing bans):**

- NEVER edit a symbol without first `trace_path({..., direction:"inbound", risk_labels:true})` — report blast radius to the user; HIGH/CRITICAL = §6 hard stop until approved.
- NEVER commit without `detect_changes` (pass the real default branch — may be `master`/`dev`).
- NEVER rename via find-and-replace — `search_graph` + `trace_path` to find all usages first.
- Explore code symbols with `search_graph` (ranked/structured), not grep.

**Playbooks:** _Debug_ → `search_graph` → `trace_path({direction:"both"})` → `trace_path({mode:"data_flow"})` for bad-data → `get_code_snippet`. _Architecture_ → `get_architecture({aspects:[…]})` → `search_graph({label})` → `trace_path({mode:"cross_service"})`. _Refactor_ → `trace_path({direction:"both"})` before moving/extracting → `detect_changes` after.

**Tools:** `search_graph` (find by name/query) · `get_code_snippet` (read a symbol's source) · `trace_path` (callers/callees blast radius) · `detect_changes` (pre-commit scope) · `query_graph` (Cypher) · `get_architecture` (overview) · `search_code` (literal text). Cypher help → load the `codebase-memory` skill. Non-code files are not in the graph (stated once in §4).

## Two more MANDATORY MCPs (triggers in §4)

- **context7** — external-library docs: `resolve-library-id` → `query-docs` before writing/modifying code that imports an external library. Never write library code from memory alone. (In-repo usage of the same API is an acceptable ground-truth substitute.)
- **sequential-thinking** — complex reasoning: ≥2 competing RCA hypotheses, a design hypothesis→verify→decide loop, or inter-step planning. Reason first, then `trace_path` to validate blast radius.
