"""«Traducir»: translating the text of a document inside the computer (task R.11).

The one exception to the principle «Sin IA» (CLAUDE.md §2.8, Julen's decision
of 01/12/2026). The text never leaves the computer:

- the engine is CTranslate2 (MIT licence), inside the program;
- the models are OPUS-MT, of the University of Helsinki (CC-BY 4.0), made
  smaller by ``tools/modelos_traduccion.py``. Each pair of languages is
  downloaded once, only when the person asks for it, from the project's own
  page on GitHub (the same place new versions come from). A download is
  accepted only with the size and the fingerprint written here.

Between two languages without a model of their own the text goes through
Spanish or English (French → Galician is French → Spanish → Galician).

The document is never changed: the translation is shown beside it.
"""

import contextlib
import os
import re
import shutil
import threading
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from app.core.i18n import N_
from app.core.text import normalize_for_search

# ---- languages ---------------------------------------------------------------

# The languages that can be translated, in the order they are offered.
LANGUAGES: dict[str, str] = {
    "es": N_("Español"),
    "en": N_("Inglés"),
    "fr": N_("Francés"),
    "de": N_("Alemán"),
    "it": N_("Italiano"),
    "pt": N_("Portugués"),
    "ca": N_("Catalán"),
    "eu": N_("Euskera"),
    "gl": N_("Gallego"),
}
HUBS = ("es", "en")  # the languages a translation may go through


@dataclass(frozen=True)
class Model:
    """One OPUS-MT model: translates from ``source`` into ``target``."""

    name: str  # as in Helsinki-NLP/opus-mt-<name>, and the file traduccion-<name>.zip
    source: str
    target: str
    size: int = 0  # bytes of the zip file published (0: not published yet)
    sha256: str = ""
    # For a model that writes in several languages: the word that says which.
    prefix: str = ""

    @property
    def file_name(self) -> str:
        return f"traduccion-{self.name}.zip"


def _models(*rows: tuple) -> dict[tuple[str, str], Model]:
    found = {}
    for row in rows:
        model = Model(*row[:5], prefix=PREFIXES.get(row[0], ""))
        found[(model.source, model.target)] = model
    return found


# Models that write in several languages are told which one by a first word.
PREFIXES = {"en-ROMANCE": ">>pt<<"}


# Published in the release RELEASE_TAG of the project (made by
# tools/modelos_traduccion.py; the sizes and fingerprints are those it wrote).
# Catalan, Galician and Basque go to and from English through Spanish: their
# own English models translate much worse (checked with the test sentences).
MODELS: dict[tuple[str, str], Model] = _models(
    (
        "en-es",
        "en",
        "es",
        82472470,
        "845f32b855b847a406720cdbf94c73de032e32bfd876597f94a8183ca5d44b23",
    ),
    (
        "es-en",
        "es",
        "en",
        82472470,
        "f34d85bf207684523a94b7707eeb5e07433dd713c76839eea1b1217bb1caeac3",
    ),
    (
        "fr-es",
        "fr",
        "es",
        88281042,
        "38b30349eecbb5b83d7f60d90cbec3f20ca643a14329cea5cddfa62012cb7646",
    ),
    (
        "es-fr",
        "es",
        "fr",
        88281042,
        "047f1220519e0e3af34debc2e67afb36abb97f7b9b1746e1496c2f9a411c2f85",
    ),
    (
        "de-es",
        "de",
        "es",
        80462150,
        "13786fa2901bb6cae53f0e3911d30abfea82cbb8bbca5ab88dcb66bd034c41c7",
    ),
    (
        "es-de",
        "es",
        "de",
        80462150,
        "432a87939706289389ab66cc6a03d3bb4182e0d14cb108faaf2f02c6c1d59333",
    ),
    (
        "it-es",
        "it",
        "es",
        79228512,
        "1c802811e84d7d3ed60395aa49d999a6e58060979442ad60fb4644a1ef68104c",
    ),
    (
        "es-it",
        "es",
        "it",
        79228512,
        "e9fcdcde2c1f0e75e31e9da3bd5371b56ec5f33b1bdaca1804e0e962d45755d7",
    ),
    (
        "ca-es",
        "ca",
        "es",
        74098810,
        "975bab12aa254186b4008285f73e9762dc04806720d08cfd73f95a2823cf16a8",
    ),
    (
        "es-ca",
        "es",
        "ca",
        75433743,
        "f26d8614c0ed700fb95b9b9fd433a28af921b3b3d96b61a51d58c1ef0fd17c3c",
    ),
    (
        "gl-es",
        "gl",
        "es",
        49494254,
        "4bc7e7a81e219c5ba8ec8cbcca6a0638e9dbfbe59eca7a8044ed3d19b1dd4d18",
    ),
    (
        "es-gl",
        "es",
        "gl",
        49494254,
        "763a6a9180518802ae2a008d60f8aa3eaf4a544800cfa49bcd5222c3141d63c4",
    ),
    (
        "eu-es",
        "eu",
        "es",
        78710365,
        "a14fd3b93e61641f3eb5f38c693f04438c007dc1c94ee0c5e8fa43fa625ede3a",
    ),
    (
        "es-eu",
        "es",
        "eu",
        78710365,
        "df58dfc4d83352223fa48c1c09714bbf8a6119a41b2f24df8a4ed3413493e04f",
    ),
    (
        "fr-en",
        "fr",
        "en",
        79349023,
        "b7b18622af6a0170f8b99c8f54f81eadc7af250203272106b11b2d7d0e1e8756",
    ),
    (
        "de-en",
        "de",
        "en",
        78539936,
        "da69a2dd372d8ac417749907267f50b157c26892dcaad7ee1061e3bbb9cc7f5b",
    ),
    (
        "it-en",
        "it",
        "en",
        91147631,
        "9c81715837eee98a8c66d7dd7b4e9c440588fbe7562cec4a86968c69958e3b30",
    ),
    (
        "en-fr",
        "en",
        "fr",
        79349023,
        "3452f3264b3a4f6f05a416b75153646dcdb9d89abf76151a7e71309d3a96cf1c",
    ),
    (
        "en-de",
        "en",
        "de",
        78539935,
        "99106c64e79247bdd8219d7157be5fd6d44fff3201937d232d94a45ff8c309c0",
    ),
    (
        "en-it",
        "en",
        "it",
        90952148,
        "fd6bb6ff3f4e313ad200ead56e5512a5a4fa9d33afb565a22f6cdf3514e59578",
    ),
    (
        "ROMANCE-en",
        "pt",
        "en",
        82294765,
        "8187199186ad2b2381cab5b58546c8e36f70dd88dcc0c214d033f51328e02e6e",
    ),
    (
        "en-ROMANCE",
        "en",
        "pt",
        82290396,
        "5aabfa97a98d08bff8e5d8e3b3b71ff9127869385ec29fc012a585d2c406f2b3",
    ),
)

RELEASE_TAG = "modelos-traduccion-1"
REPOSITORY = "Lehendakari02/Papiro-PDF"
DOWNLOAD_PREFIX = f"https://github.com/{REPOSITORY}/releases/download/{RELEASE_TAG}/"

FOLDER = "traduccion"  # inside the program's data folder

# Settings.
TARGET_SETTING = "traducir/a"  # a code of LANGUAGES; "" or missing: the interface's
SOURCE_SETTING = "traducir/de"  # a code of LANGUAGES; "" or missing: find it out
FOLLOW_SETTING = "traducir/seguir_pagina"  # translate each page as it is reached


def route(source: str, target: str) -> list[Model] | None:
    """The models that take a text from ``source`` to ``target``, in order.

    A model of its own if there is one; otherwise through Spanish or English.
    None if the languages are the same or there is no way.
    """
    if source == target or source not in LANGUAGES or target not in LANGUAGES:
        return None
    direct = MODELS.get((source, target))
    if direct is not None:
        return [direct]
    for hub in HUBS:
        first, second = MODELS.get((source, hub)), MODELS.get((hub, target))
        if first is not None and second is not None:
            return [first, second]
    # Through both (Portuguese → English → Spanish → Catalan).
    for one, two in (HUBS, HUBS[::-1]):
        steps = [MODELS.get((source, one)), MODELS.get((one, two)), MODELS.get((two, target))]
        if all(steps):
            return steps
    return None


def targets_from(source: str) -> list[str]:
    """The languages a text in ``source`` can be translated into."""
    return [code for code in LANGUAGES if route(source, code)]


def default_target(interface_language: str) -> str:
    return interface_language if interface_language in LANGUAGES else "es"


# ---- finding out the language of a text --------------------------------------

# The most common short words of each language: a text is in the language
# whose words it uses most. No model, just counting (as the OCR does).
_COMMON = {
    "es": "el la los las de del que y en un una por con para es se no al lo como más pero "
    "sus le ha este esta son entre cuando muy sin sobre también fue había ya hasta donde",
    "en": "the of and to in is that for it with as was on be by are this which or from at "
    "an have not has were but they their been its can would will there all shall any",
    "fr": "le la les de des du et est que un une dans pour qui sur au aux pas par ce cette "
    "sont avec ne il elle ou mais nous vous leur été être fait comme tout",
    "de": "der die das und ist in den von zu mit sich des auf für nicht ein eine dem als "
    "auch es an werden aus er hat dass sie nach bei oder wird sind noch wie",
    "it": "il la di che e è un una per non in del della dei delle con sono gli le al alla "
    "si da come anche più ma questo questa nel nella essere stato ha",
    "pt": "o a os as de do da dos das que e é em um uma para com não por se na no mais "
    "como mas ao foi ser são pelo pela também seu sua está nos quando",
    "ca": "el la els les de del que i és en un una per amb no als al es ho com més però "
    "seu seva aquest aquesta són entre quan molt sense també ha va fer pel",
    "eu": "eta da ez du bat dira ere edo baina dute zen izan behar hori hau horren beste "
    "dela duen eman egin hala bere gure zuen dago egiten baita baino",
    "gl": "o a os as de do da dos das que e é en un unha por con para non se ao máis "
    "como pero seu súa este esta son entre cando moi sen tamén foi xa ata onde",
}
_WORDS = {code: set(words.split()) for code, words in _COMMON.items()}
_LETTERS = {  # letters (or pieces of words) almost only one of them has
    "es": ("ñ", "¿", "¡", "ción"),
    "pt": ("ã", "õ", "ção", "ções", "lh", "nh"),
    "ca": ("l·l", "ç", "ny", "è", "ò"),
    "fr": ("ç", "è", "ê", "eau", "œ"),
    "de": ("ß", "ä", "ö", "ü", "sch"),
    "gl": ("ción", "xe", "nh"),
    "eu": ("tz", "tx", "rr", "ak"),
}
MIN_WORDS = 4  # fewer words than this: too little to tell


def detect_language(text: str) -> str | None:
    """The language a text is most likely in (a code of LANGUAGES), or None."""
    words = re.findall(r"[^\W\d_]+(?:·[^\W\d_]+)?", text.lower())
    if len(words) < MIN_WORDS:
        return None
    words = words[:3000]
    scores = dict.fromkeys(_COMMON, 0.0)
    for word in words:
        for code, common in _WORDS.items():
            if word in common:
                scores[code] += 1.0
    sample = " ".join(words)
    for code, pieces in _LETTERS.items():
        scores[code] += 0.15 * sum(sample.count(piece) for piece in pieces) / max(1, len(words))
    best = max(scores, key=lambda code: scores[code])
    if scores[best] < max(1.0, len(words) * 0.04):
        return None
    return best


# ---- cutting a text in sentences ---------------------------------------------

# Words followed by a full stop that does not end a sentence.
_ABBREVIATIONS = set(
    normalize_for_search(
        "art arts núm nº no sr sra sres srta dr dra dña d ud uds vd vds etc pág págs p pp "
        "ej vol cap apdo fig tel av avda c/ ss sig mr mrs ms st vs eg ie cf approx inc ltd "
        "co corp jr prof ing lic gral excmo ilmo s.a s.l mme mlle bzw usw nr abs vgl ca"
    ).split()
)
_SENTENCE_END = re.compile(r"[.!?…]+[\"'»”’)\]]*\s+(?=[\"'«“‘(\[¿¡]?[A-ZÁÉÍÓÚÑÜÇÀÈÒÏ0-9])")
MAX_SENTENCE = 400  # letters; a longer sentence is cut at a ; or a , to translate it
_SOFT_CUTS = re.compile(r"(?<=[;:])\s+|(?<=,)\s+")


def sentence_ends(text: str) -> list[int]:
    """Where each sentence of a paragraph ends (the last one, at the end of the
    text, is not told)."""
    ends: list[int] = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        before = text[start : match.start()].split()
        last = normalize_for_search(before[-1]) if before else ""
        if last in _ABBREVIATIONS or (len(last) == 1 and last.isalpha()):
            continue  # «art. 14», «J. Smith»
        ends.append(match.end())
        start = match.end()
    return ends


def split_sentences(paragraph: str) -> list[str]:
    """The sentences of a paragraph, as written (no letter is lost)."""
    text = " ".join(paragraph.split())
    if not text:
        return []
    ends = [0, *sentence_ends(text), len(text)]
    out: list[str] = []
    for start, stop in zip(ends, ends[1:], strict=False):
        out.extend(_cut_long(text[start:stop].strip()))
    return [sentence for sentence in out if sentence]


def _cut_long(sentence: str) -> list[str]:
    if len(sentence) <= MAX_SENTENCE:
        return [sentence]
    pieces, current = [], ""
    for part in _SOFT_CUTS.split(sentence):
        if current and len(current) + len(part) + 1 > MAX_SENTENCE:
            pieces.append(current)
            current = part
        else:
            current = f"{current} {part}" if current else part
    if current:
        pieces.append(current)
    # A piece with no comma at all is still too long: cut it between words.
    out = []
    for piece in pieces:
        while len(piece) > MAX_SENTENCE * 2:
            cut = piece.rfind(" ", 0, MAX_SENTENCE)
            cut = cut if cut > 0 else MAX_SENTENCE
            out.append(piece[:cut])
            piece = piece[cut:].lstrip()
        out.append(piece)
    return out


_ENDS = tuple('.:;!?»"”)')


def _is_speck(line: str) -> bool:
    """A line with no letter or digit, or a single letter: dirt read from a
    scan, not text («:», «·», «z»)."""
    if not line:
        return False
    return not any(char.isalnum() for char in line) or (len(line) == 1 and line.isalpha())


def join_wrapped_lines(text: str) -> str:
    """Lines of one paragraph made one line again. Text read from a scan
    (and from some PDFs) gives every line apart, and a sentence cut in two
    is translated badly. A line goes on with the next one when it does not
    end a sentence and the next one starts with a small letter; a word cut
    with a hyphen is joined. Specks a scan leaves as lines of their own (a
    lone «:» or «z») are left out, so they do not cut a paragraph."""
    out: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if _is_speck(stripped):
            continue
        if out and stripped and out[-1].strip():
            last = out[-1].rstrip()
            if stripped[0].islower() and not last.endswith(_ENDS):
                if last.endswith("-") and len(last) > 1 and last[-2].isalpha():
                    out[-1] = last[:-1] + stripped
                else:
                    out[-1] = last + " " + stripped
                continue
        out.append(line)
    return "\n".join(out)


def has_words(text: str) -> bool:
    """Whether there is anything to translate (not just numbers or signs)."""
    return bool(re.search(r"[^\W\d_]{2,}", text))


# ---- the engine --------------------------------------------------------------


class TranslationError(Exception):
    """The text could not be translated (a model missing or broken…)."""


class TranslationCancelled(TranslationError):
    """The person stopped it."""


def _threads() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def _tidy(text: str) -> str:
    """Put right what taking the words apart leaves: «sol· licitud»."""
    return re.sub(r"(?<=\w)· (?=\w)", "·", text)


class Engine:
    """One model loaded in memory, ready to translate sentences.

    CTranslate2 lets other Python code run while it translates, so it can
    work in a thread without making the window wait.
    """

    BEAM = 2  # how many ways of saying it are tried: 2 is nearly as good as 4, twice as fast

    def __init__(self, folder: Path, threads: int | None = None) -> None:
        try:
            import ctranslate2
            import sentencepiece
        except ImportError as error:  # pragma: no cover - only in a broken install
            raise TranslationError(f"the translation engine is missing: {error}") from error
        folder = Path(folder)
        try:
            self._translator = ctranslate2.Translator(
                str(folder),
                device="cpu",
                compute_type="int8",
                inter_threads=1,
                intra_threads=threads or _threads(),
            )
            self._source = sentencepiece.SentencePieceProcessor(
                model_file=str(folder / "source.spm")
            )
            self._target = sentencepiece.SentencePieceProcessor(
                model_file=str(folder / "target.spm")
            )
        except Exception as error:
            raise TranslationError(f"the model in {folder.name} cannot be used: {error}") from error
        self.folder = folder

    def translate(self, sentences: list[str], prefix: str = "") -> list[str]:
        """The sentences translated, in the same order. ``prefix``: the word
        that tells a model of several languages which one to write in."""
        if not sentences:
            return []
        first = [prefix] if prefix else []
        batch = [
            first + self._source.encode(sentence, out_type=str) + ["</s>"] for sentence in sentences
        ]
        try:
            results = self._translator.translate_batch(
                batch,
                beam_size=self.BEAM,
                max_batch_size=16,
                max_decoding_length=min(512, 2 * max(len(tokens) for tokens in batch) + 16),
                replace_unknowns=True,
            )
        except Exception as error:
            raise TranslationError(f"the model could not translate: {error}") from error
        out = []
        for result in results:
            tokens = [token for token in result.hypotheses[0] if token not in ("</s>", "<pad>")]
            out.append(_tidy(self._target.decode(tokens)))
        return out


# ---- the models on the computer ----------------------------------------------


def model_folder(folder: Path, model: Model) -> Path:
    return Path(folder) / model.name


def is_installed(folder: Path, model: Model) -> bool:
    place = model_folder(folder, model)
    return all((place / name).is_file() for name in ("model.bin", "source.spm", "target.spm"))


def missing_models(folder: Path, models: Iterable[Model]) -> list[Model]:
    return [model for model in models if not is_installed(folder, model)]


def installed(folder: Path) -> list[tuple[Model, int]]:
    """The models downloaded, each with the space it takes (bytes)."""
    found = []
    for model in MODELS.values():
        if is_installed(folder, model):
            place = model_folder(folder, model)
            size = sum(f.stat().st_size for f in place.iterdir() if f.is_file())
            found.append((model, size))
    return found


def remove(folder: Path, model: Model) -> None:
    """Take a downloaded model away (it can be downloaded again)."""
    shutil.rmtree(model_folder(folder, model), ignore_errors=True)


def download_size(models: Iterable[Model]) -> int:
    return sum(model.size for model in models)


def is_published(model: Model) -> bool:
    return model.size > 0 and len(model.sha256) == 64


def download(
    folder: Path,
    model: Model,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    opener=None,
) -> None:
    """Download a model from the project's page and put it in place.

    Checks that it is exactly the file published (size and fingerprint),
    as new versions are. Raises ``TranslationCancelled`` or ``TranslationError``;
    nothing half-done is left behind.
    """
    from app.core import updates

    if not is_published(model):
        raise TranslationError(f"the model {model.name} is not published")
    folder = Path(folder)
    asset = updates.Asset(
        model.file_name, DOWNLOAD_PREFIX + model.file_name, model.size, model.sha256
    )
    release = updates.Release(RELEASE_TAG, "", {asset.name: asset})
    downloads = folder / "descargas"
    kwargs = {} if opener is None else {"opener": opener}
    try:
        packed = _download_checked(updates, release, asset, downloads, progress, cancelled, kwargs)
        _unpack(packed, folder, model)
    finally:
        shutil.rmtree(downloads, ignore_errors=True)


def _download_checked(updates, release, asset, folder, progress, cancelled, kwargs) -> Path:
    if not asset.url.startswith(DOWNLOAD_PREFIX):
        raise TranslationError("the model is not the expected file")
    # updates.download only takes files of the project's releases, as here.
    try:
        return updates.download(release, asset, folder, progress, cancelled, **kwargs)
    except updates.UpdateCancelled as error:
        raise TranslationCancelled("cancelled") from error
    except updates.UpdateError as error:
        raise TranslationError(str(error)) from error


_MODEL_FILES = re.compile(r"[A-Za-z0-9_.-]+")
MAX_UNPACKED = 600 * 1024 * 1024


def _unpack(packed: Path, folder: Path, model: Model) -> None:
    target = model_folder(folder, model)
    partial = target.with_name(target.name + ".nuevo")
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    try:
        with zipfile.ZipFile(packed) as archive:
            total = 0
            for item in archive.infolist():
                total += item.file_size
                if not _MODEL_FILES.fullmatch(item.filename) or total > MAX_UNPACKED:
                    raise TranslationError("the model is not packed as expected")
            archive.extractall(partial)  # noqa: S202 (plain names, checked above)
        for name in ("model.bin", "source.spm", "target.spm"):
            if not (partial / name).is_file():
                raise TranslationError(f"the model has no {name}")
        shutil.rmtree(target, ignore_errors=True)
        os.replace(partial, target)
    except (OSError, zipfile.BadZipFile) as error:
        raise TranslationError(f"the model cannot be unpacked: {error}") from error
    finally:
        shutil.rmtree(partial, ignore_errors=True)


# ---- translating a text ------------------------------------------------------

BATCH = 8  # sentences translated at a time: the progress moves and «Detener» answers


class Translator:
    """Translates texts with the models of a folder, keeping the last ones
    loaded (loading one takes a second or two). Safe to use from one thread
    at a time; ``forget`` frees the memory."""

    KEPT = 2  # models kept loaded: the two of a translation through Spanish

    def __init__(self, folder: Path, engine_maker: Callable[[Path], Engine] = Engine) -> None:
        self.folder = Path(folder)
        self._make = engine_maker
        self._engines: dict[str, Engine] = {}
        self._lock = threading.Lock()

    def engine(self, model: Model) -> Engine:
        with self._lock:
            found = self._engines.pop(model.name, None)
            if found is None:
                if not is_installed(self.folder, model):
                    raise TranslationError(f"the model {model.name} is not downloaded")
                found = self._make(model_folder(self.folder, model))
            self._engines[model.name] = found  # the last used goes last
            while len(self._engines) > self.KEPT:
                self._engines.pop(next(iter(self._engines)))
            return found

    def forget(self) -> None:
        with self._lock:
            self._engines.clear()

    def translate(
        self,
        text: str,
        source: str,
        target: str,
        progress: Callable[[int, int], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> str:
        """``text`` translated; its paragraphs stay as they were (lines of one
        paragraph are joined first: ``join_wrapped_lines``)."""
        models = route(source, target)
        if models is None:
            raise TranslationError(f"no way from {source} to {target}")
        paragraphs = join_wrapped_lines(text).split("\n")
        # Every sentence of every paragraph, with where it goes back.
        places: list[tuple[int, int]] = []
        sentences: list[str] = []
        pieces: list[list[str]] = []
        for number, paragraph in enumerate(paragraphs):
            parts = split_sentences(paragraph)
            pieces.append(list(parts))
            for index, part in enumerate(parts):
                if has_words(part):
                    places.append((number, index))
                    sentences.append(part)
        total = len(sentences) * len(models)
        done = 0
        if progress is not None:
            progress(0, total)
        for model in models:
            engine = self.engine(model)
            translated: list[str] = []
            for start in range(0, len(sentences), BATCH):
                if cancelled is not None and cancelled():
                    raise TranslationCancelled("cancelled")
                chunk = sentences[start : start + BATCH]
                translated += engine.translate(chunk, model.prefix)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
            sentences = translated
        for (number, index), sentence in zip(places, sentences, strict=True):
            pieces[number][index] = sentence
        return "\n".join(" ".join(parts) for parts in pieces)


def tidy_downloads(folder: Path) -> None:
    """Remove what an interrupted download left behind."""
    with contextlib.suppress(OSError):
        shutil.rmtree(Path(folder) / "descargas", ignore_errors=True)
        for leftover in Path(folder).glob("*.nuevo"):
            shutil.rmtree(leftover, ignore_errors=True)
