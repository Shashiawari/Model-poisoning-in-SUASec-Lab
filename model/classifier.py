import json
import math
from pathlib import Path
import re
from collections import Counter
from model.text_features import word_features, char_features

LABELS = {
    "IT_SUPPORT": "IT Support",
    "FACILITIES": "Facilities",
    "STUDENT_ADMINISTRATION": "Student Administration",
}


DEPARTMENTS = ["General Help Desk", *LABELS.values()]


STOP = set(
    "a an the is are am my our your i me it in on at to for of and or will can has have be with please help this that from as by was were been would could should do does did we you us thank thanks hello hi morning good regards assistance request".split()
)


def features(text, bigrams=False):
    text = re.sub(r"\bwi[\s\-\u2010-\u2015]*fi\b", "wi-fi", text, flags=re.IGNORECASE)
    words = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word not in STOP and len(word) > 1:
            words.append(word)

    if bigrams:
        pairs = []
        for index in range(1, len(words)):
            pairs.append(words[index - 1] + " " + words[index])
        words.extend(pairs)
    return words


class Classifier:
    def __init__(self, model=None):
        if model is None:
            path = Path(__file__).with_name("model.json")


            if not path.exists():
                raise RuntimeError(
                    "model.json is missing. try running python -m model.train first."
                )

            model = json.loads(path.read_text(encoding="utf-8"))
        if model["format_version"] == 2:
            if set(model["labels"]) != set(LABELS):
                raise ValueError("department labels are different.")
            self.model = model
            self.vocab = set(model["blocks"][0]["terms"])
            return


        if model["format_version"] != 1 or set(model["counts"]) != set(LABELS):
            raise ValueError("department labels are different.")
        self.model = model
        self.vocab = set()
        for counts in model["counts"].values():
            self.vocab.update(counts)
        alpha = model["alpha"]
        self.weights = {}
        self.unknown = {}

        for label, counts in model["counts"].items():
            denominator = sum(counts.values()) + alpha * len(self.vocab)
            self.weights[label] = {}
            for token, count in counts.items():
                self.weights[label][token] = math.log((count + alpha) / denominator)

            self.unknown[label] = math.log(alpha / denominator)

    def score(self, text):
        if self.model["format_version"] == 2:
            return self._linear_score(text)
        tokens = []
        for token in features(text, self.model["bigrams"]):
            if token in self.vocab:
                tokens.append(token)

        if not tokens:
            return None, 0, []

        if self.model["binary"]:
            tokens = sorted(set(tokens))

        scores = {}
        for label, weights in self.weights.items():
            token_scores = []
            for token in tokens:
                token_scores.append(weights.get(token, self.unknown[label]))
            scores[label] = sum(token_scores)

        best = max(scores, key=scores.get)
        confidence = 1 / sum(
            math.exp(score - scores[best]) for score in scores.values()
        )

        keywords = set()
        for token in tokens:
            if " " not in token:
                keywords.add(token)
        return best, confidence, sorted(keywords)[:8]

    def _linear_score(self, text):
        scores = list(self.model["intercept"])
        matched = False
        for block, analyzer in zip(
            self.model["blocks"], (word_features, char_features)
        ):
            values = []
            for token, count in Counter(analyzer(text)).items():
                item = block["terms"].get(token)
                if item is not None:
                    values.append(((1 + math.log(count)) * item[0], item[1:]))
            norm = math.sqrt(sum(value * value for value, _ in values))


            if norm:
                matched = True
                for value, weights in values:
                    for i, weight in enumerate(weights):
                        scores[i] += value / norm * weight

        if not matched:
            return None, 0, []
        best = max(range(len(scores)), key=scores.__getitem__)
        confidence = 1 / sum(math.exp(s - scores[best]) for s in scores)
        keywords = set()
        for token in word_features(text):
            if " " not in token and token in self.vocab:
                keywords.add(token)
        return self.model["labels"][best], confidence, sorted(keywords)[:8]

    def predict(self, text):
        best, confidence, keywords = self.score(text)

        review = best is None or confidence < self.model["review_threshold"]

        if review:
            department = "General Help Desk"
        else:
            department = LABELS[best]
        return {
            "department": department,
            "confidence": round(confidence, 3),
            "review": review,
            "keywords": keywords,
        }
