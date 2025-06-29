def kata_to_hira(s: str) -> str:
    # Convert a katakana string to hiragana
    return ''.join(
        chr(ord(ch) - 0x60) if 'ァ' <= ch <= 'ン' else ch
        for ch in s
    )