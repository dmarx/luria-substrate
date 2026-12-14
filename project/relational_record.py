"""Deliberately small, independent read-side replay experiment.

Accept a trusted, previously validated native journal. Reuse its envelope/hash
reader, not its Record, Transaction, tuple kernel or maintained operators.
No claim of general authoring validation or interchangeable production backend.
FancyDoc owns attributed sequence operations; ordinary SQL owns persistence.
"""
from dataclasses import dataclass
import json
import sqlite3
from uuid import UUID

import fancydoc as fd
from luria_substrate.journal import entries

FANCYDOC_SOURCE = "bf38871ba6cbe5fa833b94ebb4416b72812db3f8"

SCHEMA = """
CREATE TABLE tx (
    number INTEGER PRIMARY KEY, actor TEXT NOT NULL, reason TEXT NOT NULL,
    recorded_at TEXT
);
CREATE TABLE object (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE revision (
    id TEXT NOT NULL REFERENCES object(id),
    number INTEGER NOT NULL CHECK(number > 0),
    commit_no INTEGER NOT NULL REFERENCES tx(number),
    code TEXT, type_id TEXT, standing TEXT, withdrawn INTEGER NOT NULL,
    source TEXT, predicate TEXT, target TEXT,
    rest TEXT NOT NULL,
    PRIMARY KEY(id,number)
) WITHOUT ROWID;
CREATE TABLE head (
    id TEXT PRIMARY KEY, number INTEGER NOT NULL,
    FOREIGN KEY(id,number) REFERENCES revision(id,number)
) WITHOUT ROWID;
CREATE TABLE event (
    commit_no INTEGER NOT NULL REFERENCES tx(number),
    id TEXT NOT NULL, operation TEXT NOT NULL, before_no INTEGER NOT NULL,
    after_no INTEGER NOT NULL,
    PRIMARY KEY(commit_no,id), FOREIGN KEY(id,after_no) REFERENCES revision(id,number)
) WITHOUT ROWID;
CREATE TABLE fragment (
    id TEXT PRIMARY KEY REFERENCES object(id), text TEXT NOT NULL,
    authors TEXT NOT NULL, source TEXT
) WITHOUT ROWID;
CREATE TABLE placement (
    composition TEXT NOT NULL REFERENCES object(id),
    id TEXT NOT NULL,
    fragment TEXT NOT NULL REFERENCES fragment(id),
    start INTEGER NOT NULL CHECK(start >= 0),
    end INTEGER NOT NULL CHECK(end > start),
    PRIMARY KEY(composition,id)
) WITHOUT ROWID;
CREATE TABLE membership (
    composition TEXT NOT NULL, revision INTEGER NOT NULL,
    ordinal INTEGER NOT NULL, placement TEXT NOT NULL,
    PRIMARY KEY(composition,revision,ordinal),
    UNIQUE(composition,revision,placement),
    FOREIGN KEY(composition,revision) REFERENCES revision(id,number),
    FOREIGN KEY(composition,placement) REFERENCES placement(composition,id)
) WITHOUT ROWID;
CREATE INDEX revision_code ON revision(code,id,number);
CREATE INDEX revision_type ON revision(type_id,standing,withdrawn,id,number);
CREATE INDEX revision_outgoing ON revision(source,predicate,target,withdrawn,id,number);
CREATE INDEX revision_incoming ON revision(target,predicate,source,withdrawn,id,number);
CREATE INDEX revision_at ON revision(id,commit_no DESC);
CREATE VIEW current_revision AS
    SELECT r.*,o.kind FROM head h JOIN revision r
    ON r.id=h.id AND r.number=h.number JOIN object o ON o.id=r.id;
CREATE VIEW assertion AS
    SELECT source,predicate,target,id FROM current_revision
    WHERE kind='relation' AND withdrawn=0;
CREATE VIEW edge AS SELECT DISTINCT source,predicate,target FROM assertion;
"""

class ReplayError(ValueError):
    pass


def encode(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False)


def uid(value):
    if type(value) is not str or str(UUID(value)) != value:
        raise ReplayError("expected canonical UUID")
    return value


@dataclass(frozen=True)
class Revision:
    id: str
    kind: str
    number: int
    commit: int
    data: dict


class RelationalRecord:
    """Trusted replay materialization with exact history and on-demand SQL reads."""
    def __init__(self, path=":memory:"):
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        # This experimental schema is not a supported durable format upgrade.
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='tx'").fetchone():
            self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self,*exc):
        self.close()

    @property
    def head(self):
        return self.db.execute("SELECT coalesce(max(number),0) FROM tx").fetchone()[0]

    def identities(self):
        return frozenset(tuple(r) for r in self.db.execute("SELECT id,kind FROM object"))

    def _pieces(self, oid, number):
        return [list(r) for r in self.db.execute("""
            SELECT p.id,p.fragment,p.start,p.end FROM membership m JOIN placement p
            ON p.composition=m.composition AND p.id=m.placement
            WHERE m.composition=? AND m.revision=? ORDER BY m.ordinal
            """,(oid,number))]

    def _decode(self,row):
        if row is None:
            return None
        d=json.loads(row["rest"])
        d.update(code=row["code"],type_id=row["type_id"],standing=row["standing"],
                 withdrawn=bool(row["withdrawn"]),
                 relation=[row["source"],row["predicate"],row["target"]]
                 if row["kind"]=="relation" else None)
        if row["kind"]=="fragment":
            f=self.fragment(UUID(row["id"]))
            d["text"]={"content":f.text,"authors":list(f.authors),"source":f.source}
        elif row["kind"]=="composition":
            d["text"]={"pieces":self._pieces(row["id"],row["number"])}
        return Revision(row["id"],row["kind"],row["number"],row["commit_no"],d)

    def get(self,oid):
        return self._decode(self.db.execute(
            "SELECT * FROM current_revision WHERE id=?",(uid(oid),)).fetchone())

    def history(self,oid):
        rows=self.db.execute("""
            SELECT r.*,o.kind FROM revision r JOIN object o ON o.id=r.id
            WHERE r.id=? ORDER BY r.number
            """,(uid(oid),)).fetchall()
        return tuple(self._decode(row) for row in rows)

    def at(self,oid,commit):
        if type(commit) is not int or not 0<=commit<=self.head:
            raise ReplayError("unknown commit")
        return self._decode(self.db.execute("""
            SELECT r.*,o.kind FROM revision r JOIN object o ON o.id=r.id
            WHERE r.id=? AND r.commit_no<=? ORDER BY r.commit_no DESC LIMIT 1
            """,(uid(oid),commit)).fetchone())

    def resolve(self,code):
        row=self.db.execute("SELECT id FROM current_revision WHERE code=?",(code,)).fetchone()
        return None if row is None else row[0]

    def fragment(self,id):
        row=self.db.execute("SELECT text,authors,source FROM fragment WHERE id=?",(str(id),)).fetchone()
        if row is None:
            raise fd.UnavailableMaterial(str(id))
        return fd.Fragment(id,row[0],tuple(json.loads(row[1])),row[2])

    def composition(self,address):
        oid=str(address.composition)
        if not self.db.execute("""
            SELECT 1 FROM revision r JOIN object o ON o.id=r.id
            WHERE r.id=? AND r.number=? AND o.kind='composition'
            """,(oid,address.revision)).fetchone():
            raise fd.UnavailableMaterial(str(address))
        return fd.CompositionRevision(address,tuple(
            fd.Placement(UUID(p),fd.MaterialRange(UUID(f),fd.Interval(a,b)))
            for p,f,a,b in self._pieces(oid,address.revision)))

    def material(self,oid,revision=None):
        if revision is None:
            value=self.get(oid)
            if value is None:
                raise fd.UnavailableMaterial(oid)
            revision=value.number
            kind=value.kind
        else:
            row=self.db.execute("""
                SELECT o.kind FROM revision r JOIN object o ON o.id=r.id
                WHERE r.id=? AND r.number=?
                """,(uid(oid),revision)).fetchone()
            if row is None:
                raise fd.UnavailableMaterial(oid)
            kind=row[0]
        if kind=="fragment":
            address=fd.FragmentAddress(UUID(oid))
        elif kind=="composition":
            address=fd.CompositionAddress(UUID(oid),revision)
        else:
            raise fd.MaterialError("expected text material")
        return fd.resolve(address,self)

    def projection(self,name):
        sql={
            "public_code":"SELECT code,id FROM current_revision WHERE code IS NOT NULL",
            "classification":"SELECT type_id,id FROM current_revision WHERE withdrawn=0 AND type_id IS NOT NULL",
            "standing":"SELECT standing,id FROM current_revision WHERE withdrawn=0 AND standing IS NOT NULL",
            "asserted_relation":"SELECT source,predicate,target,id FROM assertion",
            "asserted_edge":"SELECT source,predicate,target FROM edge",
            "ontology_live":"SELECT id,kind FROM current_revision WHERE withdrawn=0",
        }
        if name=="property" or name=="successor":
            result=set()
            for row in self.db.execute("SELECT id,withdrawn,rest FROM current_revision"):
                d=json.loads(row["rest"])
                if name=="property" and not row["withdrawn"]:
                    result.update((row["id"],f,encode(v)) for f,v in d["properties"].items())
                if name=="successor":
                    result.update((row["id"],s) for s in d["successors"])
            return frozenset(result)
        return frozenset(tuple(r) for r in self.db.execute(sql[name]))

    def members(self,type_id,standing=None):
        return tuple(r[0] for r in self.db.execute("""
            SELECT id FROM current_revision WHERE withdrawn=0 AND type_id=?
            AND (? IS NULL OR standing=?) ORDER BY code IS NULL,code,id
            """,(type_id,standing,standing)))

    def evidence_gaps(self,root,depends,evidence):
        """Declared bounded workload: live reachable nodes without live direct evidence."""
        return tuple(tuple(r) for r in self.db.execute("""
            WITH RECURSIVE reach(id) AS (
                SELECT id FROM current_revision WHERE id=? AND withdrawn=0
                UNION
                SELECT e.target FROM reach q JOIN edge e ON e.source=q.id
                JOIN current_revision t ON t.id=e.target AND t.withdrawn=0
                WHERE e.predicate=?
            )
            SELECT t.id,t.number FROM reach q JOIN current_revision t ON t.id=q.id
            WHERE q.id<>? AND NOT EXISTS (
                SELECT 1 FROM edge e JOIN current_revision w ON w.id=e.target
                WHERE e.source=q.id AND e.predicate=? AND w.withdrawn=0
            ) ORDER BY t.id
            """,(root,depends,root,evidence)))

    def _candidate(self,command,commit):
        if type(command) is not dict or set(command)!={"id","operation","kind","data"}:
            raise ReplayError("invalid command envelope")
        oid,op,kind,changes=(command[k] for k in ("id","operation","kind","data"))
        uid(oid)
        if type(changes) is not dict:
            raise ReplayError("invalid command data")
        old=self.get(oid)
        if op=="create":
            if old is not None or type(kind) is not str or changes.get("withdrawn") is not False:
                raise ReplayError("invalid create")
            d=dict(changes)
            number=1
        else:
            if old is None or kind is not None:
                raise ReplayError("invalid non-create")
            kind,number,d=old.kind,old.number+1,dict(old.data)
            if old.kind=="fragment":
                raise ReplayError("immutable fragment")
            if op=="restore":
                if not d["withdrawn"] or changes:
                    raise ReplayError("invalid restore")
                d.update(withdrawn=False,successors=[])
            elif d["withdrawn"]:
                raise ReplayError("withdrawn object")
            elif op=="revise":
                if not changes or not changes.keys()<={"code","type_id","standing","properties","relation","text","ontology","realization"}:
                    raise ReplayError("invalid revise")
                d.update(changes)
            elif op in ("withdraw","supersede"):
                if op=="withdraw" and changes not in ({},{"release_code":True}):
                    raise ReplayError("invalid withdraw")
                if op=="supersede" and (set(changes)!={"successors"} or type(changes["successors"]) is not list):
                    raise ReplayError("invalid supersede")
                d.update(withdrawn=True,successors=changes.get("successors",[]))
                if op=="withdraw" and changes.get("release_code"):
                    d["code"]=None
            else:
                raise ReplayError("unsupported operation")
            if encode(d)==encode(old.data):
                raise ReplayError("no change")
        return Revision(oid,kind,number,commit,d),op,old.number if old else 0

    def _insert(self,rev):
        d=dict(rev.data)
        oid,kind,num=rev.id,rev.kind,rev.number
        rel=d.pop("relation")
        if kind=="relation":
            if type(rel) is not list or len(rel)!=3:
                raise ReplayError("invalid relation")
            for value in rel:
                uid(value)
        elif rel is not None:
            raise ReplayError("relation payload on nonrelation")
        payload=d.pop("text") if kind in ("fragment","composition") else None
        code,typ,standing,withdrawn=(d.pop(k) for k in ("code","type_id","standing","withdrawn"))
        self.db.execute("INSERT INTO revision VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (oid,num,rev.commit,code,typ,standing,int(withdrawn),
                         *(rel or (None,None,None)),encode(d)))
        if kind=="fragment":
            f=fd.Fragment(UUID(oid),payload["content"],tuple(payload["authors"]),payload["source"])
            self.db.execute("INSERT INTO fragment VALUES (?,?,?,?)",
                            (oid,f.text,encode(list(f.authors)),f.source))
        if kind=="composition":
            for ordinal,p in enumerate(payload["pieces"]):
                pid,fid,a,b=p
                pvalue=fd.Placement(UUID(pid),fd.MaterialRange(UUID(fid),fd.Interval(a,b)))
                if b>len(self.fragment(pvalue.material.fragment).text):
                    raise ReplayError("placement outside fragment")
                previous=self.db.execute("""
                    SELECT fragment,start,end FROM placement WHERE composition=? AND id=?
                    """,(oid,pid)).fetchone()
                if previous is not None and tuple(previous)!=(fid,a,b):
                    raise ReplayError("retained occurrence changed")
                self.db.execute("INSERT INTO placement VALUES (?,?,?,?,?) ON CONFLICT(composition,id) DO NOTHING",
                                (oid,pid,fid,a,b))
                self.db.execute("INSERT INTO membership VALUES (?,?,?,?)",(oid,num,ordinal,pid))
        self.db.execute("""
            INSERT INTO head VALUES (?,?) ON CONFLICT(id) DO UPDATE SET number=excluded.number
            """,(oid,num))

    def apply_entry(self,data,*,validate=None):
        """Atomic replay of one trusted entry, not a general authoring API."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            parent=self.head
            if data["expected_head"]!=parent or not data["commands"]:
                raise ReplayError("stale or empty entry")
            commit=parent+1
            candidates=[self._candidate(c,commit) for c in data["commands"]]
            if len({r.id for r,_,_ in candidates})!=len(candidates):
                raise ReplayError("duplicate command identity")
            self.db.execute("INSERT INTO tx VALUES (?,?,?,?)",
                            (commit,data["actor"],data["reason"],data.get("recorded_at")))
            for r,op,before in candidates:
                if op=="create":
                    self.db.execute("INSERT INTO object VALUES (?,?)",(r.id,r.kind))
            # All new fragment payloads before compositions, regardless of
            # command order. All changes still commit or roll back together.
            for r,op,before in sorted(candidates,key=lambda x:x[0].kind!="fragment"):
                self._insert(r)
                self.db.execute("INSERT INTO event VALUES (?,?,?,?,?)",
                                (commit,r.id,op,before,r.number))
            if self.db.execute("""
                SELECT code FROM current_revision WHERE code IS NOT NULL
                GROUP BY code HAVING count(*)>1 LIMIT 1
                """).fetchone():
                raise ReplayError("duplicate current code")
            if validate is not None:
                validate(self)
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        return commit

    def replay(self,directory):
        if self.head:
            raise ReplayError("replay requires empty destination")
        for entry in entries(directory):
            self.apply_entry(entry.data)
        return self.head
