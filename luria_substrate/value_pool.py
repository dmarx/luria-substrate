"""Lossless typed scalar and structured-string codec for interned storage.

No semantic interpretation of JSON strings: lexical slices are retained
exactly, and only canonical JSON string tokens may be replaced by references.
Atom and tuple IDs are local physical handles, not knowledge identities.
"""
from __future__ import annotations

from collections import OrderedDict
import hashlib
from itertools import islice
import json
import re

from .read_cache import WeightedLRU

# Atoms: arbitrary precision integer, raw UTF-8 string (surrogatepass),
# structured string skeleton. Tuple BLOB: concatenated positive varints.
SCALAR_SCHEMA = """
CREATE TABLE IF NOT EXISTS atom_pool (
    id INTEGER PRIMARY KEY, kind INTEGER NOT NULL CHECK(kind IN (0,1,2)),
    digest BLOB NOT NULL, data BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS atom_digest ON atom_pool(kind,digest);
"""
STRING_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"')
MIN_LEAF_BYTES = 128
SURROGATE_PAIR = re.compile(r"[\ud800-\udbff][\udc00-\udfff]")


def atom_digest(data):
    return hashlib.sha256(data).digest()


def varint(value):
    if type(value) is not int or value < 0:
        raise ValueError("unsigned integer required")
    out = bytearray()
    while value >= 128:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)


def take_varint(data, pos):
    value = shift = 0
    while pos < len(data):
        b = data[pos]
        pos += 1
        value |= (b & 127) << shift
        if b < 128:
            return value, pos
        shift += 7
        if shift > 63:
            raise ValueError("oversized physical handle")
    raise ValueError("truncated varint")


def handles(data):
    pos = 0
    while pos < len(data):
        value, pos = take_varint(data, pos)
        if value == 0:
            raise ValueError("zero physical handle")
        yield value


def _utf8(value):
    return value.encode("utf-8", errors="surrogatepass")


def _text(data):
    return data.decode("utf-8", errors="surrogatepass")


def _structured(value):
    # We deliberately don't normalize arbitrary JSON spelling or whitespace.
    # Only entire valid JSON containers qualify; string token spans are
    # preserved exactly by replacing only canonically escaped literals.
    if len(value) < MIN_LEAF_BYTES or value[:1] not in ("{", "["):
        return ()
    try:
        parsed = json.loads(value)
    except (ValueError, RecursionError):
        return ()
    if type(parsed) not in (dict, list):
        return ()
    result = []
    for match in STRING_TOKEN.finditer(value):
        raw = match.group()
        if len(raw) < MIN_LEAF_BYTES:
            continue
        leaf = json.loads(raw)
        if len(_utf8(leaf)) >= MIN_LEAF_BYTES and json.dumps(leaf, ensure_ascii=True) == raw:
            result.append((match.start(), match.end(), leaf))
    return result


def _skeleton_parts(data):
    """Yield literal bytes or positive leaf handles; zero terminates."""
    pos = 0
    while True:
        size, pos = take_varint(data, pos)
        end = pos + size
        if end > len(data):
            raise ValueError("truncated structured literal")
        yield data[pos:end]
        pos = end
        leaf, pos = take_varint(data, pos)
        if leaf == 0:
            if pos != len(data):
                raise ValueError("trailing structured bytes")
            return
        yield leaf


class ValuePool:
    """Append-only physical atom/tuple pools with transaction-local caches."""
    def __init__(self, db, *, optimize=False):
        self.db = db
        self.optimize = optimize
        self.decoded_cache = None
        self.scalar_cache = None
        self.write_cache = None
        self.read_cache = None

    def begin(self):
        self.write_cache = OrderedDict()
        self.read_cache = OrderedDict()
        if self.optimize:
            self.decoded_cache = WeightedLRU(8 << 20)
            self.scalar_cache = WeightedLRU(4 << 20)

    def end(self):
        self.write_cache = self.read_cache = None
        self.decoded_cache = self.scalar_cache = None

    @staticmethod
    def _remember(cache, key, value):
        if cache is not None:
            cache[key] = value
            cache.move_to_end(key)
            if len(cache) > 4096:
                cache.popitem(last=False)
        return value

    def _atom(self, kind, data, create):
        key = (kind, data)
        cache = self.write_cache if len(data) <= 1024 else None
        if cache is not None and key in cache:
            cache.move_to_end(key)
            return cache[key]
        # Nonunique index; collisions never imply equality.
        digest = atom_digest(data)
        for aid, existing in self.db.execute(
                "SELECT id,data FROM atom_pool WHERE kind=? AND digest=?", (kind, digest)):
            if data == existing:
                return self._remember(cache, key, aid)
        if not create:
            return None
        if not self.db.in_transaction:
            raise RuntimeError("atom allocation requires a write transaction")
        aid = self.db.execute("INSERT INTO atom_pool(kind,digest,data) VALUES (?,?,?)",
                              (kind, digest, data)).lastrowid
        return self._remember(cache, key, aid)

    def scalar(self, value, create):
        if type(value) not in (int, str):
            raise TypeError("unsupported scalar")
        cache = self.scalar_cache
        if cache is not None:
            found = cache.get(value)
            if found is not None:
                return found
        aid = self._scalar(value, create)
        if cache is not None and aid is not None:
            cache.put(value, aid)
        return aid

    def _scalar(self, value, create):
        if type(value) is int:
            return self._atom(0, str(value).encode("ascii"), create)
        if type(value) is not str:
            raise TypeError("unsupported scalar")
        # Match the original JSON tuple encoder's equality, including the
        # unusual case of an explicit surrogate pair vs its Unicode scalar.
        # A lone surrogate remains a distinct code point.
        if not value.isascii() and SURROGATE_PAIR.search(value):
            value = json.loads(json.dumps(value, ensure_ascii=True))
        spans = _structured(value)
        if not spans:
            return self._atom(1, _utf8(value), create)
        # A leaf is explicitly stored as raw text, not recursively parsed.
        # Every top-level scalar is encoded by the same deterministic rule.
        # If a leaf is itself a JSON container, a raw leaf and structured
        # top-level atom may coexist; that is a physical optimization limit.
        pos = 0
        data = bytearray()
        for start, end, leaf in spans:
            aid = self._atom(1, _utf8(leaf), create)
            if aid is None:
                return None
            literal = _utf8(value[pos:start])
            data.extend(varint(len(literal)))
            data.extend(literal)
            data.extend(varint(aid))
            pos = end
        literal = _utf8(value[pos:])
        data.extend(varint(len(literal)))
        data.extend(literal)
        data.append(0)
        return self._atom(2, bytes(data), create)

    def token(self, row, create):
        data = bytearray()
        for scalar in row:
            aid = self.scalar(scalar, create)
            if aid is None:
                return None
            data.extend(varint(aid))
        packed = bytes(data)
        found = self.db.execute("SELECT id FROM tuple_pool WHERE data=?", (packed,)).fetchone()
        if found is not None:
            return found[0]
        if not create:
            return None
        if not self.db.in_transaction:
            raise RuntimeError("tuple allocation requires a write transaction")
        return self.db.execute("INSERT INTO tuple_pool(data) VALUES (?)", (packed,)).lastrowid

    def _atoms(self, ids):
        ids = set(ids)
        result = {}
        cache = self.read_cache
        if cache is not None:
            for aid in ids:
                if aid in cache:
                    result[aid] = cache[aid]
                    cache.move_to_end(aid)
        missing = sorted(ids - result.keys())
        # Bound SQL variable count, even for large structured strings.
        for i in range(0, len(missing), 500):
            batch = missing[i:i+500]
            for aid, kind, raw in self.db.execute(
                    "SELECT id,kind,data FROM atom_pool WHERE id IN (" +
                    ",".join("?" for _ in batch) + ")", batch):
                result[aid] = (kind, raw)
                if len(raw) <= 1024:
                    self._remember(cache, aid, (kind, raw))
        if result.keys() != ids:
            raise RuntimeError("missing physical atom")
        return result

    def decode(self, data):
        return self._decode_batch((data,))[0]

    def decode_many(self, rows):
        # Bound intermediate memory while fetching the union of atom IDs
        # for a batch, rather than querying SQLite once for each tuple.
        iterator = iter(rows)
        while batch := tuple(islice(iterator, 128)):
            yield from self._decode_batch(batch)

    def _decode_batch(self, batch):
        cache = self.decoded_cache
        if cache is None:
            return self._decode_uncached(batch)
        result = {}
        missing = []
        for packed in dict.fromkeys(batch):
            found = cache.get(packed)
            if found is None:
                missing.append(packed)
            else:
                result[packed] = found
        for packed, row in zip(missing, self._decode_uncached(missing)):
            result[packed] = cache.put(packed, row)
        return [result[packed] for packed in batch]

    def _decode_uncached(self, batch):
        if not batch:
            return []
        tuples = tuple(tuple(handles(data)) for data in batch)
        atoms = self._atoms(aid for ids in tuples for aid in ids)
        skeletons = {aid: tuple(_skeleton_parts(raw)) for aid, (kind, raw) in atoms.items() if kind == 2}
        leaves = self._atoms(part for parts in skeletons.values() for part in parts if type(part) is int)
        decoded = {}
        for aid, (kind, raw) in atoms.items():
            if kind == 0:
                decoded[aid] = int(raw)
            elif kind == 1:
                decoded[aid] = _text(raw)
            elif kind == 2:
                chunks = []
                for part in skeletons[aid]:
                    if type(part) is bytes:
                        chunks.append(_text(part))
                    else:
                        leaf_kind, leaf = leaves[part]
                        if leaf_kind != 1:
                            raise ValueError("structured leaf must be raw text")
                        chunks.append(json.dumps(_text(leaf), ensure_ascii=True))
                decoded[aid] = "".join(chunks)
            else:
                raise ValueError("unknown physical atom kind")
        return [tuple(decoded[aid] for aid in ids) for ids in tuples]
