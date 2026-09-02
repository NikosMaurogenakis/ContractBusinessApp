import unicodedata

def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')
    
    text = text.lower()
    
    text = text.replace('ς', 'σ')
    
    return text