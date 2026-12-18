# Personal memory workspace

The current Chinese interface combines conversations, memory spaces, the
document library, imported history, profile controls and reusable prompts.
Read the [walkthrough](../memory-workspace/guide.md) and [data flow](../memory-workspace/architecture.md).
The earlier October interface is retained in Git history.

## Workspace behavior

- The sidebar switches sections. The composer shows scope, model and exposure
  settings before sending. The first request binds the scope to the conversation.
  Switching scope creates a fresh conversation.
- The library and archive are independent. A document has versions, and an
  excerpt can point to several messages. Continuing a read-only archive or
  another model's answer creates an independent thread.
- **运行详情** opens **活动**, **来源** or **工具**. Inspect schedules, tasks,
  citations, attachments, MCP capability information and tool history here.
- Parallel responses stream into separate drafts. The primary completed
  answer follows selection order. Each lane shows errors independently.
  A citation can locate its passage in an earlier document version. Missing
  reference numbers are visibly marked.

- Markdown answers support headings, lists, tables, fenced code and copy actions.
  Raw HTML is ignored. Links allow only absolute HTTP(S) URLs and open with
  `noopener noreferrer`. Remote image descriptions are displayed without loading
  third-party image URLs. Tool protocol sanitization remains a backend boundary.
- **停止生成** aborts the active browser request. A partial answer stays
  visible until the user changes or reloads the conversation; only completed
  answers are persisted by the backend. This does not undo a tool side effect.
  Interrupted approvals remain consumed, so they cannot be replayed accidentally.
- Switching conversations aborts the old transport and rejects late tokens,
  completion events and refresh results from that stream. Unexpected SSE EOF is
  reported as an incomplete connection; the client never automatically resends it.
- New content follows the bottom while the reader is there. Scrolling back keeps
  the reading position and shows **回到底部**. Enter submits, Shift+Enter adds a
  line, and IME composition does not submit.

## Responsive and accessible controls

On narrow screens the sidebar and runtime inspector become drawers with an inert background,
focus containment, Escape dismissal and focus restoration. Buttons have visible
keyboard focus. The composer supports safe-area insets and a scrollable schedule
form on short screens. Tables and code scroll independently. Both themes use
semantic colors, and reduced-motion preferences suppress transitions/animations.

Regression checks include desktop, 375×812 and 320×568 viewports. These checks
cover the composer, approval buttons, task panel, context and schedule form.
Browser viewport simulation does not substitute for every physical mobile
keyboard or assistive-technology combination.

## Toolchain and checks

Use Node 24 LTS (24.15.0 or later in that line), then run from `frontend`:

```text
npm ci
npm test
npm run build
npm audit --audit-level=high
```

The lockfile pins React 19.3.1, Vite 8.3.4, TypeScript 7.0.2 and the Markdown
renderer. CI uses Node 24. The app uses React's deferred rendering for answer
Markdown and conversation filtering; experimental rendering modes are not
required. Production output remains a static Vite bundle with no font CDN.

Tests cover SSE framing/terminal markers, transport aborts, stale stream events,
retained partial answers, manual reading position, modal behavior, Markdown
safety and clipboard failure recovery. Existing runtime trace and schedule tests
continue to run. Browser acceptance uses a clearly labelled local model/MCP
fixture for deterministic UI checks. Separate local-model results and residual limits
are recorded in [verification](../memory-workspace/verification.md).

During acceptance, memory compaction exposed an expired SQLAlchemy approval
object after a transaction rollback. Approval finalization now explicitly reloads
the object before writing completion. A real PostgreSQL regression verifies both
the final status and rejection of a second claim.

Official upgrade references checked on 2026-10-15:
[React 19.3](https://react.dev/blog/2026/09/09/react-19-3),
[Vite migration guide](https://vite.dev/guide/migration),
[react-markdown security](https://github.com/remarkjs/react-markdown#security).
