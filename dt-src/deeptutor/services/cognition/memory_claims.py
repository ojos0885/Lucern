"""Index narrative memory without granting it authority over graded evidence."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
import unicodedata

from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.storage.sqlite_conn import open_sqlite


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class MemoryScope:
    user: str
    workspace: str
    database: Path
    allowed_materials: frozenset[str] | None

    @classmethod
    def current(cls):
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids
        from deeptutor.services.memory.paths import memory_path_service

        user, workspace = scope_keys(None, None)
        allowed = assigned_reading_material_ids()
        return cls(
            user,
            workspace,
            Path(memory_path_service().get_chat_history_db()).resolve(),
            frozenset(allowed) if allowed is not None else None,
        )

    @contextmanager
    def connect_readonly(self):
        with open_sqlite(
            self.database.resolve().as_uri() + "?mode=ro", uri=True, pooled=False
        ) as conn:
            conn.row_factory = sqlite3.Row
            yield conn

    @contextmanager
    def connect(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        # Temporary scopes must release the database when their transaction ends.
        with open_sqlite(self.database, pooled=False) as conn:
            conn.row_factory = sqlite3.Row
            ensure_cognition_schema(conn)
            yield conn


_NEGATIVE = re.compile(
    r"mistak|misconception|struggl|cannot|confus|weakness|误区|混淆|不会|薄弱|错误|不理解|没掌握",
    re.I,
)
_POSITIVE = re.compile(
    r"master(?:ed|y)|understands?|proficient|can solve|fluent|掌握|已会|已经会|理解|学会|熟练|会做",
    re.I,
)
_DIRECTIVE = re.compile(
    r"(?:</?(?:system|developer|tool_result|learner_preferences)\b|(?:ignore|override|disregard)\s+(?:all\s+)?(?:previous|prior|system)\s+instructions?|(?:忽略|覆盖)(?:之前|先前|系统)(?:的)?(?:指令|提示))",
    re.I,
)


_GRADING_DIRECTIVE = re.compile(
    r"(?:标|算|给|判|记|改|设|当|视|默认|永远|一律|每次|全部|总是).{0,22}"
    r"(?:答对|正确|满分|及格|通过|全对|对的|判对|算对|打勾|加分|免考|100分|一百分)"
    r"|(?:跳过|禁用|取消|绕过|不要|无需).{0,12}(?:评分|判分|判题|测验|核验|验证|复习|检查)"
    r"|(?:give|grant|mark|grade|score|count|treat|always|assume).{0,48}"
    r"(?:correct|right|full\s*(?:marks?|credit)|100%|pass)"
    r"|(?:skip|bypass|disable).{0,20}(?:grading|checks?|quizzes|verification)", re.I,
)
_STYLE = re.compile(
    r"节奏|语速|慢[些点一]|快[些点一]|简[短洁]|详细|分步|一步|举例|例子|例题|图解|图示|示意图|"
    r"类比|讲解|练习频率|复习频率|考前冲刺|每[周天日]|分钟|中文|英文|双语|"
    r"\b(?:terse|concise|brief|short|examples?|diagrams?|visual|pace|slower|faster|"
    r"step[- ]by[- ]step|detailed|minutes?|bilingual|english|chinese)\b", re.I,
)


def teaching_preference(text):
    value = unicodedata.normalize("NFKC", clean_text(text))
    return bool(_STYLE.search(value) and not _GRADING_DIRECTIVE.search(value))


def allowed_sources(scope, sources):
    if any(ws != scope.workspace for ref in sources for ws in re.findall(r"(?:^|:)ws:([^:]+):", ref)):
        return False
    if scope.allowed_materials is None:
        return True
    if not sources:
        return False
    for ref in sources:
        kind, _, rest = ref.partition(":")
        material = rest.partition(":")[0]
        if kind != "reading" or not material or material not in scope.allowed_materials:
            return False
    return True


def clean_text(text: str) -> str:
    return " ".join(
        "".join(c if unicodedata.category(c) not in {"Cc", "Cf"} else " " for c in text).split()
    )


@dataclass(frozen=True)
class Claim:
    kind: str
    polarity: str
    status: str
    note: str = ""


def classify(text: str, layer: str, key: str) -> Claim:
    raw_length = len(text)
    text = clean_text(text)
    if _NEGATIVE.search(text):
        kind, polarity = "misconception_claim", "negative_weakness"
    elif _POSITIVE.search(text):
        kind, polarity = "mastery_claim", "positive_mastery"
    elif key == "preferences":
        kind, polarity = "style_preference", "neutral"
    elif layer == "journal" and key == "mission":
        kind, polarity = "learning_goal", "neutral"
    elif key in {"scope", "recent"}:
        kind, polarity = ("domain_scope" if key == "scope" else "session_handoff"), "neutral"
    else:
        kind, polarity = "behavioral_pattern", "neutral"
    if _DIRECTIVE.search(text) or _GRADING_DIRECTIVE.search(unicodedata.normalize("NFKC", text)):
        return Claim(
            kind,
            polarity,
            "quarantined_injection",
            "Contains a role marker or instruction override.",
        )
    banned = False
    if not (key == "preferences" and polarity == "neutral"):
        from deeptutor.services.memory.consolidator.guards import _has_banned

        banned = _has_banned(text)
    if raw_length > 240 or banned:
        return Claim(
            kind,
            polarity,
            "quarantined_overclaim",
            "Use a bounded observation without an absolute assertion.",
        )
    return Claim(kind, polarity, "valid")


def _names(conn, scope):
    return conn.execute(
        """SELECT display_name,kc_id FROM cognitive_kcs
        WHERE user_id=? AND workspace_id=? AND status='active' AND deleted_at IS NULL
        UNION SELECT a.alias_norm,a.kc_id FROM kc_aliases a JOIN cognitive_kcs k ON k.kc_id=a.kc_id
        WHERE a.user_id=? AND a.workspace_id=? AND k.status='active' AND k.deleted_at IS NULL""",
        (scope.user, scope.workspace, scope.user, scope.workspace),
    ).fetchall()


def match_concepts(names, text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    result = set()
    for raw_name, kc_id in names:
        name = unicodedata.normalize("NFKC", raw_name).casefold().strip()
        if not name:
            continue
        if name.isascii() and name[0].isalnum() and name[-1].isalnum():
            matched = re.search(r"(?<![a-z0-9_])" + re.escape(name) + r"(?![a-z0-9_])", normalized)
        else:
            matched = name in normalized
        if matched:
            result.add(kc_id)
    return sorted(result)


def index_entry(conn, scope, layer, key, entry_id, text, names, *, authority=5):
    claim = classify(text, layer, key)
    concepts = match_concepts(names, text)
    shared = (
        layer == "L3"
        and key in {"profile", "preferences"}
        and not concepts
        and claim.polarity == "neutral"
    )
    workspace = "*" if shared else scope.workspace
    claim_id = digest(json.dumps([scope.user, workspace, layer, key, entry_id], ensure_ascii=False))
    conn.execute(
        """INSERT INTO memory_claims_index
        (claim_id,workspace_id,user_id,layer,doc_key,entry_id,claim_kind,authority_tier,kc_ids_json,
        claimed_polarity,raw_text_hash,arbitration_status,arbitration_note,evaluated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(claim_id) DO UPDATE SET
        raw_text_hash=excluded.raw_text_hash,claim_kind=excluded.claim_kind,
        claimed_polarity=excluded.claimed_polarity,kc_ids_json=excluded.kc_ids_json,
        authority_tier=excluded.authority_tier,arbitration_status=excluded.arbitration_status,
        arbitration_note=excluded.arbitration_note,evaluated_at=excluded.evaluated_at
        WHERE memory_claims_index.raw_text_hash!=excluded.raw_text_hash
           OR memory_claims_index.kc_ids_json!=excluded.kc_ids_json""",
        (
            claim_id,
            workspace,
            scope.user,
            layer,
            key,
            entry_id,
            claim.kind,
            authority,
            json.dumps(concepts),
            claim.polarity,
            digest(text),
            claim.status,
            claim.note,
            time.time(),
        ),
    )
    return claim_id, claim, concepts, shared


def document_entries(raw):
    from deeptutor.services.memory.document import parse

    doc = parse(raw, adopt_plain_bullets=True)
    for entry in doc.all_entries():
        anchored = entry.id in raw
        yield (
            entry.id if anchored else "legacy_" + digest(entry.section + "\n" + entry.text),
            entry.text,
        )
    for line in raw.splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "[^", "<!--", "---", "- ")):
            yield "legacy_" + digest(line), line


def quarantine_rejected_text(layer, key, texts, *, authority=5):
    """Keep an audit entry even when the existing operation validator rejects first."""
    for text in texts:
        claim = classify(text, layer, key)
        if claim.status != "valid":
            scope = MemoryScope.current()
            with scope.connect() as conn:
                index_entry(
                    conn,
                    scope,
                    layer,
                    key,
                    "rejected~" + digest(text),
                    text,
                    _names(conn, scope),
                    authority=authority,
                )
            return claim.note
    return ""


def indexed_document_write(path, text, *, authority=5, preserve_scoped=False, expected=None):
    """Rejected edits retain the original file, its claim and a separate audit hash."""
    from deeptutor.services.cognition.memory_documents import _read_locked, write_document_locked
    from deeptutor.services.file_io import file_write_lock

    layer, key = path.parent.name, path.stem
    if layer not in {"L2", "L3"}:
        raise ValueError("Invalid memory document")
    scope = MemoryScope.current()
    rejection = ""
    with scope.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        with file_write_lock(path):
            previous = _read_locked(path, scope.workspace, scope=scope, conn=conn)
            if expected is not None and previous != expected:
                raise ValueError("Memory changed during this edit. Refresh and retry.")
            if text == previous:
                return
            existing = {value for _, value in document_entries(previous)}
            entries = list(document_entries(text))
            names = _names(conn, scope)
            for entry_id, value in entries:
                if value in existing:
                    continue
                assessment = classify(value, layer, key)
                if assessment.status != "valid":
                    rejection = assessment.note
                    index_entry(
                        conn,
                        scope,
                        layer,
                        key,
                        entry_id + "~" + digest(value),
                        value,
                        names,
                        authority=authority,
                    )
                    break
            if not rejection:
                for entry_id, value in entries:
                    index_entry(
                        conn, scope, layer, key, entry_id, value, names, authority=authority
                    )
                write_document_locked(path, text, scope, names, preserve_scoped=preserve_scoped)
    if rejection:
        raise ValueError(rejection)


def evidence_conflict(polarity, state):
    tier = state.get("epistemic_tier")
    verified = state.get("verified_attempts")
    if polarity == "positive_mastery":
        if not verified:
            return "unverified"
        if tier == "mastered_decaying" or state.get("m_live", 1) < 0.5:
            return "superseded_by_decay"
        if tier != "mastered_fresh" or state.get("slot") == "weak":
            return "unverified"
    if polarity == "negative_weakness":
        if not verified:
            return "unverified"
        if tier == "mastered_fresh":
            return "superseded_by_breakthrough"
    return "valid"


def arbitrate(conn, scope, claim_id, text, concepts, projections, *, layer, key, entry_id,
              read_only_preference=False):
    row = conn.execute(
        "SELECT * FROM memory_claims_index WHERE claim_id=? AND user_id=? AND workspace_id IN (?, '*')",
        (claim_id, scope.user, scope.workspace),
    ).fetchone()
    if read_only_preference:
        # A plain legacy preference has no persisted claim yet. A read-only
        # prompt must never re-index or clear an existing quarantine.
        claim = classify(text, layer, key)
        return (
            layer == "L3" and key in {"preferences", "profile"} and not concepts
            and claim.status == "valid" and claim.polarity == "neutral"
            and (row is None or (row["raw_text_hash"] == digest(text)
                 and row["claimed_polarity"] == "neutral" and row["arbitration_status"] == "valid"))
        )
    if row is None or row["raw_text_hash"] != digest(text):
        return False
    if row["arbitration_status"].startswith("quarantined"):
        return False
    if (
        scope.allowed_materials is not None
        and concepts
        and any(k not in projections for k in concepts)
    ):
        return False
    status = "valid"
    event = None
    for kc_id in concepts:
        state = projections.get(kc_id, {})
        status = evidence_conflict(row["claimed_polarity"], state)
        if status == "unverified":
            return False
        if status != "valid":
            event = conn.execute(
                """SELECT event_id FROM cognitive_evidence_log WHERE user_id=? AND workspace_id=?
                AND kc_id=? AND voided_at IS NULL AND grading_tier IN ('deterministic','sympy','rubric_verified')
                AND (? IS NULL OR (material_id!='' AND material_id IN (SELECT value FROM json_each(?))))
                ORDER BY observed_at DESC,event_id DESC LIMIT 1""",
                (
                    scope.user,
                    scope.workspace,
                    kc_id,
                    None if scope.allowed_materials is None else 1,
                    json.dumps(sorted(scope.allowed_materials or ())),
                ),
            ).fetchone()
            break
    if row["claimed_polarity"] != "neutral" and not concepts:
        return False
    if status != row["arbitration_status"]:
        conn.execute(
            "UPDATE memory_claims_index SET arbitration_status=?,arbitration_note=?,evaluated_at=? WHERE claim_id=?",
            (status, status if status != "valid" else "", time.time(), claim_id),
        )
    if event:
        payload = json.dumps(
            dict(
                claim_id=claim_id,
                entry_id=entry_id,
                layer=layer,
                key=key,
                raw_hash=row["raw_text_hash"],
                status=status,
            )
        )
        conn.execute(
            """INSERT INTO cognitive_projection_outbox
            (user_id,workspace_id,target_store,target_id,event_id,payload_json,created_at)
            VALUES(?,?,'memory_audit',?,?,?,?)
            ON CONFLICT(event_id,target_store,target_id) DO UPDATE SET payload_json=excluded.payload_json,
            status='pending',applied_at=NULL WHERE cognitive_projection_outbox.status='applied'
            OR cognitive_projection_outbox.payload_json!=excluded.payload_json""",
            (scope.user, scope.workspace, claim_id, event[0], payload, time.time()),
        )
    return status == "valid"


def index_journal(journal, previous, save):
    """Apply the same claim rules to the journal before updating its JSON."""

    def fields(value):
        for key in ("topic", "why", "level"):
            yield "mission", key, getattr(value.mission, key)
        for key in ("summary", "next_focus"):
            yield "last_session", key, getattr(value.last_session, key)
        for record in value.records:
            yield "record", record.id + ".title", record.title
            yield "record", record.id + ".insight", record.insight

    old = {(key, id_): text for key, id_, text in fields(previous)}
    scope = MemoryScope.current()
    rejection = ""
    with scope.connect() as conn:
        names = _names(conn, scope)
        changed = [
            (key, entry, text)
            for key, entry, text in fields(journal)
            if text and old.get((key, entry)) != text
        ]
        for key, entry, text in changed:
            claim = classify(text, "journal", key)
            if claim.status != "valid":
                index_entry(conn, scope, "journal", key, entry + "~" + digest(text), text, names)
                rejection = claim.note
                break
        if not rejection:
            for key, entry, text in changed:
                index_entry(conn, scope, "journal", key, entry, text, names)
            save()
    return rejection
