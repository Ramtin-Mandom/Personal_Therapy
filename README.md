# Personal reflection and follow-through

This is a plan for a private, Windows-first desktop app. A conversation can be useful on its own. When you end a session, what came out of it is saved into your contexts and goals, which later conversations use.

## One session

1. Choose **Tired**, **Deep**, and **Talk it through**, and optionally your **Study** context. The three controls are independent. Tired keeps each reply short. Deep lets you stay with one concern over several turns. You can change any control as you go.
2. Start with “I keep putting off my practice sheet.” Replies use only your selected contexts and the goals in them, such as studying twice this week. A reply might say, “Getting started sounds tiring. What part feels hardest today?” You can pause here.
3. Later you say, “Opening just the first question helped yesterday.” If you connect Schedule Maxing, the app can show whether tomorrow already looks busy. You decide to try one question for ten minutes tomorrow. In the first release nothing is written to the scheduler.
4. Select **End session**. The app writes a detailed summary and adds what came out of the conversation to your Study context, for example “Opening just the first question helped.” There is nothing to approve. The Study context now carries it into future conversations, and **Undo** is there if you don't want it.
5. Next time, you can report “I opened the sheet but stopped there.” The Study context already holds what you learnt last time, and the end of this session adds today's part.

## Where the words go

**Local only** is the default. Replies come from the model running on this computer (Ollama), and nothing leaves the device. Saved chats, contexts, goals and reviewed memories live in your private app folder. A **session-only** chat stays in working memory and is lost when the app closes unless you explicitly save selected items. If the model is unavailable, you can still write, review your goals and end the session manually.

**Remote-assisted** is a choice you make per session in the composer's mode menu, after picking a provider in **Settings → Providers**. For each remote turn:

1. The model on this computer reads your message first and decides what it needs besides an answer: a message for Dot, a change to your goals, or nothing (see **How a message is handled** below). The app builds the request from your message, the selected contexts, the goals linked to them and any earlier turns the provider hasn't seen, as you wrote them, names and details included. When you asked for something, an **APP REQUEST** section tells the provider what to include.
2. Before the first send, and again whenever the destination changes or a new source is included, you review that request. You can remove a context or edit any part. Nothing is sent until you choose **Send**. **Show what was sent last** in the mode menu, and **What was sent** under each remote message, show the exact request later.
3. Only that request reaches the provider. It runs through the provider's own app on this computer with every tool, plugin and integration turned off, in an empty folder, so it has no access to Reflection's database, files, credentials or Schedule Maxing.

In every remote-assisted chat, formal or yapping, the provider may search the web to answer (its only tool), for example when you ask about current events or sources. What it searches for is up to the model, based on the conversation you approved. Names and details are not hidden from the provider: read the preview, and remove or edit anything you don't want to share. What earlier turns sent stays in the provider's conversation even if you later remove a context or tag. If you decline, nothing is sent and your words stay in the composer, where you can reply locally or write without a reply. Remote-assisted chat works even when the local model is unavailable; fixed rules then decide what the message needs.

| Provider | What it keeps |
| --- | --- |
| Claude Opus 5.5 or Sonnet 5.5, medium effort (high in yapping sessions), through Claude Code | Claude Code keeps a plaintext transcript of the conversation on this computer (under `.claude\projects` in your user folder) for 30 days by default so it can be resumed. Anthropic keeps it according to your account: on consumer plans 30 days, or up to five years if you allow your chats to be used for training; on commercial plans 30 days by default. |
| Codex GPT-6.2 Sol, medium reasoning, through the Codex app's command-line client | Codex keeps the conversation on this computer so it can be resumed. OpenAI's documentation does not state how long Codex conversations are kept or whether they are used for training when you sign in with ChatGPT, so Codex is not offered for session-only chats. |

Each Reflection session has one provider conversation. Once something was sent, its provider stays fixed for that session, and reopening a saved session continues the same conversation. If that conversation can't be continued, the session becomes local only; the app never quietly starts a new one. **Session only** controls what Reflection stores; what happens on the provider's side depends on the provider. The help card works the same in every mode. A separate choice controls connecting to a hosted scheduler. Neither connection is required for journaling.

## Yapping mode

Some sessions are just for fun: you talk about educational, political or historical topics with the model, in a debate, learning or exploring way. Before the first message of a new session, choose **Mode: Formal** (a reflection session, as before) or **Mode: Yapping**, next to Storage. On the phone this choice is at the top of a new session on Talk. The mode is fixed once you send the first message, and every session from before modes existed is Formal.

In a yapping session:
- You don't pick a feeling. Under **Session options**, choose a **style** instead of a reflection approach:
  - **Debate**: it takes a side and argues it, and pushes back on yours.
  - **Learn**: it explains clearly, with examples, and checks you've got it.
  - **Explore** (the default): it follows your curiosity and connects ideas.

  You can change the style and depth during the session.
- Add contexts under **Context** if you want background. They're sent as reference only and never changed. Goals aren't sent.
- The model gets a short guide on laying out answers (the direct answer first, short paragraphs, one per person, book or period, accurate and fair on contested topics) plus the style and depth, and nothing about the app's workflow. In Debate it argues a side and says that it's arguing.
- Replies come from the local model, or from Claude or Codex when you switch the session to **Remote-assisted** (bottom right of the composer), the same as in formal sessions. A remote yapping turn is just you and the model talking: the model gets the same short guide, style and depth, and is asked to list its sources at the end, and the request is your message as you wrote it, after any contexts you selected and earlier conversation the model hasn't seen, never your goals. The model may search the web to answer, thinks at high effort instead of medium, and its answer is plain text; links are moved to a Sources list at the end. You review it before the first send, and again whenever it would include something new.
- Messages aren't routed (the local model doesn't read them first), so nothing goes to Dot and no goal changes are suggested, even if the remote answer tries to suggest some.
- The safety rules are the same as in formal sessions: the help card for danger cues, and no diagnosis or medication advice.
- **Close session** writes nothing: no summary, no commit, and no changes to contexts or goals, so there's nothing to undo. The transcript stays saved (unless the session is session-only), and **Continue session** reopens it.

## Ending and continuing a session

**End session** works like a commit, with nothing to approve item by item. The model on this computer reads the conversation and saves, all at once:

- a **detailed summary**: several paragraphs on what you talked about, how you felt, what you decided or paused, next steps and open questions;
- the **resolution for each context** the conversation touched, as a dated entry in your own voice, for example “6 Dec 2026: I booked the exam for 14 June. I'll revise chapter 4 first.” Only your existing contexts are updated; one change can go to several (an extra work shift to pay rent goes to both Work and Home);
- a **note on each goal** it concerned, and the milestones you said are done.

The Session summary page shows exactly what was added. **Undo changes to contexts and goals** reverses it, except in a context you edited since, which keeps your text. Suggestion cards you didn't confirm in the chat are left out. A session-only chat asks once, **Save to this device** or **Don't save**, because your contexts are on this device. If the local model can't write the summary, you can retry, write it yourself, or end without one.

The summary is always written on this computer, also in remote-assisted sessions. It takes about 15–20 seconds with qwen3.5:9b. It can still overstate a detail (for example “decided” where you said “might”); the context entries are short, so check them on the summary page.

The session isn't closed for good: open it again and choose **Continue session** to keep talking. In a remote-assisted session the same Claude or Codex conversation continues. The next **End session** covers only what came after the last one, and its summary is added after the earlier summary.

Replies use only your contexts and goals: the contexts you select for the session, and the goals linked to them (or your pinned goal when none is selected). Memory saved by earlier versions isn't used any more; you can still see and delete it under Settings → Privacy & storage.

In the composer, **Enter** sends. **Shift+Enter** or **Ctrl+Shift+Enter** starts a new line.

## Asking for changes in the chat

You can ask for changes to your goals in your own words, in local and remote-assisted chats alike:

| You say, for example | The app offers |
| --- | --- |
| “I booked the exam!” | Mark the milestone **Book the exam** as met. |
| “The mock test isn't actually done” | Mark that milestone as not done. |
| “Change my running goal to a 10k” | A goal change: new title, outcome or milestones, shown against the goal as it is now. |
| “Add a milestone to the exam goal: review chapter 4” / “Remove the shoes milestone” / “Rename the booking milestone to ‘Book the June exam’” | The milestone change. |
| “Add a new goal: learn to swim this summer” | A new goal with milestones, linked to the session's contexts. |
| “Pause / resume / close the reading goal” | The status change. |
| “Mark the exam goal as complete” | Completing it; the card can't be applied while milestones are open. |
| “Delete the reading goal” | Deleting it, after a second confirmation that says what goes with it. |
| “Note on my running goal: ran 3 km” | A dated note. |
| “Add to my Study context that the exam moved to June” | A context addition, saved when you choose **Add to context**. |
| “I'm exhausted, put a rest day on my calendar for Friday” / “Send this to Dot: …” | A message for Dot, sent to Dot right away (see Send to Dot below). |

Each change is a card under the answer, and nothing changes until you confirm it. The answer mentions the card in a sentence. If the answer leaves out the change you asked for, a card says so; ask again, or make it on the Goals page.

### How a message is handled

The model on this computer is the go-between for you, the model that answers, the app and Dot. For every message:

1. **Route.** A quick check on this computer skips messages that don't mention a goal, milestone, note or context, the name of one of your goals or milestones, or Dot, a schedule, calendar or reminder: they get a normal answer with no extra step. For the rest, the local model reads the message and your goal list and decides what it needs besides an answer: **Dot** (something to pass to Dot) and/or **goals** (a change to your goals, milestones, notes or contexts). It has to quote the words in your message that ask for it, and the app checks the quote is really yours, so “my calendar is a mess” doesn't count. Clear commands such as “send this to Dot”, “put … on my calendar” or “pause my running goal” always count; when the local model is unavailable, fixed rules decide.
2. **Ask.** The answering model is Claude or Codex in a remote-assisted chat, or the local model in a local chat. It gets the instruction for what was routed, with your quoted request, and answers in one fixed format: `answer` (what you read), `dot` (the message for Dot) and `proposals` (the changes, naming goals by their labels G1, M1, C1). Claude Code and Codex enforce that format, and so does Ollama.
3. **Split.** The app takes the output apart without a model: the answer goes into the chat, the Dot part goes to Slack (see Send to Dot below), and each proposal becomes a card you confirm. A part that wasn't asked for is dropped, so an answer can't message Dot or delete a goal on its own initiative. If the answer leaves out the message for Dot, your own quoted request is sent instead; a missing goal change becomes a notice. If the local model breaks the format, it answers again in plain text and the same rules apply.

On synthetic tests with qwen3.5:9b, the router routed 32 of 32 tuning phrasings, 20 of 20 held-out phrasings and 14 of 14 messages about Dot as expected, with no false positives on plain talk, in about 0.6 s per message (`tools\eval_requests.py --set tuning|held-out|dot`; add `--answer` to see the local model's answer and message for Dot). In local chats the 9-billion-parameter model's wording for Dot varies more than Claude's or Codex's would: it sometimes reuses your own words or adds a detail such as a reminder time.

## Voice dictation

Click the microphone button (**Dictate**) next to **Write without a reply** and speak. A bar shows **● Recording** with a timer; click the button again (it shows a stop square: **Stop dictation**) when you're done, or **Cancel** to throw the recording away and keep your draft as it was. The words are added to your draft at the cursor, and anything you type meanwhile is kept. Dictation never sends anything: edit the text, then press **Send** as usual, and it follows the same privacy path as typed text.

Speech is recognised on this computer by Whisper (faster-whisper), a dedicated speech recognizer. The local chat model can't do it: `qwen3.5:9b` is text and vision only. Audio stays in memory, the microphone is released the moment you stop or cancel, the recording is discarded right after transcription, and neither audio nor text is logged. A recording stops by itself after five minutes.

**Setup (once):** Settings → Dictation → **Download speech model**. This downloads the multilingual Whisper *small* model, about 485 MB, from Hugging Face into the app's data folder. After that dictation works offline. Setting the language under **Language** makes it faster (about 2 s for 7 s of speech, against 3.7 s with automatic detection, measured on this computer). It runs on the CPU by default, so it works while the chat model fills the GPU (on an 8 GB card like the 3060 Ti); **GPU** is an option when NVIDIA's CUDA libraries are installed, and falls back to the CPU if they aren't. Pick a microphone under **Microphone** (**System default** until you choose). The choice is remembered by name; if that microphone is unplugged, the app says so before recording and you can pick another.

**Check it yourself on Windows:** choose your microphone in Settings → Dictation. Type “Today I felt ” in the message box, click the microphone button, say “calmer than yesterday”, and click it again to stop. The words appear after “felt”. Edit them, and confirm that nothing appears in the conversation and no reply starts until you press **Send**.

## Send to Dot

Dot is your scheduling assistant in Slack. Ask for it in the middle of a chat, in your own words and alongside anything else you're saying: “I'm wiped out this week, put a rest day on my calendar for Friday”, “remind me to call the dentist tomorrow at 9”, or “send this to Dot: Hello Dot”. You get the normal answer to everything you said, and the message for Dot is sent to your DM with Dot straight away.

How it works: the local model sees that the message has a request for Dot (step 1 above). The answering model (Claude or Codex in a remote-assisted chat, the local model in a local chat) writes its answer and, separately, the message for Dot, in the user's voice with only what Dot needs: what, when, how long. The app splits the two, shows the answer, and posts exactly the Dot part, as you, to your Slack DM with Dot: never the conversation, contexts, goals or notes. A **Message for Dot** card under the answer shows that text and how the send went. Reflection doesn't read Slack.

**Known issue (2026-12-07):** Dot doesn't act on messages the app posts. A message posted through Slack's API reaches Dot's DM (or a channel, where a test @mention also arrived) and shows as written by you, but Slack marks it as sent by an app, and Dot ignores app-posted messages: it only starts a turn for messages you type. So **Sent to Dot** means Slack delivered it, not that Dot acted on it. Until Dot accepts messages from your Reflection Slack app (a change in Dot's own backend: allow messages from your user ID posted through that app), use **Copy and open Slack** on the card and paste the message yourself.

Each message for Dot is sent once: a sent card can't be sent again, and a second click while it is on its way is ignored. The card shows one of:
- **Sent**: Slack confirmed the message in your DM with Dot.
- **Not sent**: Slack refused or couldn't be reached; **Try again** sends it.
- **Delivery unknown**: Slack didn't answer within 15 seconds. The message may or may not be there; open the conversation and check before sending again (**Send again…** asks you to confirm). Reflection never retries by itself.
- **Manual handoff**: automatic sending isn't allowed (for example the token lacks `chat:write`, or Dot doesn't accept messages). **Copy and open Slack** opens your DM with Dot in Slack Desktop with the text on the clipboard, and you paste and send it yourself. This is never labelled Sent.
- **Not set up**: before Send to Dot is set up, the card keeps the text. Set it up in Settings, then choose **Send to Dot** on the card, or **Edit…** or **Dismiss** it.

If the answer leaves out the message for Dot, your own words that asked for it are sent instead, and the card says so.

**Why a user token:** only you can post into your DM with Dot. A bot token belongs to another app and would post into that app's own DM instead, so setup refuses `xoxb-` tokens.

**Setup (once, about five minutes):**
1. Go to https://api.slack.com/apps → **Create New App** → **From scratch**, name it (for example “Reflection sender”) and pick your workspace.
2. **OAuth & Permissions** → **User Token Scopes** (not Bot Token Scopes) → add `chat:write`, `im:write` and `users:read`.
3. **Install to Workspace** (your workspace may need an admin to approve it) and copy the **User OAuth Token**, which starts with `xoxp-`.
4. In Reflection: Settings → **Send to Dot** → paste the token. The name `Dot` is filled in: replace it with Dot's name as Slack shows it, or paste Dot's member ID instead (Dot's profile → ⋯ → **Copy member ID**). Choose **Check and save**.
5. The section then shows what was verified: Dot's member ID, your DM's ID (it starts with D), the workspace and the account you'll send as. Sends go to that saved DM ID, so they don't depend on the display name. The token is stored in Windows Credential Manager (as `Reflection:slack-user-token`), never in the app's database, exports or Git; **Remove** deletes it.

**Check it yourself:** in a chat, send “Send this to Dot: Hello Dot”. The answer appears, and under it a **Message for Dot** card shows the text that was sent and **Sent to Dot**. Choose **Open in Slack** (or open your DM with Dot in Slack Desktop) and confirm that one message from you is there, and nowhere else.

## Phone access

Use Reflection from the phone app (`android-app/`) while everything stays on this computer. After logging in, the phone works on the PC's data:
- **Talk**: chat with the local model, with feeling, depth, reflection approach and contexts under **Session options**, and **End session**.
- **Sessions**: your saved sessions by name. Open one to continue it on Talk, or start a **New session**.
- **Goals**: your active goals and contexts. Tick a milestone to mark it met.
- **Summary**: what End session saved, with **Undo changes to contexts and goals**, **Continue session** and **New session**.
- **Settings**: the PC's default reflection approach for new sessions, the local model (one of those installed in Ollama on the PC), and **Log out**.

End session runs the same commit as on the PC. The phone keeps nothing: the login and everything it fetched are kept in memory only, and are gone when the app closes.

**Setup on the PC:** Settings → **Phone access** → enter a username and a password (at least 8 characters, typed twice) → **Create account** → **Start phone server**. The section shows the address to type into the phone, for example `http://192.168.1.20:8765`. Windows may ask whether to allow Reflection on private networks the first time; allow it. **Stop phone server** logs every phone out, and so does closing the app.

**On the phone:** the app opens on the login screen. Enter that address, the username and the password, then **Log in**. **Log out** is on the Settings tab.

Good to know:
- Only someone with the password can connect. Five wrong passwords from one address, or 30 in total, block logins for 10 minutes. A login lasts 12 hours, or until you stop the server or change the password.
- The password is stored as a salted PBKDF2 hash in Windows Credential Manager (`Reflection:phone_account`), never in the database, exports or backups.
- The connection is plain HTTP, so use it on your own Wi-Fi. From elsewhere, put the PC and the phone on an encrypted private network such as [Tailscale](https://tailscale.com) and use the PC's Tailscale address. Don't forward the port on your router.
- The phone sees saved sessions only; session-only chats stay on the PC.
- **Remote models from the phone.** Under Session options → **Replies from**, choose **Local model on your PC** or **Remote** (the provider chosen on the PC under Settings → Providers). For a remote turn, the PC builds the request exactly as it does for its own messages. When it needs your review (the first send, or when it would include something new), the request appears on the phone: leave out any context, goal or earlier-conversation block, then **Send** or **Cancel**. Cancel returns the message to the composer, and nothing is sent. Then the PC sends the request to Claude or Codex and the reply appears as usual. The PC window doesn't open its own review for requests from the phone.
- Goal-change cards, completing a goal, and editing goals or contexts happen on the PC. So do the settings that hold credentials or touch files: Phone access, Send to Dot, remote providers, export, backup and restore.
- When the phone talks in a session, the PC window switches to that session, so both show the same chat. One reply is prepared at a time across the PC and the phone.

**Check it yourself:** start the phone server, log in from the phone on the same Wi-Fi, open a session on the Sessions tab, send a message on Talk and wait for the reply. The PC window shows the same turns. Then **End session** on the phone. The summary appears on the Summary tab, and the session shows as saved on the PC with its context updates. Tick a milestone on Goals, and the PC's progress panel shows it.

## Contexts, goals and Achievements

- **Contexts** are short documents about parts of your life, such as Study, Work or Family, in your own words. Pick one or more for a session from **Context (n)** above the composer; they appear as tags you can remove with ✕. A chat works fine with none. Selected contexts are used in local and remote replies. Manage them under **Contexts** in the right panel.
- **Context updates.** Each context is brought up to date when you end a session (see above), or straight away when you ask for it in the chat.
- **Goals** belong to one or more contexts and are stored once, so every context shows the same progress. Each goal has milestones with an observable way to tell they're done, optional dated notes (note, progress or setback), and is active until completed. Progress is counted from milestones you confirm, for example **2 of 4 milestones met**. In remote-assisted chat the reflection side can suggest a new goal (**Accept**, **Adjust**, **Dismiss**), a change to an existing goal, a met milestone (**Confirm**, **Not yet**) or a note; nothing is saved until you accept. Setbacks are notes; a met milestone only reopens when you untick it yourself. In local chat these suggestions come from the end-of-session review.
- **Changing a goal in chat.** Ask, for example, to turn a 5k goal into a 10k. The suggestion shows each change against the goal as it is now: a new title or outcome, and milestones to add, reword or remove. Choose **Accept change**, **Adjust…** to edit it first, or **Dismiss**. A reworded milestone keeps its met or open status. If a milestone it names was removed since, or the goal was completed, it can't be applied. You can always edit a goal yourself on the Goals page.
- **Achievements.** When every milestone of a goal is met, the app offers to complete it. Completed goals move to **Achievements** in the right panel, with their completion date, milestones, notes and contexts, and leave the active list and reply context.
- **Deleting.** Deleting a context removes its text from this computer. Goals linked to it keep their milestones and notes but lose the link, and sessions stop including it. A context that is an active goal's only context can't be deleted until the goal is linked to another one. Deleting can't take back anything already sent to a provider. Deleting a chat leaves context changes, goals and milestone updates you approved from it in place.

The app supports self-guided reflection and planning. For diagnosis or medication questions it can help you write down observations or questions to discuss with a qualified clinician. If you indicate immediate danger, the app offers brief, locally available guidance to seek immediate human help. You control whether to contact anyone.

## First release

The usable MVP includes local chat, pause/resume, all five feeling labels and three depths, ten guided reflection approaches, end-of-session commits to contexts and goals, editable goals and progress, and optional read-only Schedule Maxing context. Remote adapters depend on proving their isolation. Approved scheduler writes can follow.

The guided reflection approaches are **Talk it through** (person-centered, the default), **Examine a thought** (CBT-informed), **Reconnect with what matters** (ACT-informed), **Find a next step** (solution-focused), **Try a small activity** (behavioral activation), **Think through a change** (motivational interviewing), **Explore your story** (narrative), **Practice a skill** (DBT-informed skills), **Explore meaning and choices** (existential) and **Notice recurring patterns** (psychodynamic-informed). They shape the kind of questions you're asked. They are not therapy, and any exercise stays optional.

## Running the app

Everything above works except the Schedule Maxing connection.

1. Install [Ollama](https://ollama.com) and pull a model, for example `ollama pull qwen3.5:9b`. Without a model you can still write, review goals and end sessions manually.
2. Start `dist\Reflection.exe`, or run `.venv\Scripts\python -m app` from source.
3. Data is stored in `%LOCALAPPDATA%\Reflection\reflection.db`. Settings → Privacy & storage has export, backup and restore. To delete a chat, right-click it in the session list.
4. Choose the default reflection approach in **Settings → Sessions**. New sessions start with it, and a resumed session keeps the approach it was saved with. To change it for one session, open **Session options → Reflection approach**. The change applies from your next message. A reply that is already being prepared keeps the approach it started with.
5. Optional remote-assisted chat: sign in once to Claude Code (`claude`) or to the Codex app, then choose the provider in **Settings → Providers**, which shows whether each one is available and why not. It works without the Ollama model; fixed rules then route each message.

Developer commands are listed in [AGENTS.md](AGENTS.md). The local-worker experiment that produced part of the code is described in [worker_performance.md](worker_performance.md).

- [Roadmap and acceptance criteria](roadmap.md)
- [First milestone feasibility worksheet](feasibility.md)
- [Architecture, data flows and integration contract](architecture.md)
- [Decisions, sources and feasibility checks](decision.md)
- [Desktop layout and interaction design](UI%20design.md)
- [Visual asset inventory and theme previews](logos/README.md)
