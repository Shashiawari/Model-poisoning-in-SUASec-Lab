import re
import unicodedata


def words(text):
    text = unicodedata.normalize("NFKD", text.lower())
    letters = []
    for char in text:
        if not unicodedata.combining(char):
            letters.append(char)
    text = "".join(letters)

    text = re.sub(r"(?<=[a-z])[^a-z0-9\s]+(?=[a-z])", "", text)
    return re.findall(r"[a-z]{2,}", text)


def word_features(text):
    tokens = words(text)
    result = tokens.copy()
    for index in range(1, len(tokens)):
        result.append(tokens[index - 1] + " " + tokens[index])
    return result


def char_features(text):
    result = []
    for token in words(text):
        padded = " " + token + " "
        for length in (3, 4, 5):
            for start in range(len(padded) - length + 1):
                result.append(padded[start : start + length])
    return result
