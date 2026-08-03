# Encountered Kanji Model

## Front Template

```html
<div class="card-shell kanji-card kanji-front">
  <div class="kanji-prompt">{{kanji}}</div>
</div>
```

## Back Template

```html
<div class="card-shell kanji-card kanji-back">
  <div class="kanji-answer">{{kanji}}</div>

  <div class="info-grid kanji-info-grid">
    <section class="info-panel meaning-panel">
      <div class="label">Meaning</div>
      <div class="value">{{meanings}}</div>
    </section>

    {{#reading_on}}
    <section class="info-panel">
      <div class="label">Reading</div>
      <div class="value reading">{{reading_on}}</div>
    </section>
    {{/reading_on}}

    {{^reading_on}}
    {{#reading_kun}}
    <section class="info-panel">
      <div class="label">Reading</div>
      <div class="value reading">{{reading_kun}}</div>
    </section>
    {{/reading_kun}}
    {{/reading_on}}
  </div>

  <section class="radical-panel">
    <div class="label">Radicals</div>
    <div class="radicals">{{radicals}}</div>
    <div class="radical-names">{{radicals_names}}</div>
  </section>

  {{#meaning_mnemonic}}
  <section class="mnemonic-panel">
    <div class="label">Meaning Mnemonic</div>
    <div class="mnemonic">{{meaning_mnemonic}}</div>
  </section>
  {{/meaning_mnemonic}}

  {{#reading_mnemonic}}
  <section class="mnemonic-panel">
    <div class="label">Reading Mnemonic</div>
    <div class="mnemonic">{{reading_mnemonic}}</div>
  </section>
  {{/reading_mnemonic}}

  {{#audio}}
  <div class="audio">{{audio}}</div>
  {{/audio}}
</div>
```

# Encountered Word Model

## Front Template

```html
<div class="card-shell word-card word-front wide-card">
  <div class="target-word">{{word}}</div>
  <div id="word-front-context" class="context inline-target-context">{{sentences}}</div>
  <span id="word-front-target" class="template-data">{{word}}</span>
</div>

<script>
(function () {
  var context = document.getElementById("word-front-context");
  var target = document.getElementById("word-front-target");

  if (!context || !target || !target.textContent.trim()) {
    return;
  }

  if (context.querySelector("b, strong, vocabulary, .target-word, .vocabulary-highlight, .vocab-highlight")) {
    return;
  }

  var word = target.textContent.trim();
  var escapedWord = word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  context.innerHTML = context.innerHTML.replace(
    new RegExp(escapedWord, "u"),
    '<span class="target-word inline-target">' + word + "</span>"
  );
})();
</script>
```

## Back Template

```html
<div class="card-shell word-card word-back">
  <div class="target-word">{{word}}</div>
  <div class="word-reading">{{readings}}</div>

  <section class="meaning-panel">
    <div class="label">Meaning</div>
    <div class="word-meaning">{{meanings}}</div>
  </section>
    
    {{#kanji}}
  <section class="word-kanji-panel">
    <div class="label">Kanji</div>
    <div class="word-kanji">{{kanji}}</div>
    {{#kanji_names}}<div class="word-kanji-names">{{kanji_names}}</div>{{/kanji_names}}
  </section>
  {{/kanji}}
    
  {{#meaning_mnemonic}}
  <section class="mnemonic-panel">
    <div class="label">Meaning Mnemonic</div>
    <div class="mnemonic">{{meaning_mnemonic}}</div>
  </section>
  {{/meaning_mnemonic}}

  {{#reading_mnemonic}}
  <section class="mnemonic-panel">
    <div class="label">Reading Mnemonic</div>
    <div class="mnemonic">{{reading_mnemonic}}</div>
  </section>
  {{/reading_mnemonic}}

  {{#sentences}}
  <section class="context-panel">
    <div class="label">Context</div>
    <div id="word-back-context" class="context inline-target-context">{{sentences}}</div>
  </section>
  {{/sentences}}

  <span id="word-back-target" class="template-data">{{word}}</span>

  {{#audio}}
  <div class="audio">{{audio}}</div>
  {{/audio}}
</div>

<script>
(function () {
  var contexts = [
    document.getElementById("word-front-context"),
    document.getElementById("word-back-context")
  ];
  var target = document.getElementById("word-front-target") ||
    document.getElementById("word-back-target");

  if (!target || !target.textContent.trim()) {
    return;
  }

  var word = target.textContent.trim();
  var escapedWord = word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  var targetPattern = new RegExp(escapedWord, "u");

  contexts.forEach(function (context) {
    if (!context) {
      return;
    }

    if (context.querySelector("b, strong, vocabulary, .target-word, .vocabulary-highlight, .vocab-highlight")) {
      return;
    }

    context.innerHTML = context.innerHTML.replace(
      targetPattern,
      '<span class="target-word inline-target">' + word + "</span>"
    );
  });
})();
</script>
```

# Styling

```css
.card {
  margin: 0;
  padding: 0;
  background: #12100d;
  color: #eee4d4;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans JP",
    "Hiragino Sans", "Yu Gothic", "Meiryo", sans-serif;
  font-size: 24px;
  line-height: 1.35;
  text-align: center;
}

.card-shell {
  box-sizing: border-box;
  width: min(92vw, 680px);
  min-height: 86vh;
  margin: 0 auto;
  padding: clamp(18px, 4vw, 34px);
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: clamp(14px, 2.8vh, 24px);
}

.wide-card {
  width: min(98vw, 920px);
}

.kanji-prompt,
.kanji-answer {
  font-family: "Yu Mincho", "Hiragino Mincho ProN", "Noto Serif CJK JP",
    "Noto Serif JP", "Source Han Serif JP", serif;
  font-weight: 100;
  line-height: 1;
  color: #f7efe2;
}

.kanji-prompt {
  font-size: clamp(112px, 34vw, 220px);
}

.kanji-answer {
  font-size: clamp(72px, 21vw, 138px);
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.kanji-info-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.info-panel,
.radical-panel,
.word-kanji-panel,
.similar-panel,
.mnemonic-panel,
.meaning-panel,
.context-panel {
  border: 1px solid rgba(238, 228, 212, 0.14);
  border-radius: 18px;
  background: rgba(31, 28, 23, 0.92);
  padding: 14px 16px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
}

.label {
  margin-bottom: 6px;
  color: #c2a674;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.value {
  font-size: clamp(20px, 4.8vw, 30px);
  font-weight: 650;
}

.reading {
  font-family: "Noto Sans JP", "Hiragino Sans", "Yu Gothic", sans-serif;
}

.radicals {
  font-family: "Yu Mincho", "Hiragino Mincho ProN", "Noto Serif CJK JP",
    "Noto Serif JP", "Source Han Serif JP", serif;
  font-size: clamp(30px, 8vw, 48px);
  line-height: 1.15;
}

.word-kanji {
  font-family: "Yu Mincho", "Hiragino Mincho ProN", "Noto Serif CJK JP",
    "Noto Serif JP", "Source Han Serif JP", serif;
  font-size: clamp(30px, 8vw, 48px);
  line-height: 1.15;
}

.similar-kanji {
  font-family: "Yu Mincho", "Hiragino Mincho ProN", "Noto Serif CJK JP",
    "Noto Serif JP", "Source Han Serif JP", serif;
  color: #ff5fa8;
  font-size: clamp(26px, 7vw, 42px);
  line-height: 1.15;
}

.radical-names,
.word-kanji-names {
  margin-top: 8px;
  color: #d8c8ad;
  font-size: clamp(16px, 3.8vw, 22px);
  line-height: 1.35;
}

.mnemonic {
  color: #eee4d4;
  font-size: clamp(16px, 3.6vw, 21px);
  line-height: 1.45;
  text-align: left;
}

.text {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Roboto",
    "Helvetica Neue", Arial, sans-serif;
}

.hiragana {
  font-family: "Noto Sans JP", "Hiragino Sans", "Yu Gothic", "Meiryo",
    sans-serif;
}

radical,
.radical-highlight {
  color: #37c3ff;
  font-weight: 750;
}

kanji,
.kanji-highlight {
  color: #ff5fa8;
  font-weight: 750;
}

vocabulary,
.vocabulary-highlight,
.vocab-highlight,
.word-card .context b,
.word-card .context strong {
  color: #c77dff;
  font-weight: 750;
}

reading,
.reading-highlight {
  color: #ff5fa8;
  font-weight: 750;
}

.context {
  font-family: "Yu Mincho", "Hiragino Mincho ProN", "Noto Serif CJK JP",
    "Noto Serif JP", "Source Han Serif JP", serif;
  font-size: clamp(25px, 6vw, 42px);
  line-height: 1.55;
  text-wrap: balance;
}

.inline-target-context {
  width: 100%;
}

.target-word {
  display: inline-block;
  align-self: center;
  border-radius: 18px;
  background: #eee4d4;
  color: #171410;
  padding: 8px 20px 10px;
  font-family: "Yu Mincho", "Hiragino Mincho ProN", "Noto Serif CJK JP",
    "Noto Serif JP", "Source Han Serif JP", serif;
  font-size: clamp(44px, 11vw, 86px);
  font-weight: 650;
  line-height: 1.08;
}

.inline-target,
.word-card .context b,
.word-card .context strong,
.word-card .context vocabulary {
  display: inline-block;
  vertical-align: baseline;
  border-radius: 0.35em;
  background: #eee4d4;
  color: #171410;
  padding: 0 0.22em 0.04em;
  font-size: 1em;
  line-height: 1.08;
}

.template-data {
  display: none;
}

.word-reading {
  color: #d8c8ad;
  font-size: clamp(26px, 6vw, 42px);
  font-weight: 650;
}

.word-meaning {
  font-size: clamp(18px, 4.2vw, 28px);
  line-height: 1.4;
  text-align: left;
}

.meanings {
  margin: 0;
  padding-left: 1.35em;
}

.meanings li {
  margin: 0.18em 0;
}

.meaning-tag,
.meaning-see {
  display: inline-block;
  border-radius: 999px;
  padding: 0.05em 0.5em 0.12em;
  font-size: 0.72em;
  font-weight: 700;
  white-space: nowrap;
}

.meaning-tag {
  background: #4b3f2d;
  color: #f2ddad;
}

.meaning-see {
  background: #263d46;
  color: #b9deec;
  display: none;
}

.compact-meta {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  color: #cdbb9e;
  font-size: clamp(15px, 3.4vw, 20px);
}

.compact-meta span {
  border-radius: 999px;
  background: rgba(238, 228, 212, 0.1);
  padding: 5px 12px;
}

.audio {
  height: 28px;
  opacity: 0.9;
}

@media (max-width: 520px) {
  .card-shell {
    width: 96vw;
    min-height: 82vh;
    padding: 16px 12px;
  }

  .info-grid {
    grid-template-columns: 1fr;
  }

  .word-meaning {
    text-align: center;
  }
}
```
