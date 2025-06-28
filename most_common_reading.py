import os
import sys

# Add vendor directory to module search path
parent_dir = os.path.abspath(os.path.dirname(__file__))
vendor_dir = os.path.join(parent_dir, 'lib')

sys.path.append(vendor_dir)

from jamdict import Jamdict
from collections import Counter
from typing import Dict, List, Tuple

jam = Jamdict()

def kata_to_hira(s: str) -> str:
    # Convert a katakana string to hiragana
    return ''.join(
        chr(ord(ch) - 0x60) if 'ァ' <= ch <= 'ン' else ch
        for ch in s
    )

def get_reading_frequency(kanji: str) -> Tuple[Dict[str, int], Dict[str, int]]:
    """
    Analyze the frequency of on and kun readings for a kanji in vocabulary.
    Returns two dictionaries: one for on-readings and one for kun-readings frequencies.
    """
    # Get the kanji entry to know its possible readings
    k_result = jam.lookup(kanji)
    if not k_result or not k_result.chars:
        return {}, {}
    
    # Find the exact kanji entry we're looking for
    k_entry = None
    for entry in k_result.chars:
        if entry.literal == kanji:
            k_entry = entry
            break
    
    if not k_entry:
        return {}, {}
    
    # Collect all readings from all rm_groups
    possible_on = set()
    possible_kun = set()
    for rm_group in k_entry.rm_groups:
        possible_on.update(str(r) for r in rm_group.on_readings)
        possible_kun.update(str(r) for r in rm_group.kun_readings)
    
    # Search for vocabulary using this kanji
    vocab_results = jam.lookup(f"%{kanji}%")
    if not vocab_results or not vocab_results.entries:
        return {}, {}
    
    vocab_entries = vocab_results.entries
    
    on_readings = Counter()
    kun_readings = Counter()
    
    for vocab in vocab_entries:
        for reading in vocab.kana_forms:
            reading_str = str(reading)
            # On-reading: convert to hiragana and check substring
            for on_read in possible_on:
                hira_on = kata_to_hira(on_read)
                if hira_on in reading_str:
                    on_readings[on_read] += 1
            # Kun-reading: check if base is a prefix
            for kun_read in possible_kun:
                base_kun = kun_read.split('.')[0]
                if reading_str.startswith(base_kun):
                    kun_readings[kun_read] += 1
    
    return dict(on_readings), dict(kun_readings)

def get_most_common_reading(kanji: str) -> tuple[str, str]:
    """
    Returns the most commonly used reading for a kanji based on vocabulary usage.
    For kunyomi, returns only the kanji reading (before the dot).
    """
    on_freq, kun_freq = get_reading_frequency(kanji)
    all_readings = {**on_freq, **kun_freq}
    if not all_readings:
        return ("", "")
    most_common = max(all_readings.items(), key=lambda x: x[1])
    reading = most_common[0]
    # If it's a kun-reading, return only the base in reading_kun
    if reading in kun_freq:
        base = reading.split('.')[0] if '.' in reading else reading
        return ("", base)
    # Otherwise, it's an on-reading
    return (reading, "")

def analyze_kanji_readings(kanji: str) -> None:
    """
    Print a detailed analysis of the kanji's readings and their usage in vocabulary.
    """
    print(f"\nAnalyzing readings for kanji: {kanji}")
    print("-" * 40)
    
    # Get the kanji entry
    k_result = jam.lookup(kanji)
    if not k_result or not k_result.chars:
        print("No kanji entry found!")
        return
    
    # Find the exact kanji entry
    k_entry = None
    for entry in k_result.chars:
        if entry.literal == kanji:
            k_entry = entry
            break
    
    if not k_entry:
        print(f"No exact match found for kanji: {kanji}")
        return
    
    print(f"Dictionary readings:")
    all_on = set()
    all_kun = set()
    for rm_group in k_entry.rm_groups:
        all_on.update(str(r) for r in rm_group.on_readings)
        all_kun.update(str(r) for r in rm_group.kun_readings)
    
    print(f"On-readings: {', '.join(all_on)}")
    print(f"Kun-readings: {', '.join(all_kun)}")
    print("\nUsage in vocabulary:")
    
    on_freq, kun_freq = get_reading_frequency(kanji)
    
    if on_freq:
        print("\nOn-reading frequencies:")
        for reading, freq in sorted(on_freq.items(), key=lambda x: x[1], reverse=True):
            print(f"  {reading}: {freq} occurrences")
    
    if kun_freq:
        print("\nKun-reading frequencies:")
        for reading, freq in sorted(kun_freq.items(), key=lambda x: x[1], reverse=True):
            print(f"  {reading}: {freq} occurrences")
    
    most_common = get_most_common_reading(kanji)
    if most_common[0] or most_common[1]:
        print(f"\nMost common reading: {most_common[0]} (On-reading), {most_common[1]} (Kun-reading)")
    else:
        print("\nNo common readings found in vocabulary.")

if __name__ == "__main__":
    # Example usage
    test_kanji = "空"
    analyze_kanji_readings(test_kanji)
    
    # Get just the most common reading
    most_common = get_most_common_reading(test_kanji)
    print(f"\nMost common reading for {test_kanji}: {most_common[0]} (On-reading), {most_common[1]} (Kun-reading)") 
