'use strict';

const fs = require('fs');
const path = require('path');

const STATE_FILE = '/opt/xysky/data/server/chat_commands_checkin.json';
const EVENT_CURRENCY_FILE = '/opt/xysky/data/server/chat_commands_event.json';
const DEFAULT_EVENT_CURRENCY_FIELD = 'event_candle_days_of_feast';
const COMMAND_PREFIX = '/指令';
const CHECKIN_REWARD = 5;
const COMMAND_COOLDOWN_MS = 1500;
const MAX_COMMAND_LENGTH = 300;
const BASE_WING_COUNT = 128;
const MAX_PERMANENT_WINGS = 128;
const MAX_WING_COUNT = BASE_WING_COUNT + MAX_PERMANENT_WINGS;
const PERMANENT_WING_PATTERN = /^s_[a-z]{4}$/;
const WING_WRITE_COOLDOWN_MS = 10000;
const HEIGHT_MIN = -3;
const HEIGHT_MAX = 3;
const HEIGHT_INPUT_MAX_LENGTH = 8;
const HEIGHT_WRITE_COOLDOWN_MS = 5000;
const OUTFIT_MAX_BYTES = 256 * 1024;
const HEIGHT_PATTERN = /^[+-]?(?:\d{1,2}(?:\.\d{1,3})?|\.\d{1,3})$/;
const DAY_MS = 86400000;
const CURRENCY_LIMIT = 99999;
const RICH_MESSAGE = '你已经非常富有了，下辈子都花不完了宝贝儿';
const CURRENCY_LABELS = {
  season_candle: '季节蜡烛',
  season_wax: '季节蜡'
};

let state = { checkins: {} };
const lastCommandAt = new Map();
const lastHeightWriteAt = new Map();
const lastWingWriteAt = new Map();
const pending = new Set();
const heightPending = new Set();
const wingPending = new Set();
const currencyPending = new Set();
let bundleWingNames = [];

function today() {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit'
  }).formatToParts(new Date());
  const value = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${value.year}-${value.month}-${value.day}`;
}

function loadState(api) {
  try {
    const parsed = JSON.parse(fs.readFileSync(STATE_FILE, 'utf8'));
    if (parsed && typeof parsed.checkins === 'object' && parsed.checkins) state = parsed;
  } catch (error) {
    if (error.code !== 'ENOENT') api.logger.warn('chat-commands checkin state read failed: ' + error.message);
  }
}

function saveState(api) {
  try {
    const dir = path.dirname(STATE_FILE);
    const tmp = STATE_FILE + '.tmp';
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(tmp, JSON.stringify(state));
    fs.renameSync(tmp, STATE_FILE);
  } catch (error) {
    api.logger.warn('chat-commands checkin state write failed: ' + error.message);
  }
}

function pruneState() {
  const cutoff = Date.now() - 7 * DAY_MS;
  for (const [userId, day] of Object.entries(state.checkins)) {
    const ts = Date.parse(day + 'T00:00:00+08:00');
    if (!Number.isFinite(ts) || ts < cutoff) delete state.checkins[userId];
  }
}

function reply(api, event, text) {
  const userId = event.userId;
  api.ws.sendChat(userId, {
    msg: text,
    lvl: String(event.getLevelId() || 'Unknown'),
    ch: event.getChannel() || 'general',
    toUserId: userId,
    recordable: false
  });
}

function helpText() {
  return [
    '🟦 /指令 帮助',
    '',
    '基础：',
    '/指令 在线',
    '显示在线玩家数量',
    '/指令 公告',
    '获取最新公告',
    '/指令 时间',
    '查看服务器时间和每日重置倒计时',
    '/指令 帮助',
    '显示所有指令',
    '',
    '玩家：',
    '/指令 资料',
    '查看个人资料',
    '/指令 签到',
    '每日签到领取 5 蜡烛',
    '/指令 货币',
    '查看货币领取菜单',
    '/指令 货币 活动代币 <数量>',
    '领取当前活动代币',
    '/指令 身高',
    '查看或修改身高',
    '/指令 光翼',
    `查看或设置光翼数量（0-${MAX_WING_COUNT}）`
  ].join('\n');
}

function safeText(value, max = 24) {
  const text = String(value ?? '').replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/[｜|]/g, '/').trim();
  return text.length > max ? text.slice(0, max) + '…' : text;
}

function beijingParts(epochMs = Date.now()) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  }).formatToParts(new Date(epochMs));
  return Object.fromEntries(parts.map(part => [part.type, part.value]));
}

function formatBeijing(epoch, withTime = false) {
  const value = Number(epoch);
  if (!Number.isFinite(value) || value <= 0) return '未知';
  const ms = value > 1e12 ? value : value * 1000;
  const parts = beijingParts(ms);
  const date = `${parts.year}-${parts.month}-${parts.day}`;
  return withTime ? `${date} ${parts.hour}:${parts.minute}` : date;
}

function beijingDayStartEpoch(epochMs = Date.now()) {
  const parts = beijingParts(epochMs);
  const startUtc = Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day));
  return Math.floor(startUtc / 1000) - 8 * 3600;
}

function timeText() {
  const now = Date.now();
  const parts = beijingParts(now);
  const remain = Math.max(0, beijingDayStartEpoch(now) + 86400 - Math.floor(now / 1000));
  const hours = Math.floor(remain / 3600);
  const minutes = Math.floor((remain % 3600) / 60);
  return `🟨 北京时间 ${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}｜距离重置 ${hours} 小时 ${minutes} 分`;
}

async function profileText(api, userId) {
  const user = await api.db.userRepository.getUser(userId);
  if (!user) return '🟦 资料｜未找到玩家记录';
  const friendCount = await api.db.friendshipRepository.getActiveFriendCount(userId);
  const name = safeText(user.username, 24) || '未命名';
  return `🟦 资料｜名称 ${name}｜注册 ${formatBeijing(user.created_at)}｜最后登录 ${formatBeijing(user.last_login, true)}｜好友 ${friendCount}`;
}

function loadBundleWingNames(api) {
  try {
    const parsed = JSON.parse(fs.readFileSync('/opt/xysky/data/server/map_defs.json', 'utf8'));
    const rows = parsed && Array.isArray(parsed.get_map_defs) ? parsed.get_map_defs : [];
    bundleWingNames = rows
      .filter(item => item && item.type === 'wing_buff' && typeof item.name === 'string' && item.name)
      .map(item => item.name);
  } catch (error) {
    bundleWingNames = [];
    api.logger.warn('chat-commands wing name list load failed: ' + error.message);
  }
}

async function readWings(api, userId) {
  const rows = await api.db.wingBuffRepository.getWingBuffs(userId);
  if (!Array.isArray(rows)) throw new Error('光翼数据异常');
  const count = rows.filter(row => Number(row && row.collected) === 1).length;
  return { rows, count };
}

function parseWingCount(raw) {
  const text = String(raw ?? '').trim();
  if (!/^\d{1,3}$/.test(text)) throw new Error(`光翼范围是 0 到 ${MAX_WING_COUNT}`);
  const value = Number(text);
  if (!Number.isInteger(value) || value < 0 || value > MAX_WING_COUNT) {
    throw new Error(`光翼范围是 0 到 ${MAX_WING_COUNT}`);
  }
  return value;
}

function randomPermanentName(existing) {
  const letters = 'abcdefghijklmnopqrstuvwxyz';
  for (let attempt = 0; attempt < 32; attempt++) {
    let name = 's_';
    for (let index = 0; index < 4; index++) name += letters[Math.floor(Math.random() * letters.length)];
    if (!existing.has(name)) return name;
  }
  throw new Error('永久翼名称生成失败');
}

async function applyWingCount(api, userId, rows, target, current) {
  const active = rows.filter(row => Number(row && row.collected) === 1);
  const inactive = rows.filter(row => Number(row && row.collected) !== 1);
  const now = Math.floor(Date.now() / 1000);

  if (target > MAX_WING_COUNT) throw new Error(`光翼范围是 0 到 ${MAX_WING_COUNT}`);

  if (target > current) {
    const existing = new Set(rows.map(row => row.name));
    const activePermanent = active.filter(row => PERMANENT_WING_PATTERN.test(row.name)).length;
    const inactivePermanent = inactive.filter(row => PERMANENT_WING_PATTERN.test(row.name)).length;
    const permanentSlots = Math.max(0, MAX_PERMANENT_WINGS - activePermanent - inactivePermanent);
    const missingBase = bundleWingNames.filter(name => !existing.has(name)).length;
    const available = inactive.length + missingBase + permanentSlots;
    if (target - current > available) throw new Error(`光翼范围是 0 到 ${MAX_WING_COUNT}`);
  }

  if (target < current) {
    const known = new Set(bundleWingNames);
    const extras = active.filter(row => !known.has(row.name));
    const standards = active.filter(row => known.has(row.name));
    const remove = extras.concat(standards).slice(0, current - target);
    for (const row of remove) {
      await api.db.wingBuffRepository.updateWingBuffFields(userId, row.name, { collected: 0 });
    }
    return;
  }

  let need = target - current;
  for (const row of inactive) {
    if (need <= 0) break;
    await api.db.wingBuffRepository.updateWingBuffFields(userId, row.name, { collected: 1, collected_at: now });
    need--;
  }
  if (need > 0) {
    const existing = new Set(rows.map(row => row.name));
    const names = bundleWingNames.filter(name => !existing.has(name)).slice(0, need);
    for (const name of names) {
      await api.db.wingBuffRepository.collectWingBuff(userId, name, 1);
      need--;
    }
  }
  if (need > 0) {
    const existing = new Set(rows.map(row => row.name));
    for (let index = 0; index < need; index++) {
      const name = randomPermanentName(existing);
      await api.db.wingBuffRepository.collectWingBuff(userId, name, 1);
      existing.add(name);
    }
    need = 0;
  }
  if (need > 0) throw new Error('可激活的光翼数量不足');
}

async function wingCommand(api, userId, args) {
  const current = await readWings(api, userId);
  if (!args.length || (args.length === 1 && args[0] === '查询')) {
    return `🟪 光翼｜当前 ${current.count} 个`;
  }
  if (args.length > 2 || (args.length === 2 && args[1] !== '确认')) {
    return '🟥 格式：/指令 光翼 128 或 /指令 光翼 128 确认';
  }

  let target;
  try { target = parseWingCount(args[0]); }
  catch (error) { return `🟥 ${error.message}`; }
  const confirmed = args.length === 2;

  if (target === current.count) return `🟪 光翼｜当前已经是 ${target} 个`;
  if (target < current.count && !confirmed) {
    return `🟨 当前 ${current.count} 个，设置为 ${target} 会停用 ${current.count - target} 个光翼。确认请发送 /指令 光翼 ${target} 确认`;
  }

  if (wingPending.has(userId)) return '🟥 光翼修改处理中，请稍候';
  const now = Date.now();
  const last = lastWingWriteAt.get(userId) || 0;
  if (now - last < WING_WRITE_COOLDOWN_MS) {
    return `🟥 光翼修改太频繁，请 ${Math.ceil((WING_WRITE_COOLDOWN_MS - (now - last)) / 1000)} 秒后再试`;
  }

  wingPending.add(userId);
  try {
    await applyWingCount(api, userId, current.rows, target, current.count);
    const after = await readWings(api, userId);
    if (after.count !== target) throw new Error('光翼写入未生效');
    lastWingWriteAt.set(userId, Date.now());
    api.logger.info(`chat-commands wing set user=${userId} from=${current.count} to=${target}`);
    return `🟪 光翼｜已从 ${current.count} 调整为 ${target} 个，重新进入游戏后生效`;
  } catch (error) {
    api.logger.warn(`chat-commands wing write failed user=${userId} error=${error.message}`);
    return '🟥 光翼保存失败，请稍后再试';
  } finally {
    wingPending.delete(userId);
  }
}

function onlineText(api) {
  return `🟩 当前在线 ${api.ws.getOnlineUserIds().length} 人`;
}

function motdText(api) {
  const motd = api.staticData.getMotd();
  if (!motd || typeof motd !== 'object') return '🟨 当前没有公告';
  const title = String(motd.motd_title || '').trim();
  const body = String(motd.motd || '').trim();
  const text = (title + body).trim() || '当前没有公告';
  return text.length > 160 ? '🟨 ' + text.slice(0, 160) + '…' : '🟨 ' + text;
}

async function checkin(api, userId) {
  if (pending.has(userId)) return '签到处理中，请稍候';
  pending.add(userId);
  try {
    const day = today();
    if (state.checkins[userId] === day) return '🟥 今天已经签到过了';
    await api.db.currencyRepository.addCurrency(userId, 'candles', CHECKIN_REWARD);
    state.checkins[userId] = day;
    pruneState();
    saveState(api);
    return `🟥 签到成功，获得 ${CHECKIN_REWARD} 蜡烛`;
  } catch (error) {
    api.logger.warn(`chat-commands checkin failed user=${userId} error=${error.message}`);
    return '🟥 签到失败，请稍后再试';
  } finally {
    pending.delete(userId);
  }
}

function parseOutfit(outfit) {
  const raw = outfit && (outfit.outfit_data ?? outfit.outfitData ?? null);
  if (raw === null || raw === undefined) return null;
  if (typeof raw === 'string' && raw.length > OUTFIT_MAX_BYTES) throw new Error('外观数据异常');
  const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error('外观数据异常');
  return data;
}

async function readHeight(api, userId) {
  const outfit = await api.db.playerDataRepository.getOutfit(userId);
  const data = parseOutfit(outfit);
  if (!data || !Number.isFinite(data.height)) return null;
  return data.height;
}

function formatHeight(value) {
  return (value > 0 ? '+' : '') + value.toFixed(2);
}

function parseHeight(raw) {
  if (typeof raw !== 'string') throw new Error('身高格式不正确');
  const text = raw.trim();
  if (!text || text.length > HEIGHT_INPUT_MAX_LENGTH || !HEIGHT_PATTERN.test(text)) {
    throw new Error('身高格式不正确，请输入 -3 到 +3 之间的数字，最多三位小数');
  }
  const value = Number(text);
  if (!Number.isFinite(value) || value < HEIGHT_MIN || value > HEIGHT_MAX) {
    throw new Error(`身高范围是 ${HEIGHT_MIN} 到 +${HEIGHT_MAX}`);
  }
  const rounded = Math.round(value * 1000) / 1000;
  if (!Number.isFinite(rounded) || rounded < HEIGHT_MIN || rounded > HEIGHT_MAX) {
    throw new Error(`身高范围是 ${HEIGHT_MIN} 到 +${HEIGHT_MAX}`);
  }
  return rounded === 0 ? 0 : rounded;
}

async function setHeight(api, userId, value) {
  if (!Number.isFinite(value) || value < HEIGHT_MIN || value > HEIGHT_MAX) {
    throw new Error(`身高范围是 ${HEIGHT_MIN} 到 +${HEIGHT_MAX}`);
  }
  const outfit = await api.db.playerDataRepository.getOutfit(userId);
  const data = parseOutfit(outfit);
  if (!data) throw new Error('还没有外观记录，请先进入游戏生成外观');
  data.height = value;
  await api.db.playerDataRepository.upsertOutfit(userId, JSON.stringify(data));
  const saved = await readHeight(api, userId);
  if (saved === null || Math.abs(saved - value) > 0.0005) throw new Error('身高写入未生效');
  return value;
}

async function heightCommand(api, userId, args) {
  if (!args.length || (args.length === 1 && args[0] === '查询')) {
    try {
      const value = await readHeight(api, userId);
      return value === null ? '🟪 还没有设置身高' : `🟪 当前身高 ${formatHeight(value)}`;
    } catch (error) {
      api.logger.warn(`chat-commands height read failed user=${userId} error=${error.message}`);
      return '🟥 身高读取失败，请稍后再试';
    }
  }

  if (args.length !== 1) return '🟥 格式：/指令 身高 <数值>，例如 /指令 身高 1.5';
  let value;
  try {
    value = parseHeight(args[0]);
  } catch (error) {
    return `🟥 ${error.message}`;
  }

  if (heightPending.has(userId)) return '🟥 身高修改处理中，请稍候';
  const now = Date.now();
  const last = lastHeightWriteAt.get(userId) || 0;
  if (now - last < HEIGHT_WRITE_COOLDOWN_MS) {
    return `🟥 身高修改太频繁，请 ${Math.ceil((HEIGHT_WRITE_COOLDOWN_MS - (now - last)) / 1000)} 秒后再试`;
  }

  heightPending.add(userId);
  try {
    const saved = await setHeight(api, userId, value);
    lastHeightWriteAt.set(userId, Date.now());
    api.logger.info(`chat-commands height set user=${userId} value=${saved}`);
    return `🟪 身高已设置为 ${formatHeight(saved)}，重新进入游戏后生效`;
  } catch (error) {
    api.logger.warn(`chat-commands height write failed user=${userId} error=${error.message}`);
    const message = /SQLite|bind|upsert/i.test(error.message) ? '身高保存失败，请稍后再试' : error.message;
    return `🟥 ${message}`;
  } finally {
    heightPending.delete(userId);
  }
}

function currentEventCurrency(api) {
  const definitions = currencyDefinitions(api);
  let field = DEFAULT_EVENT_CURRENCY_FIELD;
  try {
    const config = JSON.parse(fs.readFileSync(EVENT_CURRENCY_FILE, 'utf8'));
    if (config && typeof config.field === 'string' && config.field) field = config.field;
  } catch (error) {
    if (error.code !== 'ENOENT') api.logger.warn('chat-commands event currency config read failed: ' + error.message);
  }
  return definitions.find(row => row.field === field) || null;
}

function currencyDefinitions(api) {
  try {
    const defs = api.staticData.getCurrencyDefs();
    const rows = defs && Array.isArray(defs.currencies) ? defs.currencies : [];
    return rows
      .filter(row => row && typeof row.dbField === 'string' && row.dbField)
      .map(row => ({
        field: row.dbField,
        apiField: String(row.apiField || row.dbField),
        name: CURRENCY_LABELS[row.dbField] || String(row.name || row.dbField),
        aliases: [row.dbField, row.name, CURRENCY_LABELS[row.dbField], ...(Array.isArray(row.alias) ? row.alias : [])]
          .filter(Boolean)
          .map(value => String(value).toLowerCase())
      }));
  } catch (error) {
    api.logger.warn('chat-commands currency definitions load failed: ' + error.message);
    return [];
  }
}

function currencyHelpText(api) {
  const definitions = currencyDefinitions(api);
  if (!definitions.length) return '🟥 货币列表读取失败，请稍后再试';
  const commonFields = ['candles', 'hearts', 'season_candle', 'prestige', 'wax', 'season_wax', 'event_candle'];
  const common = commonFields
    .map(field => definitions.find(row => row.field === field))
    .filter(Boolean)
    .map(row => row.name);
  return [
    '🟦 货币领取',
    '格式：/指令 货币 <货币名> <数量>',
    '示例：/指令 货币 爱心 500',
    '季节蜡烛：/指令 货币 季节蜡烛 <数量>',
    `常用：${common.join('、')}`,
    '完整列表：/指令 货币 全部',
    `上限：${CURRENCY_LIMIT}（领取前和领取后都不能超过）`
  ].join('\n');
}

function currencyFullListText(api) {
  const definitions = currencyDefinitions(api);
  if (!definitions.length) return '🟥 货币列表读取失败，请稍后再试';
  return `🟦 全部货币\n${definitions.map(row => row.name).join('、')}`;
}

function resolveCurrency(api, raw) {
  const input = String(raw || '').trim();
  if (!input) return null;
  if (input === '活动代币' || input === '当前活动代币') return currentEventCurrency(api);
  const lower = input.toLowerCase();
  return currencyDefinitions(api).find(row =>
    row.name === input || row.field.toLowerCase() === lower || row.aliases.includes(lower)
  ) || null;
}

function parseCurrencyAmount(raw) {
  const text = String(raw ?? '').trim();
  if (!/^\d{1,5}$/.test(text)) throw new Error(`数量必须是 1 到 ${CURRENCY_LIMIT} 的整数`);
  const value = Number(text);
  if (!Number.isSafeInteger(value) || value < 1 || value > CURRENCY_LIMIT) {
    throw new Error(`数量必须是 1 到 ${CURRENCY_LIMIT} 的整数`);
  }
  return value;
}

async function readCurrencyRow(api, userId) {
  const currency = await api.db.currencyRepository.getCurrency(userId);
  if (!currency || typeof currency !== 'object') throw new Error('货币数据异常');
  return currency;
}

async function readCurrencyValue(api, userId, field) {
  const currency = await readCurrencyRow(api, userId);
  const value = Number(currency[field]);
  if (!Number.isSafeInteger(value) || value < 0) throw new Error('货币数据异常');
  return value;
}

function currencyUpdatePayload(api, row) {
  const payload = {};
  for (const currency of currencyDefinitions(api)) {
    const value = Number(row && row[currency.field]);
    if (Number.isSafeInteger(value) && value >= 0) payload[currency.apiField] = value;
  }
  return payload;
}

async function rollbackCurrency(api, userId, field, amount) {
  try {
    const result = await api.db.currencyRepository.deductCurrency(userId, field, amount);
    if (result === false) api.logger.warn(`chat-commands currency rollback returned false user=${userId} field=${field} amount=${amount}`);
  } catch (error) {
    api.logger.warn(`chat-commands currency rollback failed user=${userId} field=${field} amount=${amount} error=${error.message}`);
  }
}

async function currencyCommand(api, userId, args) {
  if (!args.length) return currencyHelpText(api);

  if (args.length === 1 && (args[0] === '全部' || args[0] === '列表')) return currencyFullListText(api);
  if (args.length === 1 && args[0] === '帮助') return currencyHelpText(api);

  const eventAlias = args[0] === '活动代币' || args[0] === '当前活动代币';
  const currency = resolveCurrency(api, args[0]);
  if (!currency) return `🟥 未找到货币「${safeText(args[0], 24)}」。发送 /指令 货币 查看可用货币`;
  if (eventAlias && !currentEventCurrency(api)) return '🟥 当前活动代币未配置，请检查 server/chat_commands_event.json';

  if (args.length === 1) {
    try {
      const current = await readCurrencyValue(api, userId, currency.field);
      const label = eventAlias ? `活动代币（${currency.name}）` : currency.name;
      const usage = eventAlias ? '活动代币' : currency.name;
      return `🟦 ${label}｜当前 ${current}\n格式：/指令 货币 ${usage} <数量>`;
    } catch (error) {
      api.logger.warn(`chat-commands currency read failed user=${userId} field=${currency.field} error=${error.message}`);
      return '🟥 货币读取失败，请稍后再试';
    }
  }

  if (args.length !== 2) {
    const usage = eventAlias ? '活动代币' : currency.name;
    return `🟥 格式：/指令 货币 ${usage} <数量>，例如 /指令 货币 爱心 500`;
  }

  return grantCurrency(api, userId, currency, args[1]);
}

async function grantCurrency(api, userId, currency, amountRaw) {
  let amount;
  try {
    amount = parseCurrencyAmount(amountRaw);
  } catch (error) {
    return `🟥 ${error.message}`;
  }

  const key = `${userId}:${currency.field}`;
  if (currencyPending.has(key)) return '🟥 货币领取处理中，请稍候';
  currencyPending.add(key);
  try {
    const before = await readCurrencyValue(api, userId, currency.field);
    if (before > CURRENCY_LIMIT || before + amount > CURRENCY_LIMIT) return RICH_MESSAGE;

    await api.db.currencyRepository.addCurrency(userId, currency.field, amount);
    const afterRow = await readCurrencyRow(api, userId);
    const after = Number(afterRow[currency.field]);
    if (!Number.isSafeInteger(after) || after < 0) throw new Error('货币写入未生效');
    if (after > CURRENCY_LIMIT) {
      await rollbackCurrency(api, userId, currency.field, amount);
      api.logger.warn(`chat-commands currency cap rollback user=${userId} field=${currency.field} before=${before} amount=${amount} after=${after}`);
      return RICH_MESSAGE;
    }
    let pushed = false;
    try {
      pushed = api.ws.sendToUser(userId, {
        type: 'inbox_attachment',
        update_currency: currencyUpdatePayload(api, afterRow)
      });
    } catch (error) {
      api.logger.warn(`chat-commands currency ws push failed user=${userId} field=${currency.field} error=${error.message}`);
    }
    api.logger.info(`chat-commands currency grant user=${userId} field=${currency.field} amount=${amount} before=${before} after=${after} pushed=${pushed}`);
    return `🟩 已领取 ${amount} ${currency.name}｜当前 ${after}${pushed ? '，已实时到账' : '，重新进入游戏后显示'}`;
  } catch (error) {
    api.logger.warn(`chat-commands currency grant failed user=${userId} field=${currency.field} error=${error.message}`);
    return '🟥 货币领取失败，请稍后再试';
  } finally {
    currencyPending.delete(key);
  }
}

module.exports = {
  name: 'chat-commands',
  version: '1.8.6',
  init(api) {
    loadState(api);
    loadBundleWingNames(api);

    api.on('onPlayerChat', async (event) => {
      const raw = (event.getMessage() || '').trim().replace(/^／/, '/');
      if (!raw.startsWith(COMMAND_PREFIX)) return;
      if (raw.length > MAX_COMMAND_LENGTH) {
        event.cancel({ result: 'success' });
        return;
      }

      const now = Date.now();
      const last = lastCommandAt.get(event.userId) || 0;
      if (now - last < COMMAND_COOLDOWN_MS) {
        event.cancel({ result: 'success' });
        return;
      }
      lastCommandAt.set(event.userId, now);

      const parts = raw.slice(COMMAND_PREFIX.length).trim().split(/\s+/);
      const command = parts[0] || '帮助';
      let text;
      if (command === '帮助') text = helpText();
      else if (command === '在线') text = onlineText(api);
      else if (command === '公告') text = motdText(api);
      else if (command === '签到') text = await checkin(api, event.userId);
      else if (command === '货币') {
        try { text = await currencyCommand(api, event.userId, parts.slice(1)); }
        catch (error) { api.logger.warn(`chat-commands currency command failed user=${event.userId} error=${error.message}`); text = '🟥 货币操作失败，请稍后再试'; }
      }
      else if (command === '身高') text = await heightCommand(api, event.userId, parts.slice(1));
      else if (command === '资料') {
        try { text = await profileText(api, event.userId); }
        catch (error) { api.logger.warn(`chat-commands profile failed user=${event.userId} error=${error.message}`); text = '🟥 资料读取失败，请稍后再试'; }
      }
      else if (command === '时间') text = timeText();
      else if (command === '光翼') {
        try { text = await wingCommand(api, event.userId, parts.slice(1)); }
        catch (error) { api.logger.warn(`chat-commands wing buff failed user=${event.userId} error=${error.message}`); text = '🟥 光翼读取失败，请稍后再试'; }
      }
      else text = `🟧 未知指令。发送 ${COMMAND_PREFIX} 帮助 查看全部指令`;

      event.cancel({ result: 'success' });
      reply(api, event, text);
    }, { priority: 5 });

    api.logger.info(`chat-commands v1.8.6 enabled: 光翼上限 ${MAX_WING_COUNT}（${BASE_WING_COUNT} 基础 + ${MAX_PERMANENT_WINGS} 永久），货币上限 99999，货币到账走官方 WS inbox_attachment`);
  },
  dispose() {
    lastCommandAt.clear();
    lastHeightWriteAt.clear();
    lastWingWriteAt.clear();
    heightPending.clear();
    wingPending.clear();
    currencyPending.clear();
    pending.clear();
  },
};
