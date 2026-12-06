"""Parses the local model's end-of-session JSON into a draft summary and proposals."""
import json
import uuid
from dataclasses import dataclass, replace

KINDS = ("pattern", "preference", "helpful_strategy", "unhelpful_strategy", "next_step", "progress", "setback")
# Structured kinds (see app/proposals.py). Their details live in Proposal.data as JSON.
STRUCTURED_KINDS = ("context_update", "goal_new", "goal_update", "milestone_status", "goal_note",
                    "goal_status", "goal_complete", "goal_delete")      # = app.proposals.KINDS
ALL_KINDS = KINDS + STRUCTURED_KINDS
DECISIONS = ("undecided", "approved", "discarded")
FENCE = "`" * 3

class ReviewParseError(ValueError):
    pass

@dataclass(frozen=True)
class Proposal:
    id: str
    kind: str
    text: str
    source_turn_ids: tuple
    origin: str
    decision: str = "undecided"
    goal_id: str | None = None
    data: str = ""          # JSON payload for STRUCTURED_KINDS

    @property
    def payload(self) -> dict:
        return json.loads(self.data) if self.data else {}

    def replace(self, **changes) -> "Proposal":
        if "decision" in changes and changes["decision"] not in DECISIONS:
            raise ValueError(f"Invalid decision: {changes['decision']}")
        if "kind" in changes and changes["kind"] not in ALL_KINDS:
            raise ValueError(f"Invalid kind: {changes['kind']}")
        return replace(self, **changes)

def parse_review(text: str, valid_turn_ids: set, user_turn_ids: set, contexts: dict | None = None
                 ) -> tuple[str, list[Proposal]]:
    """`contexts` maps labels sent to the model (C1, ...) to {"id", "version"}; with them the model may
    propose a "context_update" (an addition to one context) as well."""
    contexts = contexts or {}
    # a. Extract JSON from FENCE
    json_str = text.strip()
    start_idx = json_str.find(FENCE)
    if start_idx != -1:
        remaining = json_str[start_idx + len(FENCE):]
        end_idx = remaining.find(FENCE)
        json_str = (remaining[:end_idx] if end_idx != -1 else remaining).strip()
        if json_str.lower().startswith("json"):
            json_str = json_str[4:].strip()
        
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as e:
        raise ReviewParseError(f"JSON decode error: {e}")

    if not isinstance(data, dict):
        raise ReviewParseError("Root must be a dictionary")

    # b. Summary
    summary_raw = data.get("summary", "")
    if not isinstance(summary_raw, str):
        raise ReviewParseError("Summary must be a string")
    summary = summary_raw.strip()[:1500]

    # c. Proposals list
    proposals_data = data.get("proposals", [])
    if not isinstance(proposals_data, list):
        proposals_data = []

    # d. Process proposals
    accepted_proposals = []
    seen_texts = set()
    
    for item in proposals_data:
        if not isinstance(item, dict):
            continue
        
        kind = item.get("kind")
        if kind not in KINDS and not (kind == "context_update" and contexts):
            continue
        data = ""
        if kind == "context_update":
            ctx = contexts.get(str(item.get("context", "")).strip().upper())
            if not ctx:
                continue
            
        raw_text = str(item.get("text", ""))
        text = raw_text.strip()[:300]
        if not text:
            continue
            
        raw_sources = item.get("source_turn_ids", [])
        if not isinstance(raw_sources, list):
            raw_sources = []
            
        sources = []
        seen_sources = set()
        for s in raw_sources:
            if isinstance(s, str) and s in valid_turn_ids and s not in seen_sources:
                sources.append(s)
                seen_sources.add(s)
        
        if not sources:
            continue
            
        if text.lower() in seen_texts:
            continue
            
        # e. Origin
        speaker = item.get("speaker")
        is_user_speaker = (speaker == "user")
        all_sources_in_user = all(s in user_turn_ids for s in sources)
        
        origin = "user_statement" if is_user_speaker and all_sources_in_user else "model_inference"
        
        if kind == "context_update":
            data = json.dumps({"context_id": ctx["id"], "base_version": ctx["version"], "change": "append",
                               "text": text, "replaces": "", "reason": ""})

        # f. Create Proposal
        proposal = Proposal(
            id=uuid.uuid4().hex,
            kind=kind,
            text=text,
            source_turn_ids=tuple(sources),
            origin=origin,
            decision="undecided",
            goal_id=None,
            data=data,
        )
        
        accepted_proposals.append(proposal)
        seen_texts.add(text.lower())
        
        if len(accepted_proposals) >= 8:
            break
            
    return summary, accepted_proposals

def proposals_to_json(proposals: list[Proposal]) -> str:
    data = []
    for p in proposals:
        data.append({
            "id": p.id,
            "kind": p.kind,
            "text": p.text,
            "source_turn_ids": list(p.source_turn_ids),
            "origin": p.origin,
            "decision": p.decision,
            "goal_id": p.goal_id,
            "data": p.data,
        })
    return json.dumps(data)

def proposals_from_json(text: str) -> list[Proposal]:
    """Inverse of proposals_to_json. Raises ValueError on stored data it cannot read, so a
    damaged draft is reported instead of silently emptied."""
    return [Proposal(id=item["id"], kind=item["kind"], text=item["text"],
                     source_turn_ids=tuple(item["source_turn_ids"]), origin=item["origin"],
                     decision=item.get("decision", "undecided"), goal_id=item.get("goal_id"),
                     data=item.get("data", ""))
            for item in json.loads(text)]
