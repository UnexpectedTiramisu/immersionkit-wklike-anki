# Requires lm_studio
import subprocess

import requests
import re
import os
import yaml

MODEL = "mistralai/mistral-nemo-instruct-2407"

def meaning_mnemonic_prompt_payload(meaning, radicals, reading_homophone):
    return {
    "model": MODEL,
    "messages": [
      { "role": "system", "content": "You are an author and write very memorable short stories using the words provided by the user. They should not be longer than 3 sentences. You must use all of the words provided exactly, you may not leave one out. Only respond with the story itself, do not talk to the user and do not acknowledge their prompt." },
      { "role": "user", "content": f"{meaning}, {reading_homophone}, {', '.join(radicals)}" }
    ],
    "temperature": 0.7,
    "max_tokens": -1,
    "stream": False
  }

def reading_mnemonic_prompt_payload(meaning_story, reading_homophone):
    return {
    "model": MODEL,
    "messages": [
      { "role": "system", "content": "You are an author and write very memorable short stories using a writing prompt and words provided by the user. Your continuation should not be longer than 3 sentences and not repeat anything in the original story. You must use all of the words provided exactly, you may not leave one out and you may not change them. Only respond with the new story itself, do not repeat the story the user supplied to you. Do not talk to the user, do not acknowledge their prompt." },
      { "role": "user", "content": f"Story: \"{meaning_story}\", Words: {reading_homophone}" }
    ],
    "temperature": 0.7,
    "max_tokens": -1,
    "stream": False
  }

def get_api_response(payload):
    # check if api is running
    try:
        return requests.post("http://localhost:1234/api/v0/chat/completions", json=payload).json()
    except Exception as e:
        print("LM Studio server may not not running")
        subprocess.run(["lms", "server", "start"])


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


def tag_mnemonic_contents(mnemonic_str, search_term, tag, trailing_char_count=0, trailing_insert = ''):
    # Keep track of how much we've shifted the string
    offset = 0
    # Find all occurrences of meaning in cleaned text while preserving case
    for match in re.finditer(re.escape(search_term), mnemonic_str, re.IGNORECASE):
        # Adjust the positions based on previous insertions
        start_idx = match.start() + offset
        end_idx = match.end() + offset - trailing_char_count
        original_case_meaning = mnemonic_str[start_idx:end_idx]
        # Calculate the tags
        opening_tag = f"<{tag}>"
        closing_tag = f"</{tag}>"
        # Replace this specific occurrence
        mnemonic_str = (mnemonic_str[:start_idx] +
                        opening_tag + original_case_meaning + closing_tag +
                        mnemonic_str[end_idx:])

        if trailing_insert:
            # If there are trailing characters, insert after them
            if trailing_char_count > 0:
                insert_position = start_idx + len(opening_tag) + len(original_case_meaning) + len(closing_tag) + trailing_char_count
            else:
                # If no trailing characters, insert right after the closing tag
                insert_position = start_idx + len(opening_tag) + len(original_case_meaning) + len(closing_tag)

            trailing_insert_comp = f" ({trailing_insert}) "
            mnemonic_str = mnemonic_str[:insert_position] + trailing_insert_comp + mnemonic_str[insert_position:]

            offset += len(trailing_insert_comp)

        # Update offset for next iteration
        offset += len(opening_tag) + len(closing_tag)

    return mnemonic_str

def get_reading_and_meaning_mnemonic(meaning, radicals, reading, kanji_data):
    print(f"Generating meaning mnemonics for {meaning} using radicals {radicals}")

    if '?' in radicals:
        raise Exception(f"Cannot generate mnemonic for unknown radical (?).")

    homophone_result = find_reading_homophone(reading, kanji_data)
    if homophone_result:
        # kanji = homophone_result['kanji']
        reading_parts = homophone_result['reading_parts']
        reading_homophone = reading_parts[1]
    else:
        # kanji = ''
        reading_homophone = ''
        raise Exception(f"Reading {reading} not found in kanji data")

    # Generate meaning mnemonic with retry logic
    max_attempts = 10
    meaning_response = None

    for attempt in range(max_attempts):
        try:
            meaning_payload = meaning_mnemonic_prompt_payload(meaning, radicals, reading_homophone)
            meaning_response_raw = get_api_response(meaning_payload)
            meaning_response = meaning_response_raw['choices'][0]['message']['content']
            meaning_response = re.sub(r'<think>.*?</think>', '', meaning_response, flags=re.DOTALL)
            meaning_response = meaning_response.replace('\n', '')

            # Validate that all required elements are included
            all_elements_included = True
            missing_elements = []

            for word in radicals + [meaning, reading_homophone]:
                if word.lower() not in meaning_response.lower():
                    all_elements_included = False
                    missing_elements.append(word)

            if all_elements_included:
                print(f"Successfully generated meaning mnemonic on attempt {attempt + 1}")
                break
            else:
                print(f"LLM generated an incomplete meaning mnemonic on attempt {attempt + 1}. Missing: {', '.join(missing_elements)}")
                print(f"Meaning response: {meaning_response}")
                if attempt == max_attempts - 1:
                    raise Exception(f"Failed to generate complete meaning mnemonic after {max_attempts} attempts. Missing elements: {', '.join(missing_elements)}")
        except Exception as e:
            if attempt == max_attempts - 1:
                raise Exception(f"Error generating meaning mnemonic: {str(e)}")
            print(f"Error on attempt {attempt + 1}: {str(e)}. Retrying...")

    # Generate reading mnemonic with retry logic
    reading_response = None

    for attempt in range(max_attempts):
        try:
            reading_payload = reading_mnemonic_prompt_payload(meaning_response, reading_homophone)
            reading_response_raw = get_api_response(reading_payload)
            reading_response = reading_response_raw['choices'][0]['message']['content']
            reading_response = re.sub(r'<think>.*?</think>', '', reading_response, flags=re.DOTALL)
            reading_response = reading_response.replace('\n', '')

            # Validate that all required elements are included
            all_elements_included = True
            missing_elements = []

            for word in [reading_homophone]:
                if word.lower() not in reading_response.lower():
                    all_elements_included = False
                    missing_elements.append(word)

            # Check if reading response contains the entire meaning response
            if meaning_response.lower() in reading_response.lower():
                all_elements_included = False
                print(f"LLM generated a reading mnemonic that contains the entire meaning mnemonic on attempt {attempt + 1}")
                # Fix: Use len() instead of .len()
                reading_response = reading_response[len(meaning_response) - 1:]

            if all_elements_included:
                print(f"Successfully generated reading mnemonic on attempt {attempt + 1}")
                break
            else:
                print(f"LLM generated an incomplete reading mnemonic on attempt {attempt + 1}. Missing: {', '.join(missing_elements)}")
                print(f"Meaning response: {reading_response}")
                if attempt == max_attempts - 1:
                    raise Exception(f"Failed to generate complete reading mnemonic after {max_attempts} attempts. Missing elements: {', '.join(missing_elements)}")
        except Exception as e:
            if attempt == max_attempts - 1:
                raise Exception(f"Error generating reading mnemonic: {str(e)}")
            print(f"Error on attempt {attempt + 1}: {str(e)}. Retrying...")

    reading_response = tag_mnemonic_contents(reading_response, reading_homophone, 'reading',
                                    trailing_char_count=len(reading_homophone) - len(
                                        homophone_result['reading_parts'][0]),
                                    trailing_insert=homophone_result['reading_parts'][2])
    reading_response = tag_mnemonic_contents(reading_response, meaning, 'kanji')


    for radical in radicals:
        meaning_response = tag_mnemonic_contents(meaning_response, radical, "radical")

    meaning_response = tag_mnemonic_contents(meaning_response, meaning, "kanji")

    return meaning_response, reading_response
