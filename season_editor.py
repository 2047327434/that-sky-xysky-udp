"""Season schedule editor.

Parses and rewrites XYSky event YAML documents (season.yaml and friends)
using structured YAML instead of fragile regex text surgery. The public
entry points keep the same ``text in -> text out`` contract so the admin
routes stay unchanged.

Season semantics follow docs/zh/content.md:

- ``anchors`` hold base instants (e.g. ``season_apXX`` for a season).
- A season main window is an event whose ``id`` matches ``season_\\d{2}``,
  carrying either ``at`` (absolute) or ``anchor`` + optional ``offset``,
  plus ``duration`` in minutes.
- Each season has a matching task collection ``season_apXX`` whose events
  are anchored to the same ``season_apXX`` instant.
"""

import datetime
import re

import yaml

ZONE = datetime.timezone(datetime.timedelta(hours=8))

SEASON_EVENT = re.compile(r'season_\d{2}$')
TASK_COLLECTION = re.compile(r'season_ap\d+$')

# Fields the engine understands as event timing. Kept for display only.
TIMING_FIELDS = ('at', 'anchor', 'offset', 'daily', 'days', 'duration',
                 'cycle', 'window', 'times', 'prepare', 'round', 'relative')


def parse_duration(value):
    """Parse ``7d`` / ``14d1h`` / ``2277d15m54s`` style offsets into seconds."""
    parts = re.findall(r'(\d+)([dhms])', value or '')
    if not parts or ''.join(number + unit for number, unit in parts) != value:
        raise ValueError('时间偏移格式无效')
    units = {'d': 86400, 'h': 3600, 'm': 60, 's': 1}
    return sum(int(number) * units[unit] for number, unit in parts)


def _load(text):
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f'YAML 解析失败: {error}') from error
    if not isinstance(data, dict):
        raise ValueError('配置根节点必须是对象')
    return data


def _dump(data):
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False,
                          default_flow_style=False, width=1000)


def _anchors(data):
    return data.get('anchors') or {}


def _collection_list(data):
    return data.get('collections') or []


def _find_collection(data, collection_id):
    for collection in _collection_list(data):
        if collection.get('id') == collection_id:
            return collection
    return None


def _find_event(collection, event_id):
    for event in (collection or {}).get('events') or []:
        if event.get('id') == event_id:
            return event
    return None


def _event_start(anchors, event):
    """Return the event start datetime, or ``None`` when not determinable."""
    value = event.get('at')
    if value is not None:
        try:
            return datetime.datetime.fromisoformat(str(value)).replace(tzinfo=ZONE)
        except (ValueError, TypeError):
            return None
    anchor_name = event.get('anchor')
    if anchor_name is not None and anchor_name in anchors:
        try:
            base = datetime.datetime.fromisoformat(str(anchors[anchor_name]))
        except (ValueError, TypeError):
            return None
        if base.tzinfo is None:
            base = base.replace(tzinfo=ZONE)
        offset = parse_duration(event['offset']) if event.get('offset') else 0
        return base + datetime.timedelta(seconds=offset)
    return None


def _inventory(data):
    """Season main events (``season_XX``) with their owning collection."""
    result = []
    seen = set()
    for collection in _collection_list(data):
        for event in (collection.get('events') or []):
            event_id = str(event.get('id') or '')
            if not SEASON_EVENT.match(event_id):
                continue
            if event_id in seen:
                raise ValueError(f'季节主事件重复: {event_id}')
            seen.add(event_id)
            enabled = event.get('enabled')
            result.append({
                'id': event_id,
                'owner': collection.get('id'),
                'collection': collection,
                'event': event,
                'enabled': enabled if enabled is None else bool(enabled),
            })
    if not result:
        raise ValueError('季节主事件缺失')
    return result


def _collections(data):
    anchors = _anchors(data)
    result = []
    ids = set()
    for collection in _collection_list(data):
        collection_id = collection.get('id')
        if collection_id in ids:
            raise ValueError(f'活动集合 ID 重复: {collection_id}')
        ids.add(collection_id)
        events = collection.get('events') or []
        select = collection.get('select') or {}
        event_details = []
        for event in events:
            timing = {key: event[key] for key in TIMING_FIELDS if key in event}
            start = _event_start(anchors, event)
            detail = {
                'id': event.get('id'),
                'enabled': None if event.get('enabled') is None else bool(event.get('enabled')),
                'timing': timing,
                'start': start,
                'end': None,
                'schedule_kind': '未识别时间规则',
            }
            if start is not None:
                duration = event.get('duration')
                if duration is not None:
                    try:
                        detail['end'] = start + datetime.timedelta(minutes=int(duration))
                    except (TypeError, ValueError, OverflowError):
                        detail['end'] = None
                detail['schedule_kind'] = '固定时间窗（配置推算）'
            elif any(key in event for key in ('daily', 'days', 'cycle', 'window', 'times', 'round', 'relative')):
                detail['schedule_kind'] = '周期或重复规则'
            event_details.append(detail)
        result.append({
            'id': collection_id,
            'title': collection.get('title'),
            'enabled': bool(collection.get('enabled')),
            'select_mode': select.get('mode') or '默认',
            'select_count': select.get('count'),
            'events': [str(event.get('id')) for event in events],
            'event_details': event_details,
        })
    return result


def _main_windows(data):
    """Season main windows with computed start/end and task collection state."""
    anchors = _anchors(data)
    configured = {item['id']: item for item in _collections(data)}
    output = []
    for item in _inventory(data):
        event = item['event']
        start = _event_start(anchors, event)
        if start is None:
            raise ValueError(f'季节主事件 {item["id"]} 的时间锚点无效')
        duration = event.get('duration')
        try:
            duration = int(duration)
            if duration < 1:
                raise ValueError
            end = start + datetime.timedelta(minutes=duration)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f'季节主事件 {item["id"]} 的时长无效')
        owner = configured.get(item['owner'])
        if owner is None:
            raise ValueError(f'季节主事件 {item["id"]} 所属集合缺少 title 或 enabled')
        task_collection = item['id'].replace('season_', 'season_ap')
        output.append({
            'id': item['id'],
            'owner': item['owner'],
            'event': event,
            'start': start,
            'end': end,
            'duration': duration,
            'fields': dict(event),
            'enabled': item['enabled'],
            'collection_enabled': owner['enabled'],
            'task_collection': task_collection if task_collection in configured else None,
            'task_collection_enabled': configured[task_collection]['enabled'] if task_collection in configured else None,
        })
    return output


def _task_collections(data):
    return [item['id'] for item in _collections(data) if TASK_COLLECTION.match(item['id'])]


def _set_event_enabled(collection, event_id, enabled):
    event = _find_event(collection, event_id)
    if event is None:
        raise ValueError(f'事件定义不存在: {event_id}')
    if 'enabled' not in event:
        raise ValueError(f'事件 {event_id} 没有可验证的单独 enabled 字段')
    event['enabled'] = enabled


def _set_collection_enabled(data, collection_id, enabled):
    collection = _find_collection(data, collection_id)
    if collection is None:
        raise ValueError(f'找不到集合: {collection_id}')
    if 'enabled' not in collection:
        raise ValueError(f'集合开关格式无效: {collection_id}')
    collection['enabled'] = enabled


def _set_anchor(data, anchor, value):
    anchors = data.setdefault('anchors', {})
    anchors[anchor] = value


def _clear_timing(event):
    for key in ('anchor', 'at', 'offset', 'daily', 'days', 'cycle', 'window',
                'times', 'prepare', 'round', 'relative'):
        event.pop(key, None)


def _anchor_base(data, name):
    raw = (_anchors(data) or {}).get(name)
    if raw is None:
        raise ValueError(f'锚点不存在: {name}')
    base = datetime.datetime.fromisoformat(str(raw))
    if base.tzinfo is None:
        base = base.replace(tzinfo=ZONE)
    return base


def _fmt_offset(seconds):
    seconds = int(seconds)
    if seconds < 0:
        raise ValueError('事件时间早于锚点，无法表达为官方 offset')
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts = ''
    if days:
        parts += f'{days}d'
    if hours:
        parts += f'{hours}h'
    if minutes:
        parts += f'{minutes}m'
    if secs:
        parts += f'{secs}s'
    return parts or '0d'


def _anchor_for(data, collection_id):
    if collection_id in (_anchors(data) or {}):
        return collection_id
    return 'seasons'


def _set_event_window(data, collection_id, event, target, duration):
    """Write an official anchor + offset + duration window."""
    anchor = _anchor_for(data, collection_id)
    offset = int((target - _anchor_base(data, anchor)).total_seconds())
    _clear_timing(event)
    event.pop('enabled', None)
    event['anchor'] = anchor
    event['offset'] = _fmt_offset(offset)
    event['duration'] = duration


def _end_event_now(data, collection_id, event):
    """Stop an event: shorten it to end now, or move an unstarted event into the past."""
    if event is None:
        return
    start = _event_start(_anchors(data), event)
    if start is None:
        raise ValueError(f'事件 {event.get("id")} 的时间无法解析')
    now = datetime.datetime.now(ZONE)
    if start >= now:
        _set_event_window(data, collection_id, event, now - datetime.timedelta(minutes=1), 1)
        return
    event['duration'] = max(1, int((now - start).total_seconds() // 60))


def _set_collection_event_window(data, collection_id, event_id, target, duration):
    collection = _find_collection(data, collection_id)
    if collection is None:
        raise ValueError(f'找不到事件集合: {collection_id}')
    events = collection.setdefault('events', [])
    event = _find_event(collection, event_id)
    if event is None:
        event = {'id': event_id}
        events.append(event)
    _set_event_window(data, collection_id, event, target, duration)


def event_snapshot(text, season_id):
    """Timing fields of a season main event, for reload verification."""
    data = _load(text)
    item = next((item for item in _inventory(data) if item['id'] == season_id), None)
    if item is None:
        return None
    event = item['event']
    return {'anchor': event.get('anchor'), 'offset': event.get('offset'),
            'at': event.get('at'), 'duration': int(event.get('duration') or 0)}


def _shop_event_id(season_id):
    return season_id + '_start_shop'


def _apply(data, action, selected=None, start=None, end=None, collection=None, enabled=None):
    if action == 'collection':
        if enabled not in ('true', 'false'):
            raise ValueError('活动开关无效')
        value = enabled == 'true'
        _set_collection_enabled(data, collection, value)
        return data

    if action == 'event':
        target = _find_collection(data, collection)
        if target is None or enabled not in ('true', 'false'):
            raise ValueError('事件或集合无效')
        _set_event_enabled(target, selected, enabled == 'true')
        return data

    if action not in ('select', 'clear'):
        raise ValueError('操作无效')
    target = next((item for item in _inventory(data) if item['id'] == selected), None)
    if target is None:
        raise ValueError('需要选择现有季节主事件')

    task_collection = selected.replace('season_', 'season_ap')
    task_collections = _task_collections(data)
    if action == 'select' and task_collection not in task_collections:
        raise ValueError('该季节没有对应的任务集合，不能安全切换')
    if action == 'clear' and task_collection not in task_collections:
        raise ValueError('该季节主事件位于共享集合，不能安全清空；请关闭整个共享集合前审查其活动')

    if action == 'clear':
        _end_event_now(data, target['owner'], target['event'])
        shop = _find_event(_find_collection(data, target['owner']), _shop_event_id(selected))
        _end_event_now(data, target['owner'], shop)
        return data

    # select
    owner = next(item for item in _collections(data) if item['id'] == target['owner'])
    if not owner['enabled']:
        raise ValueError('季节主事件所属集合未启用，请先启用对应集合')
    try:
        start_dt = datetime.datetime.fromisoformat(start)
        end_dt = datetime.datetime.fromisoformat(end)
    except (TypeError, ValueError):
        raise ValueError('时间格式无效')
    if start_dt.tzinfo is not None or end_dt.tzinfo is not None:
        raise ValueError('请使用北京时间')
    duration_seconds = int((end_dt - start_dt).total_seconds())
    if duration_seconds % 60 or not 60 <= duration_seconds <= 366 * 86400:
        raise ValueError('季节时长须为整分钟，范围为 1 分钟至 366 天')
    duration = duration_seconds // 60
    window_start = start_dt.replace(tzinfo=ZONE)

    _set_anchor(data, task_collection, start_dt.strftime('%Y-%m-%dT%H:%M:%S'))
    _set_event_window(data, target['owner'], target['event'], window_start, duration)
    _set_collection_event_window(data, target['owner'], _shop_event_id(selected), window_start, 99999999)
    return data


# ---- public text-in / text-out interface (stable contract) ----

def inventory(text):
    return _inventory(_load(text))


def collections(text):
    return _collections(_load(text))


def main_windows(text):
    return _main_windows(_load(text))


def apply(text, action, selected=None, start=None, end=None, collection=None, enabled=None):
    return _dump(_apply(_load(text), action, selected=selected, start=start,
                        end=end, collection=collection, enabled=enabled))


def normalize(text):
    """Load and re-dump to normalise whitespace; raises on invalid YAML."""
    return _dump(_load(text))
