# Reflection workspace

The conversation is the home screen. Borrow Claude’s familiar rhythm of choosing a chat on the left, reading a single thread, and writing at its foot. Give this workspace the character of a quiet notebook: a pale cyan margin, generous space between speakers, and a small record of what the user has chosen to carry forward.

## Window layout

Use three columns in a native Tk/ttk grid. The conversation column takes all surplus width. Inside it, only the transcript expands vertically. Dimensions below are logical pixels at 100% display scale.

**Desktop · 1280 × 800.** Each column scrolls independently. The horizontal breaks mark anchored controls.

```text
 Sessions · 224 px       Conversation · flexible                 Progress · 232 px
┌──────────────────────┬───────────────────────────────────────┬───────────────────────┐
│ + New session        │ Monday evening      Session options ▾ │ Progress        Hide  │
│                      │ Saved on device           End session │                       │
│ ✓ Monday evening     ├───────────────────────────────────────┤ Active goal           │
│   Sunday morning     │ You                                   │ Practice twice a week │
│   Friday afternoon   │ I opened the practice sheet.          │                       │
│                      │                                       │ Recent progress       │
│                      │ Reflection                            │ Opened one question   │
│                      │ What made starting easier today?      │                       │
│                      │                                       │ Goals in view         │
│                      │                                       │ Try ten minutes       │
│                      ├───────────────────────────────────────┤                       │
│                      │ Context (1)                Local only │ Goals                 │
│                      │ Write a message…                      │ Progress              │
├──────────────────────┤ Feeling: Tired ▾                 Send │ Session summary       │
│ Settings             │                                  Help │                       │
└──────────────────────┴───────────────────────────────────────┴───────────────────────┘
```

**Narrow · 600 × 720.** Sessions and Progress open as edge drawers over the current view. Both buttons remain reachable while reading or composing.

```text
┌─────────────────────────────────────────┐
│ Sessions     Monday evening    Progress │
│ Saved on device       Session options ▾ │
├─────────────────────────────────────────┤
│ You                                     │
│ I opened the practice sheet.            │
│                                         │
│ Reflection                              │
│ What made starting easier today?        │
│                                         │
├─────────────────────────────────────────┤
│ Context (1)                  Local only │
│ Write a message…                        │
│ Feeling: Tired ▾                   Send │
│                                    Help │
└─────────────────────────────────────────┘
```

At 1120 px and wider, dock both sidebars. From 800 through 1119 px dock Sessions and move Progress to a drawer; below 800 px move Sessions there too. Move **End session** into Session options when Progress undocks. A user can hide either docked panel with its header toggle and reopen it from the conversation header. Auto-collapse preserves the user's docking preference when the window widens. Open one drawer at a time, cap its width at the viewport minus 32 px, and restore focus to its opener on close. Wrap header and composer controls at increased text sizes. Give the transcript and long review forms vertical scrolling before allowing controls to clip.

## Sessions and settings

Anchor **New session** above the scrolling history and **Settings** beneath it. New session opens an empty composer with no feeling preselected. Show the storage choice, **Saved on device** (default) or **Session only**, before the first text entry. An untouched session creates no history row. The first nonblank draft creates a resumable row labeled *Draft*; clearing the last text before the first saved turn removes it. The first submitted turn converts that same row into a conversation, including when the model fails.

Use short local-time titles such as “Monday evening,” adding the date or a small ordinal for collisions. Never derive a title or preview from a message, goal, or feeling. Allow explicit rename from a row menu. Order by last content edit or turn, newest first; simply opening a row preserves its position. Mark the current row with a check, pale panel fill, semibold title and accessible selected state. Session-only rows carry the text “Session only” and live in memory until closed.

Settings opens in the center with **Back to conversation**. Group controls by task:

| Section | Controls |
| --- | --- |
| Appearance | Light, Dark, Follow system; text size. |
| Sessions | **Default reflection approach** for new sessions: one compact selector listing the guided reflection approaches by plain label, with the selected one's psychology term and one-line description beneath. Defaults to **Talk it through**. |
| Privacy & storage | New-session storage default, local-only network policy, scoped export, backup, restore and deletion review. Show affected chats and derived memories before a deletion. |
| Providers | Local model and availability. Remote-assisted chat: None (local only), Claude Opus 5.5, Claude Sonnet 5.5 or Codex GPT-6.2 Sol, each with its availability or the reason it is unavailable, what the provider keeps, and whether it can be used for session-only chats. Choosing a provider here only makes it available for explicit selection in the composer. |
| Schedule Maxing | Disconnected by default; connect to loopback or explicitly enable hosted access, select account and planning zone, inspect freshness, disconnect. Hosted access requires network permission independent of remote model consent. |

## Reading and writing

Center transcript and composer on the same axis, capped at 720 px with 24 px side gutters (16 px narrow). Left-align both speakers. Give the user's words a pale inset panel that fits the text; place replies directly on the canvas. Use small speaker labels **You** and **Reflection**. Expose message time and sources on demand. Keep help reachable from the composer and review screen, including a bundled immediate-help card when offline.

The composer starts at two lines and grows to six lines or one-third of available center height, whichever is smaller. Additional lines scroll within the field. Keep the label, current **Feeling** and action row visible. Offer **Depressed, Tired, Lost, Sad, Ready** as five text options with a check beside the current selection. Require an explicit selection before the first model request; let the user write first. Selecting a feeling returns focus to the editor and changes the next request. It never rewrites a previous turn.

**Session options** groups two separate labeled controls. **Depth** offers Light, Standard (default) and Deep. **Reflection approach: [current]** opens a submenu of the guided reflection approaches, each with its psychology term as a secondary label. A session starts with the default from Settings → Sessions; choosing another approach here overrides it for this session only, from the next message sent. Display their current values in the popover and in the initial session setup. Let users change either mid-session with one selection. For Tired + Deep, keep the immediate reply short and stay with one concern across turns. The visible Feeling control stays attached to the composer even when other settings are closed.

Immediately above the input, **Context (n)** opens the session's contexts (check to include, **New context…**, **Manage contexts…**) and, below them, the goals those contexts bring in. Contexts and goals are the only material replies use. Selected contexts show as tags with ✕. On the right, the processing mode menu shows **Local only** or **Remote-assisted · [provider]**; it switches modes, explains why remote is unavailable, and offers **Show what was sent last**. A remote Send first shows “Reading your message on this computer…” (routing) with Stop. When the destination or a source is new, a review sheet shows the destination, what the provider keeps, the warning that the text goes as written, each section with **Remove** and editable text, and the app instructions; only **Send to [provider]** transmits it. Cancel keeps the draft and offers **Reply locally instead** or **Write without a reply**. Remote messages are labelled and offer **What was sent**; a message whose delivery is unknown offers Retry only. Suggestions from a remote reply appear as cards under it: a new goal (**Accept**, **Adjust…**, **Dismiss**), a met milestone (**Confirm**, **Not yet**), or a goal note (**Save note**, **Edit…**, **Dismiss**). Contexts are updated when the session ends. Keep scheduling details out of the model request unless the user includes a specific coarse aggregate.

## Progress and navigation

Show the contexts in this session, the goals in view and the most recent progress entry. Use the user's words and date, e.g. “Tuesday · Opened one practice question.” A setback can occupy the same row. Omit empty slots. Before the first entry, show **Choose a goal** and a single sentence explaining that approved progress will appear here. Reserve no space for charts, scores, streaks or generic encouragement.

| Quick link | Destination in the center |
| --- | --- |
| Goals | Add goal (title, intended outcome, contexts, milestones). Each goal: progress such as “2 of 4 milestones met”, editable title, outcome, status and contexts, milestones with a met checkbox and criteria, dated notes, and **Complete goal** when all are met. |
| Contexts | Named documents: edit name and text, add or remove from this session, delete with a preview of affected goals. Linked goals show their shared progress. |
| Achievements | Completed goals with completion date, milestones, notes and contexts. |
| Progress | Dated progress and setbacks for the selected goal, newest first, with **Record progress**. With no selected goal, show recent entries across goals. |
| Session summary | What End session saved: the detailed summary, each context's new entry, goal notes and milestones met, with **Continue session**, **Undo changes to contexts and goals** and **Open contexts**. During an open session explain that ending works like a commit, with **End session** as an explicit action. Opening the link alone keeps the session open. |

Each destination has **Back to conversation**. Preserve the selected session, transcript scroll anchor, composer text, caret and focus target. Close a narrow drawer after a link is chosen. A progress read error appears in its own panel with “Progress unavailable” and **Retry**; distinguish it from a successful empty result. Retain already loaded entries with their last-read time.

A connected scheduler may add one relevant line beneath the next step, e.g. “Tomorrow · Busy 09:00–09:30.” Its detail shows source, zone, last fetch and whether the plan is stale; hosted reads can miss unsynced desktop edits. Hide the line when disconnected. A failed read shows “Schedule unavailable” in that slot while reflection continues. In the MVP a suggested task can only be saved as a local next step. In a later release **Review scheduler change** opens a center sheet showing destination account and every proposed field, including task ID, name, category, duration and preferred date. **Create task** approves only that payload. Any placement generation gets its own range, zone, mode, fingerprint and approval. Keep the sidebar read-only.

## Dictation and Send to Dot

The dictation button is a microphone icon beside **Write without a reply**; its name (**Dictate**, **Stop dictation**, **Transcribing…**) is its accessible label and shows as a tooltip. While recording, a bar above the input shows “● Recording m:ss · nothing is sent” with **Cancel**, and the icon becomes a stop square. While transcribing, the bar says “Transcribing on this computer… you can keep editing” and the button is disabled. The text lands at the cursor position where recording stopped. Settings → Dictation holds the microphone picker (System default first, unplugged choices named), the speech-model status with its one-time **Download speech model** button, CPU or GPU, and the language.

There is no Send to Dot button in the composer. A request for Dot made in the chat is sent with the answer, and a **Message for Dot** card under the answer shows the exact text and the result: “Sending to Dot…” (no buttons); “✓ Sent to Dot. Slack confirmed it.” with **Open in Slack**; “Delivery unknown…” with **Open in Slack** and **Send again…** (asks first); the handoff text with **Copy and open Slack**; or “Not sent.” with the reason and **Try again**, **Edit…** and **Dismiss**. Before setup the card says it wasn't sent and offers **Set up Send to Dot**, **Edit…** and **Dismiss**; once set up, **Send to Dot**. When the answer left out the Dot part, a muted line says the user's own words were used. Only a Slack-confirmed post says Sent. Settings → Send to Dot holds the token field, Dot's name or member ID, **Check and save**, the verified IDs, **Open DM in Slack** and **Remove**.

## Requests in the chat

A request in the user's own words ("I booked the exam", "pause the reading goal") is answered normally, and the change shows as a card right under the answer, headed **Your request · …** for goal actions and **Suggestion · …** for changes the answer proposes. Cards: a change with one primary action (**Confirm**, **Accept change**, **Pause goal**, **Complete goal**, **Delete goal…** with a second confirmation) and **Cancel** or **Dismiss**; a notice (**The change wasn't drafted**, **No message for Dot**) with **OK**. A change that can no longer be applied (a met milestone, a goal with open milestones) shows with its button disabled. The answer mentions a pending card in one sentence and never says a change is made before it is.

## Session states and review

| State | Visible behavior |
| --- | --- |
| First launch or empty session | Open the blank conversation with “How are you feeling?” beside the selector. Show storage, local route, depth and approach. Focus Feeling. With no local model, offer **Write without a reply** and a link to Providers. No account is needed. |
| Resumed session | Restore settings, draft and reading position. Focus the composer when resuming writing. A conversation that is being saved opens read-only with access to its summary page. A reviewed session opens read-only with **Continue session**, which reopens the composer; a remote-assisted session keeps its provider conversation. |
| Reply pending | Keep previous messages and the submitted turn in place. Replace Send with **Stop** and show “Preparing reply” beside it. Let the user read or draft the following turn. Only follow new replies when already at the bottom; otherwise offer **Jump to latest**. |
| Failed or stopped reply | Mark the affected turn “Reply unavailable” or “Stopped.” Offer **Retry** or **Edit message**, retain other draft text, and keep manual journaling available. A remote retry reopens its preview. Late results cannot replace the next turn. |
| Switching or closing | Preserve each saved session's draft locally, including unsent edits. Session-only drafts survive navigation in RAM. Before closing one with content, explain what will be lost and offer **Keep open**. A saved session can be left without ending it. |
| End requested | Settle the current reply first (wait or Stop). For unsent text offer **Return to draft** or **Save as final journal entry**. End pauses the transcript while the summary is written (“Writing the summary…” with **Stop and write it myself** and **Return to chat**); the transcript remains readable. |

When the summary is ready, a saved session is committed at once and the status line says what was saved (“Session saved: summary, 3 context updates and 2 goal notes”). The Session summary page lists it in plain paragraphs: the summary, **Added to your contexts** (context name and entry), **Goals** (notes and ✓ milestones met), and quiet lines for suggestions left unconfirmed or items skipped. **Undo changes to contexts and goals** appears until used. A session-only chat shows the same preview with **Save to this device** and **Don't save**. A failed summary offers **Retry**, **Write summary myself** (a text box; contexts and goals unchanged) and **End without a summary**, plus **Return to chat**.

## Appearance and input

Use the [asset inventory and theme previews](logos/README.md) when choosing files. Select the light or dark variant for the surface underneath it. The app mark stands alone until a product name is confirmed. The feeling selector pairs each icon with its text label. Reserve the session-complete illustration for a finished review; an interrupted save keeps the review and its recovery action visible.

Default to **Light**. Settings → Appearance changes the theme immediately while preserving input and focus. Use flat surfaces, 1 px borders on fields, a 6 px corner radius where supported, and a solid accent fill only for the primary action in each region. Space adjacent controls by 8 px, groups by 16 px and speaker turns by 24 px. Prefer native rectangular controls where a custom shape would compromise accessibility.

| Color role | Light | Dark |
| --- | --- | --- |
| Background | `#FCFEFE` | `#102426` |
| Panel | `#EAF6F6` | `#193335` |
| Text | `#173638` | `#E5F5F4` |
| Muted text | `#466467` | `#ABC5C4` |
| Border | `#718D8F` | `#799597` |
| Accent | `#00676B` | `#84DFDB` |
| Focus | `#0058A3` | `#B3D6FF` |

Use the theme background color for text on filled accent buttons. Muted text on the panel is the lowest text contrast among the specified pairings (5.80:1 light, 7.35:1 dark). For the focus indicator use a 2 px outer ring with a 2 px background gap. Every actionable control has a text or accessible name, a visible focus state and a minimum 32 px target. Pair selection with a check and errors with a message and recovery action. Respect Windows high-contrast colors and display scaling.

Use **Source Sans 3** if installed with **Segoe UI** fallback. At 100%, set transcript and input to 17 px regular with roughly 26 px line spacing, control labels to 15 px, metadata to 14 px, and session titles to 20 px semibold. Align controls to a 4 px spacing grid. Use native text selection, wrapping and system font scaling.

**Keyboard.** F6 / Shift+F6 cycles visible regions; Tab / Shift+Tab moves within and between controls in visual order. Arrow keys navigate session lists and selector options; Enter selects, Escape closes a popover or drawer and restores focus. Tab stays inside a modal review sheet while it is open. Ctrl+N opens New session, Ctrl+L focuses the composer, Enter (or Ctrl+Enter) invokes the displayed Send or Review & send action, and Shift+Enter or Ctrl+Shift+Enter inserts a new line. While a reply is being prepared, Enter does nothing; Stop cancels it. In a remote preview require explicit activation of its named confirmation button; the composer shortcut cannot confirm it. Announce completion or error once via accessible status text without moving focus during background work.

## Example session

Choose **New session**, select **Tired**, and leave **Saved on device** and **Local only** selected. In Session options choose **Deep** and keep **Talk it through**. Type “I opened my practice sheet yesterday” and press Enter. The app asks one short follow-up. Open **Progress** to see Tuesday’s saved note, then **Back to conversation** to continue at the same turn. Say that opening just one question helped. Choose **End session**, edit the proposed strategy to “Opening one question helped yesterday,” approve it, and discard a suggested morning preference. **Finish review** saves one confirmed strategy. The next session can offer that strategy in Context.

## MVP and verification

Ship local chat, both storage modes, three session controls, draft recovery, end review, goals, progress and optional read-only Schedule Maxing. Remote previews apply only to qualified adapters. Scheduler writes follow the roadmap.

- [ ] At 1280, 960 and 600 px, verify expected panel docking, independent scrolling, anchored Settings, reachable Help and an unobscured composer. Repeat at 200% text scale.
- [ ] Start and leave an empty session, resume a draft, and switch between two sessions. Check discreet titles, ordering, caret and scroll restoration. Restart and verify only saved drafts return.
- [ ] Change each session setting while typing. Verify the selected feeling remains visible and the pending turn keeps its original settings.
- [ ] Set a default approach in Settings → Sessions, start a new session, then override it in Session options while a reply is pending. Verify the pending reply keeps its approach, the next one uses the override, the default is unchanged and another session still starts with the default.
- [ ] Switch a session to remote-assisted, review and edit the preview, decline once and send once. Verify nothing is sent on decline, the draft stays, and a new context triggers a new review.
- [ ] Using the keyboard, reach both drawers, Settings, each quick link, the context picker and review. Confirm focus returns to the opener and remains visible in both themes.
- [ ] Simulate a slow, failed and cancelled reply while reading earlier turns. Preserve the transcript and draft, announce each status once, and keep retries attached to the correct turn.
- [ ] With a mock remote adapter, cancel a send, edit a preview and review a summary. Verify each transmission requires a fresh explicit approval and local-only mode sends nothing externally.
- [ ] Compare empty, unavailable and stale progress data. Verify an imported commitment never becomes a win or a scheduler write.
- [ ] End a session that touched two contexts and a goal; verify each context gains one dated entry, the goal a note, and Undo restores them. Continue the session, end again, and verify only the new turns are summarised.
