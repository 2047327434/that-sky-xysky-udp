# Plugins

Optional account-service plugins. Copy the files you want into the account
service plugin directory and restart the service.

| Plugin | Purpose |
| --- | --- |
| `chat-filter.js` | Blocks links and replaces configured words. |
| `spam-scorer.js` | Scores repeated/spammy chat. |
| `spam-blocker.js` | Blocks messages above a score threshold. |
| `connection-logger.js` | Logs connection lifecycle events. |
| `wax-yield.js` | Applies a configurable ordinary wax multiplier. |

## Plugin API

Plugins export:

```js
module.exports = {
  name: 'example',
  version: '1.0.0',
  init(api) {
    // api.logger, api.on, api.db, ...
  },
  dispose() {
    // optional cleanup
  },
};
```

See the existing plugins for the exact hooks and data shapes.

## Safety

- Do not log message bodies, player identifiers, tokens, or credentials.
- Do not add game assets or player data.
- Keep plugin configuration in untracked files.
