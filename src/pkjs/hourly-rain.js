'use strict';

var PROPERTY = 'hourly_precipitation';
var CHMU = '00866104-6ce5-4ae3-952f-9800f437442c';
var HOUR = 3600, UNKNOWN = 255, COUNT = 5, MAX_EPOCH = 4294967295;

function append32(out, value) {
  for (var i = 0; i < 4; i++) out.push(value >>> (8 * i) & 255);
}

// Use actual provider timestamps (some time zones have non-hour UTC offsets).
// Limit what crosses Bluetooth, preserve missing values, and never extend a
// provider's validity. Keep enough hours to roll the tray offline on watch.
function pack(envelope, index, now) {
  var instance = envelope && envelope.instances && envelope.instances[index];
  var property = instance && instance.properties && instance.properties[PROPERTY];
  var series = property && property.series;
  var numeric = series && series.numericValue;
  var start = series && series.start;
  // ČHMÚ emits the original Open-Meteo sample epochs: a sample at 16:00
  // covers 15:00–16:00. Convert only that known, unshifted provider; the
  // generic Pebble source retains the same buckets as the stock watch UI.
  if (Number.isInteger(start) && envelope.pluginUuid === CHMU) start -= HOUR;
  if (!numeric || numeric.unit !== '%' || !Array.isArray(numeric.values) ||
      !Number.isInteger(start) || start < 1 || start > MAX_EPOCH ||
      series.stepSec !== HOUR || !Number.isInteger(now) || now < start) return null;
  var offset = Math.floor((now - start) / HOUR);
  if (offset >= numeric.values.length) return null;
  var base = start + offset * HOUR;
  var end = Math.min(base + 2 * HOUR, start + numeric.values.length * HOUR, MAX_EPOCH);
  if (envelope.validUntilMs != null) {
    if (typeof envelope.validUntilMs !== 'number' || !isFinite(envelope.validUntilMs)) return null;
    end = Math.min(end, Math.floor(envelope.validUntilMs / 1000));
  }
  if (end <= now) return null;
  var values = [];
  for (var i = 0; i < COUNT; i++) {
    var value = numeric.values[offset + i];
    values.push(typeof value === 'number' && isFinite(value) && value >= 0 && value <= 100 ?
      Math.round(value) : UNKNOWN);
  }
  if (values.every(function(value) { return value === UNKNOWN; })) return null;
  var out = [1];
  append32(out, base); append32(out, end);
  return out.concat(values);
}

function create(options) {
  var pebble = options.pebble;
  var enabled = false, shared = null, standalone = null, weatherIndex = 0;
  var acked = '', sending = '', activeValue = false;
  function publish(bytes, force) {
    if (!bytes && !activeValue && !force) return;
    if (bytes) activeValue = true;
    var packet = bytes || [1], signature = packet.join(',');
    if (!force && (sending === signature || (!sending && acked === signature))) return;
    if (!bytes) activeValue = false;
    sending = signature;
    var payload = {};
    payload[options.key] = packet;
    options.send(payload, function() {
      acked = signature;
      if (sending === signature) sending = '';
    }, function() {
      if (sending === signature) sending = '';
      if (!bytes && !activeValue) activeValue = true; // Retry a failed clear on normal refresh.
    });
  }
  function clear(force) { publish(null, force); }
  function accept(envelope, index) {
    publish(pack(envelope, index, Math.floor(options.now() / 1000)));
  }
  function close(scope) {
    if (!scope) return;
    scope.active = false;
    try { if (scope.handle && scope.handle.unsubscribe) scope.handle.unsubscribe(); } catch (ignored) {}
  }
  function ensure() {
    if (!enabled || shared || standalone || typeof pebble.subscribeToSource !== 'function') return;
    var scope = {active:true};
    standalone = scope;
    try {
      scope.handle = pebble.subscribeToSource({category:'weather',item:'location',properties:[PROPERTY],limit:1,
        onData:function(envelope) { if (scope.active && enabled) accept(envelope, 0); },
        onError:function() { if (scope.active && enabled) clear(false); }});
    } catch (ignored) { clear(false); }
  }
  function usePreferences(request) {
    var copy = Object.assign({}, request, {onData:function(envelope) {
      // Observe only the selected weather index. Do not retain location text or
      // any data from other complications.
      weatherIndex = 0;
      var best = Infinity;
      var instances = envelope && envelope.instances;
      if (Array.isArray(instances)) instances.forEach(function(row) {
        if (!row || typeof row.instanceId !== 'string' || !/^[0-4]$/.test(row.instanceId)) return;
        var p = row.properties || {};
        var index = p.index && p.index.numericValue && p.index.numericValue.value;
        if (+row.instanceId < best && p.category && p.category.shortText && p.category.shortText.text === 'weather' &&
            p.item && p.item.shortText && p.item.shortText.text === 'location' && Number.isSafeInteger(index) && index >= 0) {
          best = +row.instanceId; weatherIndex = index;
        }
      });
      request.onData(envelope);
      ensure();
    }});
    return pebble.subscribeToSource(copy);
  }
  function useWeather(request) {
    if (!enabled) return pebble.subscribeToSource(request);
    if (standalone) { close(standalone); standalone = null; }
    var scope = {active:true}, fallback = false, index = weatherIndex;
    shared = scope;
    function openOriginal() {
      if (!scope.active || fallback) return;
      fallback = true;
      close(scope);
      scope.active = true;
      try { scope.handle = pebble.subscribeToSource(request); }
      catch (error) { request.onError(error); }
    }
    var properties = request.properties.slice();
    if (properties.indexOf(PROPERTY) < 0) properties.push(PROPERTY);
    try {
      var handle = pebble.subscribeToSource(Object.assign({}, request, {properties:properties,
        onData:function(envelope) {
          if (!scope.active || fallback) return;
          request.onData(envelope);
          if (scope.active && enabled) accept(envelope, index);
        },
        onError:function(error) {
          if (!scope.active || fallback) return;
          if (enabled) clear(false);
          if (error && ['INVALID_REQUEST','UNSUPPORTED','PROPERTY_UNAVAILABLE','PROPERTY_NOT_FOUND'].indexOf(error.code) >= 0) openOriginal();
          else request.onError(error);
        }}));
      // Some providers call onError synchronously from subscribeToSource.
      if (fallback || !scope.active) close({active:true,handle:handle});
      else scope.handle = handle;
    } catch (ignored) { openOriginal(); }
    return {unsubscribe:function() { close(scope); if (shared === scope) shared = null; }};
  }
  var sourceApi = {};
  Object.defineProperty(sourceApi, 'subscribeToSource', {get:function() {
    if (typeof pebble.subscribeToSource !== 'function') return undefined;
    return function(request) {
      if (request.category === 'preferences' && request.item === 'complications') return usePreferences(request);
      if (request.category === 'weather' && request.item === 'location') return useWeather(request);
      return pebble.subscribeToSource(request);
    };
  }});
  function configure(value, reset) {
    var changed = value !== enabled;
    enabled = value;
    if (reset) {
      acked = ''; sending = '';
      close(standalone); standalone = null;
    }
    if (!enabled) {
      close(standalone); standalone = null;
      if (changed || (activeValue && reset)) clear(true);
    }
    return changed;
  }
  return {sourceApi:sourceApi, ensure:ensure, configure:configure};
}
module.exports = {create:create, pack:pack};
