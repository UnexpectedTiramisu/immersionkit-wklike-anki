# Requires lm_studio
import requests
import re
import os
import yaml

MODEL = "qwen/qwen3-1.7b"

def meaning_mnemonic_prompt_payload(meaning, radicals):
    return {
    "model": MODEL,
    "messages": [
      { "role": "system", "content": "You are an author and write very memorable short stories using the words provided by the user. They should not be longer than 3 sentences. You must use all of the words provided exactly, you may not leave one out. Only respond with the story itself, do not talk to the user and do not acknowledge their prompt." },
      { "role": "user", "content": f"{meaning}, {', '.join(radicals)}" }
    ],
    "temperature": 0.7,
    "max_tokens": -1,
    "stream": False
  }

def reading_mnemonic_prompt_payload(meaning, reading_homophone):
    return {
    "model": MODEL,
    "messages": [
      { "role": "system", "content": "You are an author and write very memorable short stories using the words provided by the user. They should not be longer than 3 sentences. You must use all of the words provided exactly, you may not leave one out and you may not change them. Only respond with the story itself, do not talk to the user and do not acknowledge their prompt." },
      { "role": "user", "content": f"{meaning}, {reading_homophone}" }
    ],
    "temperature": 0.7,
    "max_tokens": -1,
    "stream": False
  }

def get_api_response(payload):
    return requests.post("http://localhost:1234/api/v0/chat/completions", json=payload).json()

def find_reading_homophone(reading, kanji_data):
    # First check custom reading mnemonics
    custom_mnemonics_path = os.path.join(os.path.dirname(__file__), 'custom_reading_mnemonics.yaml')
    if os.path.exists(custom_mnemonics_path):
        with open(custom_mnemonics_path, 'r', encoding='utf-8') as f:
            custom_mnemonics = yaml.safe_load(f)
            if reading in custom_mnemonics:
                entry = custom_mnemonics[reading]
                return {
                    'kanji': '',  # Not needed for custom entries
                    'reading_parts': [
                        entry['homophone_part'],
                        entry['english_word'],
                        reading
                    ]
                }

    for kanji, data in kanji_data.items():
        if (reading in data.get('readings_on', []) or 
            reading in data.get('readings_kun', [])):
            
            # Get the reading mnemonic if it exists
            reading_mnemonic = data.get('reading_mnemonic')
            if reading_mnemonic:
                # Extract content using regex pattern matching
                import re
                pattern = r'<reading>(.*?)</reading>\s*(.*?)\s*\((.*?)\)'
                match = re.search(pattern, reading_mnemonic)
                
                if match:
                    # Create array with three members as specified
                    reading_parts = [
                        match.group(1),  # Content within <reading> tags
                        match.group(2),  # Content between </reading> and (
                        match.group(3)   # Content within parentheses
                    ]

                    reading_parts[1] = f"{reading_parts[0]}{reading_parts[1]}"

                    return {
                        'kanji': kanji,
                        'reading_parts': reading_parts
                    }
    
    return False

def format_mnemonics(mnemonics):
    formatted_mnemonics = []
    for mnemonic in mnemonics:
        formatted_mnemonics.append(f"<reading>{mnemonic}</reading>")
    return formatted_mnemonics

def get_meaning_mnemonic(meaning, radicals):
    print(f"Generating meaning mnemonics for {meaning} using radicals {radicals}")
    payload = meaning_mnemonic_prompt_payload(meaning, radicals)
    response = get_api_response(payload)
    response = response['choices'][0]['message']['content']

    no_think = re.sub(r'<think>.*?</think>', '', response, flags=re.DOTALL)

    # Remove all newlines
    cleaned = no_think.replace('\n', '')

    # Find the meaning and replace it with <kanji></kanji>.
    # Find the radicals and replace them with <radical></radical>

    return cleaned


def get_reading_mnemonic(reading, meaning, kanji_data):
    print(f"Generating reading mnemonics for {reading} using meaning {meaning}")
    homophone_result = find_reading_homophone(reading, kanji_data)

    if homophone_result:
        # kanji = homophone_result['kanji']
        reading_parts = homophone_result['reading_parts']
        reading_homophone = reading_parts[1]
    else:
        # kanji = ''
        reading_homophone = ''
        return Exception(f"Reading {reading} not found in kanji data")

    payload = reading_mnemonic_prompt_payload(meaning, reading_homophone)
    response = get_api_response(payload)
    response = response['choices'][0]['message']['content']

    no_think = re.sub(r'<think>.*?</think>', '', response, flags=re.DOTALL)

    # Remove all newlines
    cleaned = no_think.replace('\n', '')

    # In the response, find the word that contains the reading and replace it with <reading>part</reading>diff (reading_in_kana).
    # Find the meaning and replace it with <kanji></kanji>.

    return cleaned