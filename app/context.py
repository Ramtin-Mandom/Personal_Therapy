import math
import re
from typing import List, Dict, Tuple, Set, Optional

STOPWORDS: Set[str] = {
    "this", "that", "with", "have", "been", "just", "about", "from", "what",
    "when", "then", "them", "they", "there", "their", "were", "will", "would",
    "could", "should", "into", "your", "yours", "very", "really", "some",
    "more", "much", "also", "than", "like", "feel", "feels", "felt", "because",
    "only", "even", "still", "here"
}


def estimate_tokens(text: str) -> int:
    """Estimate token count as max(1, math.ceil(len(text) / 4))."""
    return max(1, math.ceil(len(text) / 4))


def select_recent_turns(turns: List[Dict], budget_tokens: int) -> Tuple[List[Dict], int]:
    """
    Select recent turns from the end of the list up to a token budget.
    
    - The newest turn is ALWAYS selected, even if it alone exceeds the budget.
    - For older turns, add them only if they fit within the remaining budget.
    - Returns (selected_turns_in_original_order, count_of_unselected_turns).
    """
    if not turns:
        return [], 0

    # Work backwards from the newest turn (last element)
    selected = []
    total_tokens = 0
    
    # Always select the newest turn first
    newest_turn = turns[-1]
    selected.append(newest_turn)
    total_tokens += estimate_tokens(newest_turn["text"])
    
    # Walk backwards from the second newest to the oldest
    for i in range(len(turns) - 2, -1, -1):
        turn = turns[i]
        turn_tokens = estimate_tokens(turn["text"])
        
        if total_tokens + turn_tokens <= budget_tokens:
            selected.append(turn)
            total_tokens += turn_tokens
        else:
            # Stop looking at older turns
            break
            
    selected.reverse()  # Restore original oldest-first order
    unselected_count = len(turns) - len(selected)
    
    return selected, unselected_count


def topic_words(text: str) -> Set[str]:
    """
    Extract topic words from text.
    - Lowercase the text.
    - Find words matching r"[a-z']+".
    - Strip apostrophes from ends of each word.
    - Keep words with length >= 4 that are not in STOPWORDS.
    """
    if not text:
        return set()
    
    lower_text = text.lower()
    matches = re.findall(r"[a-z']+", lower_text)
    
    result = set()
    for match in matches:
        # Strip apostrophes from ends
        word = match.strip("'")
        if len(word) >= 4 and word not in STOPWORDS:
            result.add(word)
            
    return result


def rank_memories(
    memories: List[Dict], 
    pinned_goal_id: Optional[str], 
    words: Set[str], 
    limit: int
) -> List[Dict]:
    """
    Rank memories based on relevance to pinned goal and topic words.
    
    Scoring:
    - 100 points if pinned_goal_id is set and matches memory["goal_id"].
    - +10 points for each tag (stripped, lowercased, non-empty) that is in `words`.
    
    Sorting:
    - Primary: score descending.
    - Secondary: confirmed_utc descending (newest first).
    
    Returns up to `limit` memories (original dict objects).
    """
    if not memories or limit <= 0:
        return []
    
    scored_memories = []
    
    for mem in memories:
        score = 0
        
        # Check pinned goal match
        if pinned_goal_id is not None and mem.get("goal_id") == pinned_goal_id:
            score += 100
            
        # Check tags
        tags_str = mem.get("tags", "")
        if tags_str:
            tag_list = [t.strip().lower() for t in tags_str.split(",")]
            matching_tags = sum(1 for tag in tag_list if tag and tag in words)
            score += 10 * matching_tags
            
        scored_memories.append((score, mem.get("confirmed_utc", ""), mem))
        
    # Sort by score desc, then confirmed_utc desc
    scored_memories.sort(key=lambda x: (x[0], x[1]), reverse=True)
    
    return [item[2] for item in scored_memories[:limit]]
