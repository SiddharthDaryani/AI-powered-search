import re
import os

def slugify(text: str) -> str:
    """Simple slugify function to match Notion's URL format"""
    if not text:
        return ""
    # Remove special characters
    text = re.sub(r'[^\w\s-]', '', text)
    # Replace whitespace and repeated hyphens with a single hyphen
    text = re.sub(r'[-\s]+', '-', text).strip('-')
    return text

def format_source_url(source_id: str, source_type: str, title: str) -> str:
    """Consistently format URLs for different source types"""
    if not source_id or not isinstance(source_id, str):
        return "#"
        
    source_id_clean = source_id.replace('-', '')
    # Robust check for notion or notion_page or any variant
    if "notion" in str(source_type).lower() or re.match(r'^[a-f0-9]{32}$', source_id_clean):
        slugified_title = slugify(title)
        return f"https://www.notion.so/{slugified_title}-{source_id_clean}" if slugified_title else f"https://www.notion.so/{source_id_clean}"
    elif source_type == "drive":
        return source_id if ("folders" in source_id or "/" in source_id) else f"https://drive.google.com/open?id={source_id}"
    return source_id

def create_highlighted_snippet(text: str, query: str, window: int = 150) -> str:
    """Create a snippet around the match and bold the query words"""
    if not text:
        return ""
    if not query:
        return text[:window] + "..."
    
    text_lower = text.lower()
    query_lower = query.lower()
    
    # 1. Find the best match index
    idx = text_lower.find(query_lower)
    match_len = len(query_lower)
    
    if idx == -1:
        # Try individual words if full query not found
        words = [w for w in query_lower.split() if len(w) > 3]
        for w in words:
            idx = text_lower.find(w)
            if idx != -1:
                match_len = len(w)
                break
                    
    if idx == -1:
        return text[:window] + "..."
    
    # 2. Extract window
    start = max(0, idx - window // 2)
    end = min(len(text), idx + window // 2)
    
    snippet = text[start:end]
    
    # 3. Bold the matches using regex for case-insensitivity
    # We use a set of words to bold
    words_to_bold = [query_lower] if len(query_lower) > 3 else []
    words_to_bold.extend([w for w in query_lower.split() if len(w) > 3])
    
    # Sort by length descending to avoid partial bolds
    words_to_bold = sorted(list(set(words_to_bold)), key=len, reverse=True)
    
    if not words_to_bold:
        return snippet + "..."

    # Use a placeholder to avoid nested bolds
    result = snippet
    for i, word in enumerate(words_to_bold):
        pattern = re.compile(re.escape(word), re.IGNORECASE)
        result = pattern.sub(lambda m: f"__MATCH_{i}__", result)
    
    for i, word in enumerate(words_to_bold):
        # We need to find the original casing... but regex sub already did the work.
        # Actually, let's just use the lambda to preserve casing.
        pass

    # Better way: one regex for all words
    pattern = re.compile('|'.join(re.escape(w) for w in words_to_bold), re.IGNORECASE)
    highlighted = pattern.sub(lambda m: f"**{m.group(0)}**", snippet)
    
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    
    return f"{prefix}{highlighted}{suffix}"
