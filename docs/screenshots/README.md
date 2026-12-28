# JARVIS Mark VII — Screenshot Gallery

All captures were taken from the unmodified production build (`backend/jarvis/web/index.html`,
built from the cockpit source) running against a live backend with seeded demo data, driven by a
dependency-free headless-Chrome CDP script. No image retouching; the console reported **zero
errors** across the entire run.

Viewport: 1440×920 unless noted.

## Command Center

| | |
|---|---|
| ![Command Center](command-center.png) **Command Center** — greeting, reactor, quick actions, feature strip, metrics | ![Command Center metrics](command-center-metrics.png) **Metrics, recent conversations & system status** |
| ![Command Center agents](command-center-agents.png) **Agents on duty** | |

## Conversations

| | |
|---|---|
| ![RAG chat](chat-rag-citations.png) **Grounded answer** — `K1…K3` citation chips, Sources panel, retrieved memories | ![Tool chat](chat-tool-write.png) **Tool trace** — `workspace_write` executed, artifact created, sources cited |
| ![Approval gate](approval-gate.png) **Approval gate** — high-risk `run_python` paused with risk badge and three decisions | ![After approval](chat-after-approval.png) **After approval** — exit code 0, stdout `5050`, trace stored with the message |
| ![Compare config](compare-models-config.png) **Compare models** — pick up to four models | ![Compare](compare-models.png) **Compare mode** — parallel answers with latency and token counts |

## Agents

| | |
|---|---|
| ![Agent workspace](agent-workspace.png) **Agent workspace** — 7 built-in specialists + custom agents | ![Agent builder](agent-builder.png) **Agent builder** — prompt, icon, accent, temperature, tool belt |

## Knowledge & Memory

| | |
|---|---|
| ![Knowledge base](knowledge-base.png) **Knowledge base** — dropzone, bulk index, searchable document list | ![Memory Vault](memory-vault.png) **Memory Vault** — filter pills, search, pin, categories, add/edit/delete |

## Automations & Artifacts

| | |
|---|---|
| ![Automations](automations.png) **Automations** — schedule cards with next-run, last status, toggle, run-now | ![Task builder](automation-builder.png) **Automation builder** — once / interval / daily tabs |
| ![Artifacts](artifacts.png) **Artifacts workspace** — every file JARVIS wrote | ![Artifact preview](artifact-preview.png) **Artifact preview** — rendered Markdown with copy / download / delete |

## Settings, palette & auth

| | |
|---|---|
| ![Settings providers](settings-providers.png) **Settings** — provider presets and editable provider rows | ![Connection probe](settings-connection-probe.png) **Connection probe** — live round trip with latency |
| ![Tools & health](settings-tools-health.png) **Tool catalog & system health** — 11 tools with risk badges, subsystem status | ![Command palette](command-palette.png) **Command palette (Ctrl+K)** — views, conversations and actions |
| ![Palette filter](command-palette-filter.png) **Palette filtering** | ![Auth lock](auth-lock-screen.png) **Session locked** — bearer-token lock screen |
| ![Auth unlocked](auth-unlocked.png) **Unlocked** — cockpit loaded after entering the token | |

## Responsive

| | |
|---|---|
| ![Tablet chat](tablet-chat.png) **Tablet 1120×820** — conversation list + thread | ![Tablet run panel](tablet-run-panel.png) **Tablet** — run panel as an overlay with blurred backdrop |
| ![Mobile home](mobile-command-center.png) **Mobile 390×844** — Command Center | ![Mobile chat](mobile-chat.png) **Mobile** — conversation thread |
| ![Mobile drawer](mobile-conversations-drawer.png) **Mobile** — conversations drawer | ![Mobile run panel](mobile-run-panel.png) **Mobile** — run configuration overlay |
