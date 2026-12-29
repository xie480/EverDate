"""本地日期规则、私有状态与跨工具协议。"""

import json
import sqlite3
from contextlib import contextmanager, closing
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from hashlib import sha256

from lunar_python import Lunar, LunarYear

from . import vault
from .vault import private

PROFILE = "relationship_profile_v1"
OCCASION = "relationship_occasion_v1"
PERSON = {"id", "display_name", "relationship", "interests", "preferences", "taboos"}
LISTS = {"interests", "preferences", "taboos"}
SHARED = {
    "schema",
    "person_id",
    "occasion_id",
    "title",
    "date",
    "timezone",
    "occasion_type",
    "preparation_status",
}
LEADS = [30, 7, 3, 1, 0]
MILESTONES = [100, 520, 1000]
FIRST, LAST = 1901, 2099
MAX_SPAN = 366 * 5


def require(condition, message="字段或类型无效"):
    """条件不满足时抛出带说明的 ValueError。"""
    if not condition:
        raise ValueError("EverDate " + message)


def string(value):
    """校验非空文本并原样返回，保留稳定标识。"""
    require(
        isinstance(value, str) and value.strip() and all(c.isprintable() for c in value)
    )
    return value


def day(value):
    """将严格 ISO 日期转为受支持的公历日。"""
    parsed = date.fromisoformat(string(value))
    require(
        parsed.isoformat() == value and FIRST <= parsed.year <= LAST,
        "日期须为 1901–2099 的 YYYY-MM-DD",
    )
    return parsed


def unique(pairs):
    """将 JSON 键值对转为对象，拒绝歧义重复键。"""
    obj = dict(pairs)
    require(len(obj) == len(pairs), "重复 JSON 键")
    return obj


def read(path):
    """从明确指定的私有文件读取 UTF-8 JSON 对象。"""
    p = private(path)
    require(p.is_file() and p.stat().st_size <= 1024 * 1024, "文件不存在或超过 1 MiB")
    obj = json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=unique)
    require(type(obj) is dict)
    return obj


@contextmanager
def database(path):
    """在单写事务中提供私有状态，调用异常时回滚。"""
    p = private(path)
    key = vault.external_key(p)
    with vault.exclusive(p), closing(sqlite3.connect(":memory:")) as db:
        db.execute("PRAGMA temp_store=MEMORY")
        before = None
        if p.exists():
            db.deserialize(vault.unseal(p.read_bytes(), vault.DATABASE, key))
            row = db.execute("SELECT body FROM state WHERE id=1").fetchone()
            require(row, "数据库缺失状态记录")
            before = row[0]
            state = json.loads(before)
        else:
            db.execute("CREATE TABLE state(id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
            state = dict(
                events={},
                profiles={},
                occasions={},
                prepared={},
                sent={},
                overrides={},
                google={},
            )
        yield state
        body = json.dumps(state, ensure_ascii=False)
        if body != before:
            with db:
                db.execute("INSERT OR REPLACE INTO state VALUES(1,?)", (body,))
            vault.replace(p, vault.seal(db.serialize(), vault.DATABASE, key))


def validate(doc):
    """验证两种交接协议，返回私有集合名和主键。"""
    if doc.get("schema") == PROFILE:
        require(set(doc) == {"schema", "person"})
        p = doc["person"]
        require(type(p) is dict and set(p) == PERSON)
        for field in PERSON - LISTS:
            string(p[field])
        for field in LISTS:
            require(type(p[field]) is list)
            for item in p[field]:
                string(item)
        return "profiles", p["id"]
    require(doc.get("schema") == OCCASION and set(doc) == SHARED)
    for value in doc.values():
        string(value)
    day(doc["date"])
    ZoneInfo(doc["timezone"])
    return "occasions", doc["occasion_id"]


def digest(obj):
    """产生与字段顺序无关的稳定摘要。"""
    return sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def receive(state, doc, source, replace=None):
    """保存明确确认的文档，冲突时要求旧版本摘要。"""
    table, key = validate(doc)
    old = state[table].get(key)
    if old and old["doc"] == doc:
        return "unchanged"
    if old:
        require(replace == digest(old["doc"]), "冲突，先核对已有文档及其 digest")
    else:
        require(not replace, "旧记录不存在")
    state[table][key] = dict(doc=doc, source=string(source), confirmed=True)
    return "updated" if old else "created"


def solar(event, year):
    """将指定年纪念日换算为公历，无对应农历日时跳过。"""
    _, month, d = map(int, event["date"].split("-"))
    if event["calendar"] == "lunar":
        month = -month if event["leap"] else month
        m = LunarYear.fromYear(year).getMonth(month)
        if not m or d > m.getDayCount():
            return None
        return date.fromisoformat(Lunar.fromYmd(year, month, d).getSolar().toYmd())
    if (month, d) == (2, 29):
        return date(year, 3, 1) - timedelta(days=1)
    return date(year, month, d)


def save(state, raw, revision=None):
    """新增或按版本修改事件，日期规则改变后隔离旧提醒。"""
    required = {"id", "title", "date", "timezone", "type"}
    defaults = dict(
        calendar="solar",
        leap=False,
        repeat="yearly",
        importance="normal",
        leads=LEADS,
        milestones=False,
    )
    require(required <= raw.keys() <= required | defaults.keys())
    e = defaults | raw
    for field in required:
        string(e[field])
    ZoneInfo(e["timezone"])
    require(e["calendar"] in ("solar", "lunar") and e["repeat"] in ("yearly", "once"))
    require(e["importance"] in ("high", "normal", "low"))
    require(type(e["leap"]) is bool and type(e["milestones"]) is bool)
    require(not e["leap"] or e["calendar"] == "lunar")
    require(
        type(e["leads"]) is list
        and all(type(n) is int and 0 <= n <= 365 for n in e["leads"])
    )
    require(len(set(e["leads"])) == len(e["leads"]))
    y, m, d = map(int, e["date"].split("-"))
    require(
        e["date"] == f"{y:04}-{m:02}-{d:02}"
        and FIRST <= y <= LAST
        and 1 <= m <= 12
        and 1 <= d <= 31
    )
    if e["calendar"] == "solar":
        day(e["date"])
    start = solar(e, y)
    require(start and start.year <= LAST, "无此农历日期或超出范围")
    old = state["events"].get(e["id"])
    require(
        (not old and revision is None) or (old and old["revision"] == revision),
        "事件冲突，请核对 revision",
    )
    e.update(revision=(revision or 0) + 1, cancelled=False, origin=start.isoformat())
    fields = ("date", "calendar", "leap", "timezone", "repeat")
    e["generation"] = (
        e["revision"]
        if not old or old["cancelled"] or any(e[k] != old[k] for k in fields)
        else old["generation"]
    )
    state["events"][e["id"]] = e
    return e


def occurrences(state, begin, end):
    """按闭区间展开实例，保留跨查询窗口移入的远程例外。"""
    require(0 <= (end - begin).days <= MAX_SPAN, "单次查询至多五年")
    result = []
    for e in state["events"].values():
        if e["cancelled"]:
            continue
        first = int(e["date"][:4])
        years = set(range(max(first, begin.year - 1), end.year + 1))
        years.update(
            o["year"] for o in state["overrides"].values() if o["id"] == e["id"]
        )
        dates = {}
        for y in sorted(years):
            if y < first or (e["repeat"] == "once" and y != first):
                continue
            when = solar(e, y)
            if when:
                dates[when] = (y, f"{y - first}周年" if y > first else "")
        if e["milestones"]:
            for n in MILESTONES:
                when = day(e["origin"]) + timedelta(days=n - 1)
                dates[when] = (when.year, f"第{n}天")
        for when, (year, label) in dates.items():
            key = digest([e["id"], e["generation"], str(when)])
            override = state["overrides"].get(key, {})
            if override.get("cancelled"):
                continue
            actual = day(override["date"]) if override else when
            if begin <= actual <= end:
                title = override.get(
                    "title", e["title"] + (" · " + label if label else "")
                )
                result.append(
                    dict(
                        id=e["id"],
                        key=key,
                        year=year,
                        title=title,
                        date=str(actual),
                        timezone=e["timezone"],
                        type=e["type"],
                        importance=e["importance"],
                        prepared=state["prepared"].get(key) == str(actual),
                    )
                )
    return sorted(result, key=lambda item: (item["date"], item["id"]))


def instance(state, key, when):
    """按实例键与当前日期查找，拒绝过期操作。"""
    for row in occurrences(state, day(when), day(when)):
        if row["key"] == key:
            return row
    raise ValueError("EverDate 实例不存在或已改期")


def reminders(state, instant, claim):
    """按各事件当地日期查询或原子领取到期提醒。"""
    require(instant.tzinfo is not None, "时间必须带偏移量")
    result = []
    zones = {e["timezone"] for e in state["events"].values() if not e["cancelled"]}
    for zone in sorted(zones):
        today = instant.astimezone(ZoneInfo(zone)).date()
        day(str(today))
        for row in occurrences(
            state, today, min(date(LAST, 12, 31), today + timedelta(days=365))
        ):
            if row["timezone"] != zone or row["prepared"]:
                continue
            lead = (day(row["date"]) - today).days
            token = digest([row["key"], row["date"], lead])
            if (
                lead in state["events"][row["id"]]["leads"]
                and token not in state["sent"]
            ):
                result.append(row | dict(lead=lead, delivery_id=token))
                if claim:
                    state["sent"][token] = instant.isoformat()
    return result
