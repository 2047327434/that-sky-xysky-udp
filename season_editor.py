import datetime
import re

ZONE = datetime.timezone(datetime.timedelta(hours=8))
MAIN = re.compile(r'(?m)^  - id: (season_[0-9]{2})\s*\n(?:(?!^  - id: |^- id: ).*\n)*')
COLLECTION = re.compile(r'(?m)^- id: ([a-zA-Z0-9_]+)\s*\n(?:(?!^- id: ).*\n)*')


def inventory(text):
    owners = list(COLLECTION.finditer(text))
    result = []
    for match in MAIN.finditer(text):
        containing = [owner for owner in owners if owner.start() <= match.start() < owner.end()]
        if len(containing) != 1:
            raise ValueError('季节主事件所属集合不明确')
        enabled = re.search(r'(?m)^    enabled: (true|false)\s*$', match.group(0))
        result.append({'id': match.group(1), 'owner': containing[0].group(1), 'block': match.group(0),
                       'enabled': enabled.group(1) == 'true' if enabled else None})
    if not result or len({item['id'] for item in result}) != len(result):
        raise ValueError('季节主事件缺失或重复')
    return result


def _anchors(text):
    match = re.search(r'(?ms)^anchors:\s*\n(.*?)(?=^\S|\Z)', text)
    anchors = {}
    if match:
        for line in match.group(1).splitlines():
            if ': ' not in line:
                continue
            name, value = line.strip().split(': ', 1)
            if re.fullmatch(r'[A-Za-z0-9_]+', name):
                anchors[name] = value.strip().strip("'\\\"")
    return anchors


def _event_summary(fields, anchors):
    if any(key in fields for key in ('daily', 'days', 'cycle', 'window', 'times')):
        return {'schedule_kind': '周期或重复规则', 'start': None, 'end': None}
    value = fields.get('at')
    if value is None and fields.get('anchor') in anchors:
        try:
            base = datetime.datetime.fromisoformat(anchors[fields['anchor']])
            offset = parse_duration(fields['offset']) if fields.get('offset') else 0
            value = (base + datetime.timedelta(seconds=offset)).isoformat()
        except ValueError:
            return {'schedule_kind': '锚点格式待核实', 'start': None, 'end': None}
    if value is None:
        return {'schedule_kind': '未识别时间规则', 'start': None, 'end': None}
    try:
        start = datetime.datetime.fromisoformat(value).replace(tzinfo=ZONE)
        end = start + datetime.timedelta(minutes=int(fields['duration']))
    except (ValueError, KeyError, TypeError, OverflowError):
        return {'schedule_kind': '时间格式待核实', 'start': None, 'end': None}
    return {'schedule_kind': '固定时间窗（配置推算）', 'start': start, 'end': end}


def collections(text):
    anchors = _anchors(text)
    matches = list(COLLECTION.finditer(text))
    ids = [match.group(1) for match in matches]
    if len(set(ids)) != len(ids):
        raise ValueError('活动集合 ID 重复')
    result = []
    for match in matches:
        block = match.group(0)
        title = re.search(r'(?m)^  title: (.+)$', block)
        enabled = re.search(r'(?m)^  enabled: (true|false)\s*$', block)
        events = re.findall(r'(?m)^  - id: ([A-Za-z0-9_]+)\s*$', block)
        select_mode = re.search(r'(?m)^    mode: ([A-Za-z0-9_]+)\s*$', block)
        select_count = re.search(r'(?m)^    count: ([0-9]+)\s*$', block)
        event_details = []
        event_pattern = re.compile(r'(?m)^  - id: ([A-Za-z0-9_]+)\s*\n(?:(?!^  - id: ).*\n)*')
        for event in event_pattern.finditer(block):
            values = {key: value.strip().strip("'\"") for key, value in re.findall(r'(?m)^    ([A-Za-z_]+):\s*(.+?)\s*$', event.group(0))}
            event_enabled = values.get('enabled') if values.get('enabled') in ('true', 'false') else None
            timing = {key: values[key] for key in ('at', 'anchor', 'offset', 'daily', 'days', 'duration', 'cycle', 'window', 'times', 'prepare') if key in values}
            event_details.append({'id': event.group(1), 'enabled': event_enabled == 'true' if event_enabled is not None else None, 'timing': timing, **_event_summary(values, anchors)})
        if title and enabled:
            result.append({
                'id': match.group(1),
                'title': title.group(1).strip("'\""),
                'enabled': enabled.group(1) == 'true',
                'select_mode': select_mode.group(1) if select_mode else '默认',
                'select_count': int(select_count.group(1)) if select_count else None,
                'events': events,
                'event_details': event_details,
            })
    return result


def parse_duration(value):
    parts = re.findall(r'(\d+)([dhms])', value or '')
    if not parts or ''.join(number + unit for number, unit in parts) != value:
        raise ValueError('时间偏移格式无效')
    return sum(int(number) * {'d': 86400, 'h': 3600, 'm': 60, 's': 1}[unit] for number, unit in parts)


def main_windows(text):
    anchors_match = re.search(r'(?ms)^anchors:\s*\n(.*?)(?=^\S|\Z)', text)
    if not anchors_match:
        raise ValueError('找不到季节锚点')
    anchors = {}
    for line in anchors_match.group(1).splitlines():
        item = re.match(r"^  ([A-Za-z0-9_]+): ['\"]?([^'\"]+)['\"]?\s*$", line)
        if item:
            anchors[item.group(1)] = datetime.datetime.fromisoformat(item.group(2)).replace(tzinfo=ZONE)
    configured = {item['id']: item for item in collections(text)}
    output = []
    for item in inventory(text):
        fields = {key: value.strip() for key, value in re.findall(
            r'(?m)^    (anchor|at|offset|duration):\s*["\']?([^"\'\n]+)', item['block'],
        )}
        try:
            if 'at' in fields:
                start = datetime.datetime.fromisoformat(fields['at']).replace(tzinfo=ZONE)
            elif fields.get('anchor') in anchors:
                offset = parse_duration(fields['offset']) if fields.get('offset') else 0
                start = anchors[fields['anchor']] + datetime.timedelta(seconds=offset)
            else:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"季节主事件 {item['id']} 的时间锚点无效")
        try:
            duration = int(fields['duration'])
            if duration < 1:
                raise ValueError
            event_end = start + datetime.timedelta(minutes=duration)
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValueError(f"季节主事件 {item['id']} 的时长无效")
        owner = configured.get(item['owner'])
        if owner is None:
            raise ValueError(f"季节主事件 {item['id']} 所属集合缺少 title 或 enabled")
        task_collection = item['id'].replace('season_', 'season_ap')
        output.append({
            **item,
            'start': start,
            'end': event_end,
            'duration': duration,
            'fields': fields,
            'enabled': item['enabled'],
            'collection_enabled': owner['enabled'],
            'task_collection': task_collection if task_collection in configured else None,
            'task_collection_enabled': configured[task_collection]['enabled'] if task_collection in configured else None,
        })
    return output


def _set_event(text, collection_id, event_id, enabled):
    matches = [match for match in COLLECTION.finditer(text) if match.group(1) == collection_id]
    if len(matches) != 1 or enabled not in ('true', 'false'):
        raise ValueError('事件或集合无效')
    owner = matches[0]
    pattern = re.compile(r'(?m)^  - id: ' + re.escape(event_id) + r'\s*\n(?:(?!^  - id: ).*\n)*')
    events = [match for match in pattern.finditer(owner.group(0))]
    if len(events) != 1:
        raise ValueError('事件定义不存在或重复')
    event = events[0]
    block, count = re.subn(r'(?m)^(    enabled: )(true|false)(\s*)$', lambda line: line.group(1) + enabled + line.group(3), event.group(0), count=1)
    if count != 1:
        raise ValueError('该事件没有可验证的单独 enabled 字段')
    updated = owner.group(0)[:event.start()] + block + owner.group(0)[event.end():]
    return text[:owner.start()] + updated + text[owner.end():]


def _set_collection(text, collection_id, enabled):
    matches = [match for match in COLLECTION.finditer(text) if match.group(1) == collection_id]
    if len(matches) != 1:
        raise ValueError(f'找不到集合: {collection_id}')
    match = matches[0]
    block, count = re.subn(
        r'(?m)^(  enabled: )(true|false)(\s*)$',
        lambda line: line.group(1) + enabled + line.group(3),
        match.group(0), count=1,
    )
    if count != 1:
        raise ValueError(f'集合开关格式无效: {collection_id}')
    return text[:match.start()] + block + text[match.end():]


def _set_anchor(text, anchor, value):
    pattern = re.compile(r"(?m)^(  " + re.escape(anchor) + r": )('[^'\\n]*'|\"[^\"\\n]*\"|[^\\n]+)$")
    updated, count = pattern.subn(lambda match: match.group(1) + "'" + value + "'", text, count=1)
    if count != 1:
        raise ValueError(f'找不到季节任务锚点: {anchor}')
    return updated


def _set_main_window(text, event_id, start, duration, enabled=None):
    matches = [match for match in MAIN.finditer(text) if match.group(1) == event_id]
    if len(matches) != 1:
        raise ValueError(f'主事件结构不明确: {event_id}')
    match = matches[0]
    block = re.sub(r'(?m)^    (?:anchor|at|offset|duration):[^\n]*\n', '', match.group(0))
    if enabled is not None:
        enabled_line = re.compile(r'(?m)^    enabled: (?:true|false)\s*$')
        if enabled_line.search(block):
            block = re.sub(r'(?m)^(    enabled: )(?:true|false)([ \t]*)$', lambda line: line.group(1) + enabled + line.group(2), block, count=1)
        else:
            block = re.sub(r'(?m)^(  - id: [^\n]+\n)', lambda line: line.group(1) + f'    enabled: {enabled}\n', block, count=1)
    block += f"    at: '{start}'\n    duration: {duration}\n"
    return text[:match.start()] + block + text[match.end():]


def _set_main_duration(text, event_id, duration):
    matches = [match for match in MAIN.finditer(text) if match.group(1) == event_id]
    if len(matches) != 1:
        raise ValueError(f'主事件结构不明确: {event_id}')
    match = matches[0]
    block, count = re.subn(r'(?m)^(    duration: )[^\n]+$', lambda line: line.group(1) + str(duration), match.group(0), count=1)
    if count != 1:
        raise ValueError(f'主事件时长字段缺失: {event_id}')
    return text[:match.start()] + block + text[match.end():]


def _set_collection_event_window(text, collection_id, event_id, start, duration):
    owners = [match for match in COLLECTION.finditer(text) if match.group(1) == collection_id]
    if len(owners) != 1:
        raise ValueError(f'找不到事件集合: {collection_id}')
    owner = owners[0]
    event_pattern = re.compile(r'(?m)^  - id: ' + re.escape(event_id) + r'\s*\n(?:(?!^  - id: ).*\n)*')
    events = [match for match in event_pattern.finditer(owner.group(0))]
    if len(events) > 1:
        raise ValueError(f'事件定义重复: {event_id}')
    if not events:
        updated_owner = owner.group(0).rstrip() + f"\n  - id: {event_id}\n    at: '{start}'\n    duration: {duration}\n"
        return text[:owner.start()] + updated_owner + text[owner.end():]
    event = events[0]
    block = re.sub(r'(?m)^    (?:anchor|at|offset|daily|duration):[^\n]*\n', '', event.group(0))
    block += f"    at: '{start}'\n    duration: {duration}\n"
    updated_owner = owner.group(0)[:event.start()] + block + owner.group(0)[event.end():]
    return text[:owner.start()] + updated_owner + text[owner.end():]


def _shop_event_id(season_id):
    return season_id + '_start_shop'


def _task_collections(text):
    return [item['id'] for item in collections(text) if re.fullmatch(r'season_ap[0-9]+', item['id'])]


def normalize_collection(text):
    collections(text)
    return text


def apply(text, action, selected=None, start=None, end=None, collection=None, enabled=None):
    if action == 'collection':
        if enabled not in ('true', 'false'):
            raise ValueError('活动开关无效')
        task_collections = _task_collections(text)
        if enabled == 'true' and collection in task_collections:
            for collection_id in task_collections:
                text = _set_collection(text, collection_id, 'true' if collection_id == collection else 'false')
            return text
        return _set_collection(text, collection, enabled)
    if action == 'event':
        return _set_event(text, collection, selected, enabled)
    rows = inventory(text)
    if action not in ('select', 'clear'):
        raise ValueError('操作无效')
    target = next((item for item in rows if item['id'] == selected), None)
    if target is None:
        raise ValueError('需要选择现有季节主事件')
    task_collection = selected.replace('season_', 'season_ap')
    task_collections = _task_collections(text)
    if action == 'select' and task_collection not in task_collections:
        raise ValueError('该季节没有对应的任务集合，不能安全切换')
    if action == 'clear' and task_collection not in task_collections:
        raise ValueError('该季节主事件位于共享集合，不能安全清空；请关闭整个共享集合前审查其活动')
    if action == 'select':
        owner = next(item for item in collections(text) if item['id'] == target['owner'])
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
        window_end = window_start + datetime.timedelta(seconds=duration_seconds)
        events = main_windows(text)
        updated = _set_anchor(text, selected.replace('season_', 'season_ap'), start_dt.strftime('%Y-%m-%dT%H:%M:%S'))
        task_collection = selected.replace('season_', 'season_ap')
        for collection_id in task_collections:
            updated = _set_collection(updated, collection_id, 'true' if collection_id == task_collection else 'false')
        for other in events:
            if other['id'] == selected:
                updated = _set_main_window(updated, selected, start_dt.strftime('%Y-%m-%dT%H:%M:%S'), duration, enabled='true')
            elif other['collection_enabled'] and window_start < other['end'] and other['start'] < window_end:
                if other['start'] < window_start:
                    seconds = int((window_start - other['start']).total_seconds())
                    updated = _set_main_duration(updated, other['id'], max(1, seconds // 60))
                else:
                    inactive_start = (window_start - datetime.timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M:%S')
                    updated = _set_main_window(updated, other['id'], inactive_start, 1)
                shop_id = _shop_event_id(other['id'])
                updated = _set_collection_event_window(updated, other['owner'], shop_id, '2000-01-01T00:00:00', 1)
        updated = _set_collection_event_window(updated, target['owner'], _shop_event_id(selected), start_dt.strftime('%Y-%m-%dT%H:%M:%S'), 99999999)
        return updated
    updated = _set_main_window(text, selected, '2000-01-01T00:00:00', 1, enabled='false')
    updated = _set_collection(updated, task_collection, 'false')
    updated = _set_collection_event_window(updated, target['owner'], _shop_event_id(selected), '2000-01-01T00:00:00', 1)
    return updated
