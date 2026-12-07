"""Controller part: reusable contexts, goals with milestones, Achievements and proposals made in chat.

Mixed into `Controller`, which owns the databases. Contexts, goals and milestones live in the on-disk
database. Which contexts a session uses is stored on the session row (in memory for session-only chats).
"""
from datetime import date

from app import contexts_repo, goals_repo, memory_repo, proposals
from app import sessions_repo as srepo

NOTES_IN_CONTEXT = 3


class PlanningMixin:
    # ------------------------------------------------------------------ contexts
    def contexts(self):
        return contexts_repo.list_contexts(self.store)

    def context(self, context_id):
        return contexts_repo.get_context(self.store, context_id)

    def create_context(self, name, body="", select=False):
        cid = contexts_repo.create_context(self.store, name, body)
        if select:
            self.select_context(cid)
        return cid

    def update_context(self, context_id, name=None, body=None, expected_version=None):
        return contexts_repo.update_context(self.store, context_id, name, body, expected_version)

    def context_deletion_preview(self, context_id):
        return contexts_repo.deletion_preview(self.store, context_id)

    def delete_context(self, context_id):
        contexts_repo.delete_context(self.store, context_id)
        if context_id in self.current.context_ids:
            self.unselect_context(context_id)

    def selected_contexts(self):
        """The current session's contexts, skipping any deleted since they were chosen."""
        return contexts_repo.get_many(self.store, self.current.context_ids)

    def select_context(self, context_id):
        if self.context(context_id) is None:
            raise ValueError("this context no longer exists")
        if context_id not in self.current.context_ids:
            self.current.context_ids.append(context_id)
            self._save_context_selection()

    def unselect_context(self, context_id):
        if context_id in self.current.context_ids:
            self.current.context_ids.remove(context_id)
            self._save_context_selection()

    def _save_context_selection(self):
        if self.current.id:
            srepo.set_context_ids(self.conn_for(self.current.id), self.current.id, self.current.context_ids)

    # ------------------------------------------------------------------ goals and milestones
    def goals(self, include_closed=True):
        return goals_repo.list_goals(self.store, include_closed)

    def achievements(self):
        return goals_repo.list_achievements(self.store)

    def goal(self, goal_id):
        return goals_repo.get_goal(self.store, goal_id)

    def pinned_goal(self):
        return goals_repo.get_pinned_goal(self.store)

    def add_goal(self, text, context_ids, outcome="", milestones=(), target=""):
        first = goals_repo.get_pinned_goal(self.store) is None
        return goals_repo.create_goal(self.store, text, context_ids, target=target, pin=first, outcome=outcome,
                                      milestones=milestones)

    def update_goal(self, goal_id, **fields):
        goals_repo.update_goal(self.store, goal_id, **fields)

    def pin_goal(self, goal_id):
        goals_repo.pin_goal(self.store, goal_id)

    def delete_goal(self, goal_id):
        with self.store:
            self.store.execute("DELETE FROM evidence WHERE record_id IN (SELECT id FROM progress WHERE goal_id = ?)",
                               (goal_id,))
        goals_repo.delete_goal(self.store, goal_id)

    def goal_contexts(self, goal_id):
        return contexts_repo.get_many(self.store, goals_repo.goal_context_ids(self.store, goal_id))

    def set_goal_contexts(self, goal_id, context_ids):
        goals_repo.set_goal_contexts(self.store, goal_id, context_ids)

    def milestones(self, goal_id):
        return goals_repo.list_milestones(self.store, goal_id)

    def add_milestone(self, goal_id, title, criteria=""):
        return goals_repo.add_milestone(self.store, goal_id, title, criteria)

    def update_milestone(self, milestone_id, title=None, criteria=None):
        goals_repo.update_milestone(self.store, milestone_id, title, criteria)

    def set_milestone_status(self, milestone_id, status):
        """Returns the goal's progress summary, whose `all_met` tells the UI to offer completing it."""
        goals_repo.set_milestone_status(self.store, milestone_id, status)
        return goals_repo.progress_summary(self.store, goals_repo.get_milestone(self.store, milestone_id)["goal_id"])

    def delete_milestone(self, milestone_id):
        goals_repo.delete_milestone(self.store, milestone_id)

    def goal_progress(self, goal_id):
        return goals_repo.progress_summary(self.store, goal_id)

    def complete_goal(self, goal_id):
        goals_repo.complete_goal(self.store, goal_id)

    def progress(self, goal_id=None, limit=None):
        return goals_repo.list_progress(self.store, goal_id, limit)

    def record_progress(self, goal_id, kind, note, entry_date=None):
        return goals_repo.add_progress(self.store, goal_id, kind, note, entry_date or date.today().isoformat())

    def delete_progress(self, progress_id):
        with self.store:
            self.store.execute("DELETE FROM evidence WHERE record_id = ?", (progress_id,))
        goals_repo.delete_progress(self.store, progress_id)

    def goals_in_view(self):
        """Active goals for the right panel and prompts: those linked to the selected contexts, or the
        pinned goal when no context is selected."""
        if self.current.context_ids:
            return goals_repo.goals_for_contexts(self.store, self.current.context_ids)
        pinned = goals_repo.get_pinned_goal(self.store)
        return [pinned] if pinned else []

    def goal_details(self, goals, notes=NOTES_IN_CONTEXT):
        return [{"goal": g, "milestones": goals_repo.list_milestones(self.store, g["id"]),
                 "notes": goals_repo.list_progress(self.store, g["id"], limit=notes),
                 "summary": goals_repo.progress_summary(self.store, g["id"])} for g in goals]

    # ------------------------------------------------------------------ proposals made during a chat
    def chat_proposals(self, session_id=None, statuses=("pending",)):
        sid = session_id or self.current.id
        if not sid:
            return []
        return proposals.list_chat_proposals(self.conn_for(sid), sid, statuses)

    def accept_proposal(self, proposal_id, payload=None):
        """Applies a change the user accepted in the chat (optionally adjusted). Returns
        {"goal_ready": goal ID or None, "record": the changed record's ID}."""
        sid = self.current.id
        conn = self.conn_for(sid)
        row = proposals.get_chat_proposal(conn, proposal_id)
        if row is None or row["status"] != "pending":
            raise ValueError("this suggestion was already handled")
        if row["kind"] == proposals.DOT_KIND:
            raise ValueError("A message for Dot is sent, not saved.")
        adjusted = payload is not None and payload != row["payload"]
        payload = payload or row["payload"]
        if row["kind"] == "goal_new" and not payload.get("context_ids"):
            raise ValueError("Choose at least one context for this goal.")
        origin = "user_entry" if adjusted else "model_inference"
        record = proposals.apply_now(self.store, row["kind"], payload, proposal_id, origin, date.today().isoformat())
        if row["kind"] == "goal_note":
            s = srepo.get_session(conn, sid)
            with self.store:
                self.store.execute("INSERT INTO evidence(record_id, session_id, turn_id, speaker, note) VALUES(?,?,?,?,?)",
                                   (record, None if s["persistence"] == "session_only" else sid,
                                    None if s["persistence"] == "session_only" else row["turn_id"], "reflection",
                                    memory_repo.SESSION_ONLY_NOTE if s["persistence"] == "session_only" else ""))
        proposals.update_chat_proposal(conn, proposal_id, status="accepted", payload=payload if adjusted else None)
        ready = None
        if row["kind"] in ("milestone_status", "goal_update") and \
                goals_repo.progress_summary(self.store, payload["goal_id"])["all_met"]:
            ready = payload["goal_id"]
        if row["kind"] == "goal_new" and goals_repo.get_pinned_goal(self.store) is None:
            goals_repo.pin_goal(self.store, record)
        return {"goal_ready": ready, "record": record}

    def dismiss_proposal(self, proposal_id):
        sid = self.current.id
        proposals.update_chat_proposal(self.conn_for(sid), proposal_id, status="dismissed")

    def describe_proposal(self, p):
        """Plain-text title and details for showing a proposal, resolving IDs to names."""
        pl, kind = p["payload"], p["kind"]
        if kind == proposals.DOT_KIND:
            return {"title": "Message for Dot", "detail": pl["text"], "stale": False}
        if kind == "context_update":
            ctx = self.context(pl["context_id"])
            name = ctx["name"] if ctx else "a deleted context"
            verb = "Add to" if pl["change"] == "append" else "Correct"
            detail = pl["text"] if pl["change"] == "append" else f"Replace “{pl['replaces']}” with “{pl['text']}”"
            stale = bool(ctx) and ctx["version"] != pl["base_version"]
            return {"title": f"{verb} context “{name}”", "detail": detail, "stale": stale}
        if kind == "goal_new":
            names = [c["name"] for c in contexts_repo.get_many(self.store, pl.get("context_ids", []))]
            ms = "; ".join(m["title"] + (f" (done when: {m['criteria']})" if m.get("criteria") else "")
                           for m in pl.get("milestones", []))
            detail = (f"Outcome: {pl.get('outcome') or '—'}\nContexts: {', '.join(names) or 'none yet'}\n"
                      f"Milestones: {ms or 'none yet'}")
            return {"title": f"New goal: {pl['title']}", "detail": detail, "stale": False}
        if kind == "goal_update":
            return self._describe_goal_update(pl)
        if kind in ("notice", "choose"):
            return {"title": pl.get("title", ""), "detail": pl.get("text", ""), "stale": False}
        if kind in ("goal_status", "goal_complete", "goal_delete"):
            return self._describe_goal_action(kind, pl)
        if kind == "milestone_status":
            m = goals_repo.get_milestone(self.store, pl["milestone_id"])
            g = self.goal(pl["goal_id"])
            verb = "Milestone met" if pl["status"] == "met" else "Mark milestone not done yet"
            title = f"{verb}: {m['title'] if m else 'a deleted milestone'}"
            return {"title": title, "detail": f"Goal: {g['text'] if g else '—'}", "stale": m is None}
        g = self.goal(pl["goal_id"])
        label = {"note": "Note", "progress": "Progress note", "setback": "Setback note"}[pl["note_kind"]]
        return {"title": f"{label} on “{g['text'] if g else 'a deleted goal'}”", "detail": pl["text"],
                "stale": g is None}

    def _describe_goal_action(self, kind, pl):
        g = self.goal(pl["goal_id"])
        if g is None or g["status"] == "completed":
            where = "a deleted goal" if g is None else f"“{g['text']}” (already in Achievements)"
            return {"title": f"Goal {where}", "detail": "This can no longer be applied.", "stale": True}
        s = goals_repo.progress_summary(self.store, g["id"])
        if kind == "goal_status":
            verb = {"active": "Resume", "paused": "Pause", "closed": "Close"}[pl["status"]]
            detail = {"active": "It becomes active again and is used as context.",
                      "paused": "It stays in Goals but is left out of replies until you resume it.",
                      "closed": "It stays in Goals as closed, with its milestones and notes; you can reopen it."
                      }[pl["status"]]
            return {"title": f"{verb} goal “{g['text']}”", "detail": detail, "stale": g["status"] == pl["status"]}
        if kind == "goal_complete":
            return {"title": f"Complete goal “{g['text']}”",
                    "detail": f"{s['label']}. It moves to Achievements with its milestones and notes.",
                    "stale": not s["all_met"]}
        notes = len(goals_repo.list_progress(self.store, g["id"]))
        return {"title": f"Delete goal “{g['text']}”",
                "detail": f"Deletes the goal, its {s['total']} milestone(s) and {notes} note(s). This can't be undone. "
                          "Completing or closing it keeps them instead.", "stale": False}

    def _describe_goal_update(self, pl):
        """Each change as "now → proposed", read against the goal as it is now."""
        g = self.goal(pl["goal_id"])
        if g is None or g["status"] == "completed":
            where = "a deleted goal" if g is None else f"“{g['text']}” (already in Achievements)"
            return {"title": f"Change goal {where}", "detail": "This goal can no longer be changed.", "stale": True}
        current = {m["id"]: m for m in goals_repo.list_milestones(self.store, g["id"])}
        lines, stale = [], False
        if pl.get("title"):
            lines.append(f"Title: {g['text']} → {pl['title']}")
        if pl.get("outcome"):
            lines.append(f"Outcome: {g.get('outcome') or '—'} → {pl['outcome']}")
        for e in pl.get("edit", []):
            m = current.get(e["milestone_id"])
            if m is None:
                stale = True
                continue
            new_title = e.get("title") or m["title"]
            new_crit = e.get("criteria") or m["criteria"]
            old = m["title"] + (f" (done when: {m['criteria']})" if m["criteria"] else "")
            new = new_title + (f" (done when: {new_crit})" if new_crit else "")
            lines.append(f"Reword milestone: {old} → {new}")
        for mid in pl.get("remove", []):
            m = current.get(mid)
            if m is None:
                stale = True
                continue
            lines.append(f"Remove milestone: {m['title']}" + (" (already met)" if m["status"] == "met" else ""))
        for a in pl.get("add", []):
            lines.append(f"Add milestone: {a['title']}" + (f" (done when: {a['criteria']})" if a.get("criteria") else ""))
        if stale:
            lines.append("A milestone named in this suggestion was removed since, so it can't be applied as it is.")
        return {"title": f"Change goal “{g['text']}”", "detail": "\n".join(lines) or "No change", "stale": stale}
