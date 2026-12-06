# Personal reflection and follow-through

This is a plan for a private, Windows-first desktop app. A conversation can be useful on its own. When you want to carry something forward, you can save a goal, record a setback, or choose a small next step. You decide what the next conversation may remember.

## One session

1. Choose **Tired**, **Deep**, and **Talk it through**, and optionally your **Study** context. The three controls are independent. Tired keeps each reply short. Deep lets you stay with one concern over several turns. You can change any control as you go.
2. Start with “I keep putting off my practice sheet.” The app shows the context it proposes to use, including your previously approved goal of studying twice this week. You can remove that goal for this turn. A reply might say, “Getting started sounds tiring. What part feels hardest today?” You can pause here.
3. Later you say, “Opening just the first question helped yesterday.” If you connect Schedule Maxing, the app can show whether tomorrow already looks busy. You choose “Try one question for ten minutes” as a next step. In the first release this stays in the reflection app.
4. Select **End session**. Review the draft summary and its sources. Edit “Short sessions always help” to “Opening one question helped yesterday,” approve it, and discard a suggestion that you prefer mornings. Choose **Finish review** to save your decisions. The approved observation can now appear in a future conversation.
5. Next time, you can report “I opened the sheet but stopped there.” It can be recorded as progress in your own words. You can change the next step or leave it open.

## Where the words go

**Local only** is the default. Replies come from the model running on this computer (Ollama), and nothing leaves the device. Saved chats, contexts, goals and reviewed memories live in your private app folder. A **session-only** chat stays in working memory and is lost when the app closes unless you explicitly save selected items. If the model is unavailable, you can still write, review your goals and end the session manually.

**Remote-assisted** is a choice you make per session in the composer's mode menu, after picking a provider in **Settings → Providers**. For each remote turn:

1. The model on this computer makes a private copy of everything that would go out: your message, the selected contexts, the goals linked to them, and any earlier turns the provider hasn't seen. It trims detail that doesn't matter and replaces names, places, organisations, dates and contact details with placeholders such as `[PERSON_1]`. The originals and the placeholder list stay on this computer, and replies show the real names again here.
2. Before the first send, and again whenever the destination changes or a new source is included, you review that copy. You can remove a context or edit any part. Nothing is sent until you choose **Send**. **Show what was sent last** in the mode menu, and **What was sent** under each remote message, show the exact request later.
3. Only that request reaches the provider. It runs through the provider's own app on this computer with every tool, plugin and integration turned off, in an empty folder, so it has no access to Reflection's database, files, credentials or Schedule Maxing.

Redaction can miss details, and an unusual story can still identify someone. What earlier turns sent stays in the provider's conversation even if you later remove a context or tag. If the private copy can't be made or you decline, nothing is sent and your words stay in the composer, where you can reply locally or write without a reply. The raw text is never sent instead.

| Provider | What it keeps |
| --- | --- |
| Claude Opus 5.5 or Sonnet 5.5, medium effort, through Claude Code | Claude Code keeps a plaintext transcript of the redacted conversation on this computer (under `.claude\projects` in your user folder) for 30 days by default so it can be resumed. Anthropic keeps it according to your account: on consumer plans 30 days, or up to five years if you allow your chats to be used for training; on commercial plans 30 days by default. |
| Codex GPT-6.2 Sol, medium reasoning, through the Codex app's command-line client | Codex keeps the conversation on this computer so it can be resumed. OpenAI's documentation does not state how long Codex conversations are kept or whether they are used for training when you sign in with ChatGPT, so Codex is not offered for session-only chats. |

Each Reflection session has one provider conversation. Once something was sent, its provider stays fixed for that session, and reopening a saved session continues the same conversation. If that conversation can't be continued, the session becomes local only; the app never quietly starts a new one. **Session only** controls what Reflection stores; what happens on the provider's side depends on the provider. The help card works the same in every mode. A separate choice controls connecting to a hosted scheduler. Neither connection is required for journaling.

## Ending and continuing a session

**End session** works like a commit. The review drafts a summary of the session and lists what could be saved, including suggested context updates and goal changes. **Finish review** saves the items you approve, together, and applies the context updates. The session isn't closed for good: open it again and choose **Continue session** to keep talking. In a remote-assisted session the same Claude or Codex conversation continues, so the provider still has the earlier turns. The next **End session** reviews only what came after the last one, and its summary is added after the earlier summary.

In the composer, **Enter** sends. **Shift+Enter** or **Ctrl+Shift+Enter** starts a new line.

## Asking for changes in the chat

You can ask for changes to your goals in your own words, in local and remote-assisted chats alike:

| You say, for example | The app offers |
| --- | --- |
| “I booked the exam!” | Mark the milestone **Book the exam** as met. If it already is, it says so. |
| “The mock test isn't actually done” | Mark that milestone as not done. |
| “Change my running goal to a 10k” | A goal change: new title, outcome or milestones, shown against the goal as it is now. |
| “Add a milestone to the exam goal: review chapter 4” / “Remove the shoes milestone” / “Rename the booking milestone to ‘Book the June exam’” | The milestone change. |
| “Add a new goal: learn to swim this summer” | A new goal with milestones, linked to the session's contexts. |
| “Pause / resume / close the reading goal” | The status change. |
| “Mark the exam goal as complete” | Completing it, or a list of the milestones still open. |
| “Delete the reading goal” | Deleting it, after a second confirmation that says what goes with it. |
| “Note on my running goal: ran 3 km” | A dated note. |
| “Add to my Study context that the exam moved to June” | A context addition, decided in the session review like other context updates. |

Each request becomes a card under your message, and nothing changes until you confirm it. If the app can't tell which goal or milestone you mean, it asks with a short list. The reply mentions the card in a sentence.

How it works: a quick check on this computer skips messages that don't mention a goal, milestone, note or context, or the name of one of your goals or milestones. For the rest, the local model reads the message and your goal list and names the request and the item. The app then checks that item against your words and its current state, so it won't mark a met milestone again or complete a goal with open milestones. Fixed rules cover clear commands when the local model is unavailable. Wording a new goal or a goal change is the only step that needs writing. In a remote-assisted session the provider writes it, with the same redaction and preview as the rest of the turn; otherwise the local model does. If the provider leaves it out, a card says so. On synthetic tests with qwen3.5:9b, 31 of 32 tuning phrasings and 19 of 20 held-out phrasings were recognised exactly, with no false positives, in about 1 second per message (`tools\eval_requests.py`).

## Contexts, goals and Achievements

- **Contexts** are short documents about parts of your life, such as Study, Work or Family, in your own words. Pick one or more for a session from **Context (n)** above the composer; they appear as tags you can remove with ✕. A chat works fine with none. Selected contexts are used in local and remote replies. Manage them under **Contexts** in the right panel.
- **Suggested context changes.** When you share something new, the reflection side can suggest adding to or correcting one context. You see the target, the change and the message it came from. These are decided in the end-of-session review and saved together when you choose **Finish review**. A change never goes into more than one context. If you edited the context after the suggestion was made, the review shows the current text and lets you review the suggestion against it; a newer edit is never overwritten.
- **Goals** belong to one or more contexts and are stored once, so every context shows the same progress. Each goal has milestones with an observable way to tell they're done, optional dated notes (note, progress or setback), and is active until completed. Progress is counted from milestones you confirm, for example **2 of 4 milestones met**. In remote-assisted chat the reflection side can suggest a new goal (**Accept**, **Adjust**, **Dismiss**), a change to an existing goal, a met milestone (**Confirm**, **Not yet**) or a note; nothing is saved until you accept. Setbacks are notes; a met milestone only reopens when you untick it yourself. In local chat these suggestions come from the end-of-session review.
- **Changing a goal in chat.** Ask, for example, to turn a 5k goal into a 10k. The suggestion shows each change against the goal as it is now: a new title or outcome, and milestones to add, reword or remove. Choose **Accept change**, **Adjust…** to edit it first, or **Dismiss**. A reworded milestone keeps its met or open status. If a milestone it names was removed since, or the goal was completed, it can't be applied. You can always edit a goal yourself on the Goals page.
- **Achievements.** When every milestone of a goal is met, the app offers to complete it. Completed goals move to **Achievements** in the right panel, with their completion date, milestones, notes and contexts, and leave the active list and reply context.
- **Deleting.** Deleting a context removes its text from this computer. Goals linked to it keep their milestones and notes but lose the link, and sessions stop including it. A context that is an active goal's only context can't be deleted until the goal is linked to another one. Deleting can't take back anything already sent to a provider. Deleting a chat leaves context changes, goals and milestone updates you approved from it in place.

The app supports self-guided reflection and planning. For diagnosis or medication questions it can help you write down observations or questions to discuss with a qualified clinician. If you indicate immediate danger, the app offers brief, locally available guidance to seek immediate human help. You control whether to contact anyone.

## First release

The usable MVP includes local chat, pause/resume, all five feeling labels and three depths, ten guided reflection approaches, reviewed memory, editable goals and progress, and optional read-only Schedule Maxing context. Remote adapters depend on proving their isolation. Approved scheduler writes can follow.

The guided reflection approaches are **Talk it through** (person-centered, the default), **Examine a thought** (CBT-informed), **Reconnect with what matters** (ACT-informed), **Find a next step** (solution-focused), **Try a small activity** (behavioral activation), **Think through a change** (motivational interviewing), **Explore your story** (narrative), **Practice a skill** (DBT-informed skills), **Explore meaning and choices** (existential) and **Notice recurring patterns** (psychodynamic-informed). They shape the kind of questions you're asked. They are not therapy, and any exercise stays optional.

## Running the app

Everything above works except the Schedule Maxing connection.

1. Install [Ollama](https://ollama.com) and pull a model, for example `ollama pull qwen3.5:9b`. Without a model you can still write, review goals and end sessions manually.
2. Start `dist\Reflection.exe`, or run `.venv\Scripts\python -m app` from source.
3. Data is stored in `%LOCALAPPDATA%\Reflection\reflection.db`. Settings → Privacy & storage has export, backup and restore. To delete a chat, right-click it in the session list.
4. Choose the default reflection approach in **Settings → Sessions**. New sessions start with it, and a resumed session keeps the approach it was saved with. To change it for one session, open **Session options → Reflection approach**. The change applies from your next message. A reply that is already being prepared keeps the approach it started with.
5. Optional remote-assisted chat: sign in once to Claude Code (`claude`) or to the Codex app, then choose the provider in **Settings → Providers**, which shows whether each one is available and why not. Local redaction needs the Ollama model running.

Developer commands are listed in [AGENTS.md](AGENTS.md). The local-worker experiment that produced part of the code is described in [worker_performance.md](worker_performance.md).

- [Roadmap and acceptance criteria](roadmap.md)
- [First milestone feasibility worksheet](feasibility.md)
- [Architecture, data flows and integration contract](architecture.md)
- [Decisions, sources and feasibility checks](decision.md)
- [Desktop layout and interaction design](UI%20design.md)
- [Visual asset inventory and theme previews](logos/README.md)
