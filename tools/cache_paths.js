// Node twin of tools/cache_paths.py: where the desk keeps its cache.
// Default %LOCALAPPDATA%\TradingBramha\cache; override with TRADING_CACHE_DIR.
// The two files must agree.
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');

function cacheRoot() {
  const override = (process.env.TRADING_CACHE_DIR || '').trim();
  if (override) return path.resolve(override.replace(/^~(?=$|[\\/])/, os.homedir()));
  const base = (process.env.LOCALAPPDATA || '').trim();
  const local = base || path.join(os.homedir(), 'AppData', 'Local');
  return path.join(local, 'TradingBramha', 'cache');
}

const CACHE_ROOT = cacheRoot();
fs.mkdirSync(CACHE_ROOT, { recursive: true });

module.exports = { CACHE_ROOT, cacheRoot };
