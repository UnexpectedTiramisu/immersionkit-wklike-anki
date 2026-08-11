import subprocess

import requests
import re

from .cache import resource_cache
from .tag_config import get_llm_model


class MissingReadingHomophoneError(Exception):
    pass


class HomophoneSetupCancelled(Exception):
    pass


def load_system_prompt():
    return resource_cache.system_prompt()

def load_prompt_template():
    return resource_cache.prompt_template()

def get_llm_meaning_reading_mnemonic(meaning, radicals, reading, reading_homophone):
    promptJson = {
        "model": get_llm_model(),
        "input": llm_prompt_from_template(meaning, radicals, reading, reading_homophone),
        "system_prompt": load_system_prompt(),
        "temperature": 1,
        "stream": False
    }

    return get_api_response(promptJson)

def llm_prompt_from_template(meaning, radicals, reading, reading_homophone):
    base_prompt = load_prompt_template()
    base_prompt = base_prompt.replace("{{radical_names}}", "; ".join(str(rad) for rad in radicals))
    base_prompt = base_prompt.replace("{{kanji_meaning}}", meaning)
    base_prompt = base_prompt.replace("{{kanji_reading}}", reading)
    base_prompt = base_prompt.replace("{{reading_homophone}}", reading_homophone)

    print("Prompt: " + base_prompt)

    return base_prompt

def get_api_response(payload):
    # check if api is running
    try:
        res = requests.post("http://localhost:1234/api/v1/chat", json=payload).json()

        print("Response from llm: " + str(res))

        # get response from output[] where {type: "message" and content: ""} our string
        # get the string meaning_mnemonic and reading_mnemonic

        return res
        #meaning_response = meaning_response_raw['choices'][0]['message']['content']
        #meaning_response = re.sub(r'<think>.*?</think>', '', meaning_response, flags=re.DOTALL)
        #meaning_response = meaning_response.replace('\n', '')
    except Exception as e:
        print("LM Studio server may not not running")
        subprocess.run(["lms", "server", "start"])


def unload_llm_if_idle():
    model = get_llm_model()
    if not model or not is_llm_model_loaded(model):
        return

    try:
        subprocess.run(["lms", "unload", model], check=False)
    except OSError as e:
        print(f"Could not unload LM Studio model {model}: {e}")


def is_llm_model_loaded(model=None):
    model = model or get_llm_model()
    if not model:
        return False

    try:
        response = requests.get("http://localhost:1234/api/v1/models", timeout=2)
        response.raise_for_status()
    except requests.RequestException:
        return False

    for model_info in response.json().get("data", []):
        if model_info.get("id") == model:
            return model_info.get("state") == "loaded"

    return False


def extract_message_content(llm_response):
    for output_entry in llm_response.get("output", []):
        if output_entry.get("type") == "message":
            return output_entry.get("content", "")

    raise ValueError("LLM response did not contain a message output")


def parse_mnemonic_response(content):
    match = re.search(
        r"^meaning_mnemonic:\s*(?P<meaning>.*?)\s*^reading_mnemonic:\s*(?P<reading>.*)\s*$",
        content,
        flags=re.DOTALL | re.MULTILINE,
    )

    if not match:
        raise ValueError(f"Could not parse mnemonic response content: {content}")

    return match.group("meaning").strip(), match.group("reading").strip()


def find_reading_homophone(reading, kanji_data, interactive=False):
    # First check custom reading mnemonics
    custom_mnemonics = resource_cache.custom_reading_mnemonics()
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

    if not interactive:
        return False

    from .anki_ui.homophone_setup import HomophoneDialogCancelled, define_custom_homophone

    try:
        return define_custom_homophone(reading)
    except HomophoneDialogCancelled:
        raise HomophoneSetupCancelled()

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

def get_reading_and_meaning_mnemonic(meaning: str, radicals: list[str], reading, kanji_data, interactive=False):
    print(f"Generating meaning mnemonics for {meaning} using radicals {radicals}")

    if '?' in radicals:
        raise Exception(f"Cannot generate mnemonic for unknown radical (?).")

    if not meaning:
        raise ValueError("Cannot generate meaning mnemonic for empty meaning.")

    radicals = [radical.strip() for radical in radicals if radical.strip()]
    if not radicals:
        raise ValueError("Cannot generate mnemonic without radicals.")

    if "?" in radicals:
        raise ValueError("Cannot generate mnemonic for unknown radical (?).")

    homophone_result = find_reading_homophone(reading, kanji_data, interactive=interactive)
    if homophone_result:
        # kanji = homophone_result['kanji']
        reading_parts = homophone_result['reading_parts']
        reading_homophone = reading_parts[1]
    else:
        # kanji = ''
        reading_homophone = ''
        raise MissingReadingHomophoneError(f"Reading {reading} not found in kanji data")

    # Generate meaning mnemonic with retry logic
    max_attempts = 2
    meaning_response = None
    reading_response = None

    for attempt in range(max_attempts):
        try:
            llm_response = get_llm_meaning_reading_mnemonic(meaning, radicals, reading, reading_homophone)
            print(f"LLM response: {llm_response}")
            parseable_output = extract_message_content(llm_response)
            print(f"Parseable content: {parseable_output}")
            meaning_response, reading_response = parse_mnemonic_response(parseable_output)
            break
        except Exception as e:
            print(f"Attempt {attempt + 1} failed: {e}")
            if attempt < max_attempts - 1:
                print(f"Retrying...")
                continue
            else:
                raise e

    reading_response = tag_mnemonic_contents(reading_response, reading_homophone, 'reading',
                                    trailing_char_count=len(reading_homophone) - len(homophone_result['reading_parts'][0]),
                                    trailing_insert=homophone_result['reading_parts'][2])
    reading_response = tag_mnemonic_contents(reading_response, meaning, 'kanji')

    for radical in radicals:
        meaning_response = tag_mnemonic_contents(meaning_response, radical, "radical")

    meaning_response = tag_mnemonic_contents(meaning_response, meaning, "kanji")

    return meaning_response, reading_response
