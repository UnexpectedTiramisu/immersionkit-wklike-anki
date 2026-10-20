# Automatic creation of WaniKani-like Kanji and Vocabulary cards in Anki

This project contains an Anki addon to greatly reduce the amount of time spent on creating flashcards for words encountered during language immersion, specifically for Japanese.

This addon will
- inspect newly created cards in a "Staging" deck, provided they use the staging model
- compare Kanji used in a word with the user's list of known Kanji, determined by
  - Kanji studied up to a configured WaniKani level
  - Kanji studied in Anki
- create a Kanji card for any unknown Kanji, disable the vocab card using this Kanji until the Kanji card is no longer in learning stage
- create a Vocabulary card for the word
- decompose any unknown Kanji into its WaniKani-compatible radicals (i.e. into partial shapes that are usually not considered radicals, but have been assigned names by WaniKani for mnemonic creation purposes)
- load the radical names and homophones for a given Kanji or vocab reading
- use a local LLM (or any OpenAI-compatible API, currently using LMStudio) to generate a WaniKani-like mnemonic for the given Kanji or vocab

Configurable options are
- whether the automatic LLM generation should happen
  - always
  - never
  - when the device is locked
- whether to run in "server" or "client" mode, where
  - an Anki instance running in "client" mode will contact the Anki instance running in "server" mode and ask it to sync with Anki, such that the client instance can make use of newly created cards, as only the server instance is creating cards
- whether to use AwesomeTTS to create audio for the cards if AwesomeTTS is installed

Since the automatic process does not always work, user intervention is requested for
- assigning radicals to a Kanji in case automatic decomposition was unsuccessful
- assigning an English homophone to a Kana string in case non was found in WK data or previously manually assigned homophones
  - example: the kana string きし could be assigned "Quiche"
  - the LLM will then use "Quiche" to create a reading mnemonic.

## Known issues (work in progress)
- suggestion of Kanji radicals currently only uses perceptual hashes, which does not work very well and often suggests radicals that look nothing alike the glyph we are trying to assign
- the manual radical assignment flow is not very user friendly yet
- the homophone assignment window does not reset the homophone part selection when selecting a new word

## Setup limitation
Since this addon is meant for WaniKani graduates, it expects WaniKani data to be available for import.
To be exact, YAML files containing the necessary WaniKani data are expected by this addon at
- KANJI_YAML_PATH
- VOCABULARY_YAML_PATH
- RADICALS_YAML_PATH

configured in `paths.py` to run the sqlite database generation at least once.

This repository provides **no** method of obtaining this data.
A potential user of this addon must be a WaniKani subscriber and obtain this data on their own, and be responsible for the handling of the obtained data
thereafter.

This repository uses a local LLM to avoid uploading WaniKani's intellectual property to a third party. 

The expected structure of a the yaml files is as follows:

## Examples
### A resulting Kanji card
![](assets/readme_screenshot_kanji_card.png)

### Manual radical assignment
When automatic assignment by visual graph fails, you can manually assign radicals to the paths.
![](assets/readme_screenshot_radical_assignment.png)

### Manual homophone config
For readings of combinations of readings that do not yet a have known homophone, you can assign your own homophone.
![](assets/readme_screenshot_custom_homophone_config.png)


## Licenses
To map kanji visual elements to radicals, [KanjiVG](https://kanjivg.tagaini.net/) is used and included in this project as a git submodule.

## Structure

- `card_processing/`: note creation, processing, radical assignment, and suspension
- `anki_ui/`, `anki_hooks/`: Anki menus/dialogs and review/sync hooks
- `runtime/`, `config/`: startup, workers, shared state, and configuration
- `mnemonics/`, `japanese/`, `vocabulary_meaning_formatter/`: mnemonics, text/reading helpers, and meanings.
- `radical_decomposition/`: kanji decomposition and visual matching
- `resources/`, `integrations/`, `system_ui/`, `diagnostics/`: resource access, TTS/WaniKani, OS interaction, and logging
- `tests/`, `prototype/`: tests and exploratory scripts

The root `__init__.py` loads the add-on.

`paths.py` defines its data and dependencies relative to the addon itself.
