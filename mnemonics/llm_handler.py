import subprocess

import requests
import re

from ..resources.cache import extract_reading_mnemonic_entry, resource_cache
from ..config.tag_config import get_llm_model
from ..japanese.text import kata_to_hira
from .vocabulary import vocabulary_reading_mnemonic_parts


class MissingReadingHomophoneError(Exception):
    pass


class HomophoneSetupCancelled(Exception):
    pass


class HomophoneSetupSkipped(Exception):
    pass


def load_system_prompt():
    return resource_cache.system_prompt()

def load_prompt_template():
    return resource_cache.prompt_template()

def load_vocabulary_system_prompt():
    return resource_cache.vocabulary_system_prompt()

def load_vocabulary_prompt_template():
    return resource_cache.vocabulary_prompt_template()

def get_llm_meaning_reading_mnemonic(meaning, radicals, reading, reading_homophone):
    promptJson = {
        "model": get_llm_model(),
        "input": llm_prompt_from_template(meaning, radicals, reading, reading_homophone),
        "system_prompt": load_system_prompt(),
        "temperature": 1,
        "stream": False
    }

    return get_api_response(promptJson)

def get_llm_vocabulary_reading_mnemonic(vocabulary, vocabulary_meaning, vocabulary_reading, reading_homophones):
    promptJson = {
        "model": get_llm_model(),
        "input": vocabulary_llm_prompt_from_template(
            vocabulary,
            vocabulary_meaning,
            vocabulary_reading,
            reading_homophones,
        ),
        "system_prompt": load_vocabulary_system_prompt(),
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

def vocabulary_llm_prompt_from_template(vocabulary, vocabulary_meaning, vocabulary_reading, reading_homophones):
    base_prompt = load_vocabulary_prompt_template()
    base_prompt = base_prompt.replace("{{vocabulary}}", vocabulary)
    base_prompt = base_prompt.replace("{{vocabulary_meaning}}", vocabulary_meaning)
    base_prompt = base_prompt.replace("{{vocabulary_reading}}", vocabulary_reading)
    base_prompt = base_prompt.replace("{{reading_homophones}}", format_reading_homophones(reading_homophones))

    print("Prompt: " + base_prompt)

    return base_prompt

def format_reading_homophones(reading_homophones):
    if isinstance(reading_homophones, str):
        return reading_homophones

    lines = []
    for homophone in reading_homophones:
        reading = homophone.get("reading", "")
        english_phrase = homophone.get("english_phrase", "")
        if reading:
            lines.append(f"{reading}: {english_phrase}")
        else:
            lines.append(english_phrase)

    return "\n".join(line for line in lines if line)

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

def parse_reading_mnemonic_response(content):
    match = re.search(
        r"^reading_mnemonic:\s*(?P<reading>.*)\s*$",
        content,
        flags=re.DOTALL | re.MULTILINE,
    )

    if not match:
        raise ValueError(f"Could not parse vocabulary mnemonic response content: {content}")

    return match.group("reading").strip()

def custom_homophone_result(reading):
    custom_mnemonics = resource_cache.custom_reading_mnemonics()
    if reading not in custom_mnemonics:
        return None

    entry = custom_mnemonics[reading]
    reading_mnemonic = entry["reading_mnemonic"]
    reading_entry = extract_reading_mnemonic_entry(reading_mnemonic)
    if not reading_entry or reading_entry["reading"] != reading:
        return None

    return {
        'kanji': '',
        **reading_entry,
    }

def find_reading_homophone(reading, kanji_data, interactive=False):
    homophone = kanji_data.kanji_homophone(reading)
    if homophone:
        return homophone

    custom_result = custom_homophone_result(reading)
    if custom_result:
        return custom_result

    if not interactive:
        return False

    from ..anki_ui.homophone_setup import HomophoneDialogCancelled, HomophoneDialogSkipped, define_custom_homophone

    try:
        return define_custom_homophone(reading)
    except HomophoneDialogCancelled:
        raise HomophoneSetupCancelled()
    except HomophoneDialogSkipped:
        raise HomophoneSetupSkipped()

def find_vocabulary_reading_homophone(word, reading, vocabulary_data, interactive=False):
    homophone = vocabulary_data.vocabulary_homophone(reading)
    if homophone:
        return homophone

    custom_result = custom_homophone_result(reading)
    if custom_result:
        return custom_result

    if not interactive:
        return False

    from ..anki_ui.homophone_setup import HomophoneDialogCancelled, HomophoneDialogSkipped, define_custom_homophone

    try:
        return define_custom_homophone(reading, vocabulary=word, allow_skip=True)
    except HomophoneDialogCancelled:
        raise HomophoneSetupCancelled()
    except HomophoneDialogSkipped:
        raise HomophoneSetupSkipped()


def vocabulary_homophone_target_readings(word, reading, col=None):
    mnemonic_parts = vocabulary_reading_mnemonic_parts(word, reading, col=col)
    target_readings = [part.reading for part in mnemonic_parts if part.reading]
    if not target_readings:
        target_readings = [kata_to_hira(reading)]
    return list(dict.fromkeys(target_readings))


def find_vocabulary_reading_homophones(word, reading, vocabulary_data, interactive=False, col=None):
    results = []
    for target_reading in vocabulary_homophone_target_readings(word, reading, col=col):
        homophone_result = find_vocabulary_reading_homophone(
            word,
            target_reading,
            vocabulary_data,
            interactive=interactive,
        )
        if not homophone_result:
            return False
        results.append(homophone_result)
    return results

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


def reading_markup_phrase(reading_mnemonic):
    if not reading_mnemonic:
        return None

    match = re.search(r"\s*\([ぁ-ゖァ-ヺー.]+\)", reading_mnemonic)
    if not match:
        return None
    return reading_mnemonic[: match.start()].strip()


def tag_reading_homophone(mnemonic_str, homophone_result):
    reading_homophone = homophone_result["english_phrase"]
    reading_mnemonic = homophone_result.get("reading_mnemonic")
    markup_phrase = reading_markup_phrase(reading_mnemonic)

    if markup_phrase:
        replacement = f"{markup_phrase} ({homophone_result['reading']})"
        return re.sub(
            re.escape(reading_homophone),
            replacement,
            mnemonic_str,
            flags=re.IGNORECASE,
        )

    return tag_mnemonic_contents(
        mnemonic_str,
        reading_homophone,
        'reading',
        trailing_insert=homophone_result["reading"],
    )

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
        reading_homophone = homophone_result["english_phrase"]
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

    reading_response = tag_reading_homophone(reading_response, homophone_result)
    reading_response = tag_mnemonic_contents(reading_response, meaning, 'kanji')

    for radical in radicals:
        meaning_response = tag_mnemonic_contents(meaning_response, radical, "radical")

    meaning_response = tag_mnemonic_contents(meaning_response, meaning, "kanji")

    return meaning_response, reading_response

def get_vocabulary_reading_mnemonic(
    vocabulary: str,
    vocabulary_meaning: str,
    vocabulary_reading: str,
    vocabulary_data,
    interactive=False,
    col=None,
):
    print(f"Generating vocabulary reading mnemonic for {vocabulary} using reading {vocabulary_reading}")

    if not vocabulary:
        raise ValueError("Cannot generate vocabulary reading mnemonic for empty vocabulary.")

    if not vocabulary_meaning:
        raise ValueError("Cannot generate vocabulary reading mnemonic for empty meaning.")

    if not vocabulary_reading:
        raise ValueError("Cannot generate vocabulary reading mnemonic for empty reading.")

    homophone_results = find_vocabulary_reading_homophones(
        vocabulary,
        vocabulary_reading,
        vocabulary_data,
        interactive=interactive,
        col=col,
    )
    if not homophone_results:
        target_readings = ", ".join(vocabulary_homophone_target_readings(vocabulary, vocabulary_reading, col=col))
        raise MissingReadingHomophoneError(
            f"Reading segment(s) {target_readings} not found in vocabulary data for {vocabulary} ({vocabulary_reading})"
        )

    reading_homophones = [
        {
            "reading": homophone_result["reading"],
            "english_phrase": homophone_result["english_phrase"],
        }
        for homophone_result in homophone_results
    ]

    max_attempts = 2
    reading_response = None

    for attempt in range(max_attempts):
        try:
            llm_response = get_llm_vocabulary_reading_mnemonic(
                vocabulary,
                vocabulary_meaning,
                vocabulary_reading,
                reading_homophones,
            )
            print(f"LLM response: {llm_response}")
            parseable_output = extract_message_content(llm_response)
            print(f"Parseable content: {parseable_output}")
            reading_response = parse_reading_mnemonic_response(parseable_output)
            break
        except Exception as e:
            print(f"Attempt {attempt + 1} failed: {e}")
            if attempt < max_attempts - 1:
                print(f"Retrying...")
                continue
            else:
                raise e

    for homophone_result in homophone_results:
        reading_response = tag_reading_homophone(reading_response, homophone_result)
    reading_response = tag_mnemonic_contents(reading_response, vocabulary_meaning, 'vocabulary')

    return reading_response
