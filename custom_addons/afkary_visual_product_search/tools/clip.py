"""CLIP image and text encoders run locally with ONNX Runtime.

The model files (vision_model.onnx, text_model.onnx, vocab.json, merges.txt)
are the ONNX export of OpenAI's CLIP published by Xenova on Hugging Face. They
are read from a folder on the server; nothing is sent anywhere.

Embeddings are L2-normalised float32 vectors, so a dot product is the cosine
similarity. Images and texts share the same space: comparing an image to the
text "a photo of a vase" is how the photo is recognised without any AI service.
"""

import base64
import html
import json
import logging
import os
import re
import threading
from functools import lru_cache

try:
    import numpy as np
except ImportError:
    np = None
try:
    import onnxruntime
except ImportError:
    onnxruntime = None

from PIL import Image

_logger = logging.getLogger(__name__)

MODELS = {
    # code: (label, folder name, embedding size)
    "clip-vit-base-patch32": ("CLIP ViT-B/32 (OpenAI, local)", "clip-vit-base-patch32", 512),
}
DEFAULT_MODEL = "clip-vit-base-patch32"
IMAGE_SIZE = 224
MEAN = (0.48145466, 0.4578275, 0.40821073)
STD = (0.26862954, 0.26130258, 0.27577711)
CONTEXT_LENGTH = 77
START, END = 49406, 49407
# Searches running the model at once in one server process; more wait their turn
# rather than taking all the memory and processors of the server.
MAX_PARALLEL = 2


class ModelError(Exception):
    """The model cannot be used: missing package, folder or file."""


def available():
    return np is not None and onnxruntime is not None


def default_folder():
    return os.path.join(os.path.expanduser("~"), "odoo20", "ai_models")


# ---------------------------------------------------------------------------
# Tokenizer (byte-level BPE of CLIP, written out to avoid another dependency)
# ---------------------------------------------------------------------------

@lru_cache
def _bytes_to_unicode():
    printable = (
        list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1)))
    codes, extra = printable[:], 0
    for byte in range(256):
        if byte not in printable:
            printable.append(byte)
            codes.append(256 + extra)
            extra += 1
    return dict(zip(printable, map(chr, codes)))


class ClipTokenizer:
    # Letters, digits and other signs are split apart, as in CLIP's own tokenizer.
    _pattern = re.compile(
        r"<\|startoftext\|>|<\|endoftext\|>|'s|'t|'re|'ve|'m|'ll|'d|[^\W\d_]+|\d|[^\s\w]+|_", re.IGNORECASE)

    def __init__(self, folder):
        with open(os.path.join(folder, "vocab.json"), encoding="utf-8") as file:
            self.encoder = json.load(file)
        with open(os.path.join(folder, "merges.txt"), encoding="utf-8") as file:
            merges = [tuple(line.split()) for line in file.read().split("\n")[1:] if line.strip()]
        self.ranks = {merge: rank for rank, merge in enumerate(merges)}
        self.byte_encoder = _bytes_to_unicode()
        self.cache = {}

    def _bpe(self, token):
        if token in self.cache:
            return self.cache[token]
        word = (*token[:-1], token[-1] + "</w>")
        while len(word) > 1:
            pairs = {(word[i], word[i + 1]) for i in range(len(word) - 1)}
            best = min(pairs, key=lambda pair: self.ranks.get(pair, float("inf")))
            if best not in self.ranks:
                break
            merged, i = [], 0
            while i < len(word):
                if i < len(word) - 1 and (word[i], word[i + 1]) == best:
                    merged.append(word[i] + word[i + 1])
                    i += 2
                else:
                    merged.append(word[i])
                    i += 1
            word = tuple(merged)
        self.cache[token] = word
        return word

    def encode(self, text):
        text = " ".join(html.unescape(html.unescape(text)).split()).lower()
        ids = []
        for token in self._pattern.findall(text):
            token = "".join(self.byte_encoder[byte] for byte in token.encode("utf-8"))
            ids += [self.encoder[part] for part in self._bpe(token) if part in self.encoder]
        return [START, *ids[:CONTEXT_LENGTH - 2], END]


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

def to_square(image, size=IMAGE_SIZE):
    """The whole picture on a white square, so that wide desks keep their ends."""
    image = image.convert("RGB")
    image.thumbnail((size, size), Image.Resampling.BICUBIC)
    square = Image.new("RGB", (size, size), (255, 255, 255))
    square.paste(image, ((size - image.width) // 2, (size - image.height) // 2))
    return square


def pixels(images):
    array = np.stack([np.asarray(to_square(image), dtype=np.float32) / 255.0 for image in images])
    array = (array - np.array(MEAN, dtype=np.float32)) / np.array(STD, dtype=np.float32)
    return array.transpose(0, 3, 1, 2).copy()  # batch, channels, height, width


def normalize(vectors):
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return (vectors / np.maximum(norms, 1e-12)).astype(np.float32)


# ---------------------------------------------------------------------------
# Encoders, loaded once per server process
# ---------------------------------------------------------------------------

class ClipModel:
    def __init__(self, folder):
        self.folder = folder
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(MAX_PARALLEL)
        self._vision = None
        self._tokenizer = None

    def _session(self, name):
        path = os.path.join(self.folder, name)
        if not os.path.isfile(path):
            raise ModelError(f"Model file not found: {path}")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))
        options.log_severity_level = 3
        return onnxruntime.InferenceSession(path, options, providers=["CPUExecutionProvider"])

    def encode_images(self, images):
        with self.lock:
            if self._vision is None:
                self._vision = self._session("vision_model.onnx")
                _logger.info("Visual search: image model loaded from %s", self.folder)
        with self.slots:
            output = self._vision.run(None, {"pixel_values": pixels(images)})[0]
        return normalize(output)

    def encode_texts(self, texts, batch_size=64):
        """Only needed to (re)build the labels: the session is not kept in memory."""
        with self.lock:
            if self._tokenizer is None:
                self._tokenizer = ClipTokenizer(self.folder)
        session = self._session("text_model.onnx")
        vectors = []
        for start in range(0, len(texts), batch_size):
            tokens = [self._tokenizer.encode(text) for text in texts[start:start + batch_size]]
            width = max(map(len, tokens))
            ids = np.array([row + [END] * (width - len(row)) for row in tokens], dtype=np.int64)
            vectors.append(session.run(None, {"input_ids": ids})[0])
        del session
        return normalize(np.concatenate(vectors)) if vectors else np.zeros((0, 512), dtype=np.float32)


_models = {}
_models_lock = threading.Lock()


def get_model(code, folder):
    """The encoder of model ``code`` stored under ``folder``.

    :raise ModelError: when the packages or the files are missing
    """
    if not available():
        raise ModelError("The Python packages 'numpy' and 'onnxruntime' are not installed")
    if code not in MODELS:
        raise ModelError(f"Unknown model {code!r}")
    path = os.path.join(folder or default_folder(), MODELS[code][1])
    if not os.path.isfile(os.path.join(path, "vision_model.onnx")):
        raise ModelError(f"Model files not found in {path}")
    with _models_lock:
        if path not in _models:
            _models[path] = ClipModel(path)
        return _models[path]


def to_text(vector):
    """Store a vector as text (base64 of float32)."""
    return base64.b64encode(np.asarray(vector, dtype=np.float32).tobytes()).decode()


def from_text(value):
    return np.frombuffer(base64.b64decode(value), dtype=np.float32)
