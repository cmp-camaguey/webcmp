// static/dist/js/file-dropzone.js
// Standalone vanilla port of Tabler's dropzone component (tabler 1.8).
// The real <input type="file"> inside .dropzone stays the source of truth:
// selected or dropped files are written back to it with DataTransfer, so the
// file is sent by an ordinary multipart form submit (no AJAX upload).
(function () {
  'use strict';

  var DATA_KEY = 'bs.dropzone';
  var EVENT_KEY = '.' + DATA_KEY;
  var NAME = 'dropzone';

  var CLASS_NAME_DRAGOVER = 'dropzone-dragover';
  var CLASS_NAME_LIST = 'dropzone-list';
  var CLASS_NAME_ITEM = 'dropzone-item';
  var CLASS_NAME_ITEM_ICON = 'file-icon file-icon-sm';
  var CLASS_NAME_ITEM_BODY = 'dropzone-item-body';
  var CLASS_NAME_ITEM_NAME = 'dropzone-item-name';
  var CLASS_NAME_ITEM_META = 'dropzone-item-meta';
  var CLASS_NAME_ITEM_REMOVE = 'dropzone-item-remove';

  var SELECTOR_DATA_TOGGLE = '[data-bs-toggle="dropzone"], [data-tblr-toggle="dropzone"]';
  var SELECTOR_INPUT = 'input[type="file"]';
  var SELECTOR_LIST = '.' + CLASS_NAME_LIST;
  var SELECTOR_ITEM_REMOVE = '.' + CLASS_NAME_ITEM_REMOVE;

  var DRAG_OVER_EVENTS = ['dragenter', 'dragover'];
  var SIZE_UNITS = ['B', 'kB', 'MB', 'GB'];

  var Default = {
    accept: null,
    maxFiles: null,
    maxSize: null,
    textInvalidType: 'Este tipo de archivo no está permitido',
    textRemove: 'Quitar archivo',
    textTooLarge: 'El archivo es demasiado grande (máximo {size})',
    textTooMany: 'Demasiados archivos (máximo {count})'
  };

  var instances = new WeakMap();

  function normalizeData(value) {
    if (value === 'true') return true;
    if (value === 'false') return false;
    if (value === Number(value).toString()) return Number(value);
    if (value === '' || value === 'null') return null;
    if (typeof value !== 'string') return value;
    try {
      return JSON.parse(decodeURIComponent(value));
    } catch (err) {
      return value;
    }
  }

  function getDataAttributes(element) {
    if (!element) return {};
    var attributes = {};
    var prefixes = ['bs', 'tblr'];
    Object.keys(element.dataset).forEach(function (key) {
      var matched = prefixes.filter(function (prefix) {
        return key.startsWith(prefix) && !key.startsWith(prefix + 'Config');
      })[0];
      if (!matched || key === 'bsToggle' || key === 'tblrToggle') return;
      var pureKey = key.slice(matched.length);
      pureKey = pureKey.charAt(0).toLowerCase() + pureKey.slice(1);
      attributes[pureKey] = normalizeData(element.dataset[key]);
    });
    return attributes;
  }

  function trigger(element, type, detail) {
    var event = new CustomEvent(type + EVENT_KEY, {
      bubbles: true,
      cancelable: type === 'add',
      detail: detail || {}
    });
    element.dispatchEvent(event);
    return event;
  }

  function formatSize(bytes) {
    var value = bytes;
    var unit = 0;
    while (value >= 1024 && unit < SIZE_UNITS.length - 1) {
      value /= 1024;
      unit++;
    }
    return (unit ? Number(value.toFixed(1)) : value) + ' ' + SIZE_UNITS[unit];
  }

  function matchesAccept(file, accept) {
    var name = file.name.toLowerCase();
    var type = (file.type || '').toLowerCase();
    var tokens = accept
      .split(',')
      .map(function (token) {
        return token.trim().toLowerCase();
      })
      .filter(Boolean);

    return (
      tokens.length === 0 ||
      tokens.some(function (token) {
        if (token.indexOf('.') === 0) return name.slice(-token.length) === token;
        if (token.slice(-2) === '/*') return type.indexOf(token.slice(0, -1)) === 0;
        return type === token;
      })
    );
  }

  function fileType(name) {
    var match = /\.([a-z0-9]{1,4})$/i.exec(name);
    return match ? match[1] : null;
  }

  function createElement(className, tag) {
    var element = document.createElement(tag || 'div');
    element.className = className;
    return element;
  }

  function Dropzone(element, config) {
    if (!element) return;
    this._element = element;
    this._config = Object.assign({}, Default, getDataAttributes(element), config || {});
    this._input = element.querySelector(SELECTOR_INPUT);
    this._items = [];
    this._ownsList = false;

    if (!this._input) return;

    var list = element.querySelector(SELECTOR_LIST);
    this._ownsList = !list;
    this._list = list || createElement(CLASS_NAME_LIST);
    if (!list) {
      this._list.setAttribute('aria-live', 'polite');
      element.appendChild(this._list);
    }

    this._onChange = this._handleChange.bind(this);
    this._onReset = this.clear.bind(this);
    this._onListClick = this._handleListClick.bind(this);
    this._onDragOver = this._handleDragOver.bind(this);
    this._onDragLeave = this._handleDragLeave.bind(this);
    this._onDrop = this._handleDrop.bind(this);

    this._input.addEventListener('change', this._onChange);
    if (this._input.form) this._input.form.addEventListener('reset', this._onReset);
    this._list.addEventListener('click', this._onListClick);
    DRAG_OVER_EVENTS.forEach(function (type) {
      this._element.addEventListener(type, this._onDragOver);
    }, this);
    this._element.addEventListener('dragleave', this._onDragLeave);
    this._element.addEventListener('drop', this._onDrop);

    instances.set(this._element, this);
  }

  Dropzone.prototype.getFiles = function () {
    return this._items
      .filter(function (item) {
        return item.status !== 'rejected';
      })
      .map(function (item) {
        return item.file;
      });
  };

  Dropzone.prototype.addFiles = function (files) {
    var incoming = Array.prototype.slice.call(files || []);

    // Like the native input, a single-file dropzone replaces its file
    if (!this._input.multiple) {
      incoming = incoming.slice(0, 1);
      if (incoming.length > 0) this._removeAll();
    }

    for (var i = 0; i < incoming.length; i++) {
      var file = incoming[i];
      var reason = this._validate(file);

      if (!reason && trigger(this._element, 'add', { file: file }).defaultPrevented) {
        continue;
      }

      var item = this._createItem(file, reason);
      this._items.push(item);
      this._list.appendChild(item.element);

      if (reason) {
        trigger(this._element, 'rejected', { file: file, reason: reason });
      } else {
        trigger(this._element, 'added', { file: file });
      }
    }

    this._sync();
  };

  Dropzone.prototype.removeFile = function (file) {
    var item = this._items.filter(function (candidate) {
      return candidate.file === file;
    })[0];
    if (item) {
      this._removeItem(item);
      this._sync();
    }
  };

  Dropzone.prototype.clear = function () {
    this._removeAll();
    this._sync();
  };

  Dropzone.prototype.dispose = function () {
    if (!this._input) return;
    this._input.removeEventListener('change', this._onChange);
    if (this._input.form) this._input.form.removeEventListener('reset', this._onReset);
    this._list.removeEventListener('click', this._onListClick);
    DRAG_OVER_EVENTS.forEach(function (type) {
      this._element.removeEventListener(type, this._onDragOver);
    }, this);
    this._element.removeEventListener('dragleave', this._onDragLeave);
    this._element.removeEventListener('drop', this._onDrop);
    this._removeAll();
    if (this._ownsList) this._list.remove();
    this._element.classList.remove(CLASS_NAME_DRAGOVER);
    instances.delete(this._element);
  };

  Dropzone.prototype._handleChange = function () {
    this.addFiles(this._input.files);
  };

  Dropzone.prototype._handleListClick = function (event) {
    var target = event.target;
    if (!(target instanceof Element)) return;
    var button = target.closest(SELECTOR_ITEM_REMOVE);
    if (!button) return;
    var item = this._items.filter(function (candidate) {
      return candidate.element.contains(button);
    })[0];
    if (item) {
      this._removeItem(item);
      this._sync();
    }
  };

  Dropzone.prototype._isFileDrag = function (event) {
    return (
      !this._input.disabled &&
      Boolean(event.dataTransfer && Array.prototype.indexOf.call(event.dataTransfer.types, 'Files') !== -1)
    );
  };

  Dropzone.prototype._handleDragOver = function (event) {
    if (!this._isFileDrag(event)) return;
    event.preventDefault();
    this._element.classList.add(CLASS_NAME_DRAGOVER);
  };

  Dropzone.prototype._handleDragLeave = function (event) {
    if (!this._element.contains(event.relatedTarget)) {
      this._element.classList.remove(CLASS_NAME_DRAGOVER);
    }
  };

  Dropzone.prototype._handleDrop = function (event) {
    if (!event.dataTransfer || !this._isFileDrag(event)) return;
    event.preventDefault();
    this._element.classList.remove(CLASS_NAME_DRAGOVER);
    this.addFiles(event.dataTransfer.files);
  };

  Dropzone.prototype._validate = function (file) {
    var config = this._config;
    var accept = config.accept || this._input.accept;

    if (accept && !matchesAccept(file, accept)) return 'type';
    if (config.maxSize !== null && file.size > config.maxSize) return 'size';
    if (config.maxFiles !== null && this.getFiles().length >= config.maxFiles) return 'count';
    return null;
  };

  Dropzone.prototype._rejectText = function (reason) {
    var config = this._config;
    if (reason === 'size') {
      return config.textTooLarge.replace('{size}', formatSize(config.maxSize || 0));
    }
    if (reason === 'count') {
      return config.textTooMany.replace('{count}', String(config.maxFiles));
    }
    return config.textInvalidType;
  };

  Dropzone.prototype._createItem = function (file, reason) {
    var element = createElement(CLASS_NAME_ITEM);
    var icon = createElement(CLASS_NAME_ITEM_ICON, 'span');
    var type = fileType(file.name);
    var body = createElement(CLASS_NAME_ITEM_BODY);
    var name = createElement(CLASS_NAME_ITEM_NAME);
    var meta = createElement(CLASS_NAME_ITEM_META);
    var remove = createElement('btn-close ' + CLASS_NAME_ITEM_REMOVE, 'button');

    icon.setAttribute('aria-hidden', 'true');
    if (type) icon.dataset.type = type;

    name.textContent = file.name;
    meta.textContent = reason ? this._rejectText(reason) : formatSize(file.size);
    remove.setAttribute('type', 'button');
    remove.setAttribute('aria-label', this._config.textRemove);
    body.appendChild(name);
    body.appendChild(meta);
    element.appendChild(icon);
    element.appendChild(body);
    element.appendChild(remove);

    var item = { element: element, file: file, meta: meta, status: reason ? 'rejected' : 'ready' };
    if (reason) element.classList.add(CLASS_NAME_ITEM + '-error');
    return item;
  };

  Dropzone.prototype._removeItem = function (item) {
    item.element.remove();
    this._items = this._items.filter(function (candidate) {
      return candidate !== item;
    });
    trigger(this._element, 'removed', { file: item.file });
  };

  Dropzone.prototype._removeAll = function () {
    this._items.slice().forEach(function (item) {
      this._removeItem(item);
    }, this);
  };

  // Writes the accepted files back to the input, so a form submit sends them
  Dropzone.prototype._sync = function () {
    if (typeof DataTransfer === 'undefined') return;
    var transfer = new DataTransfer();
    this.getFiles().forEach(function (file) {
      transfer.items.add(file);
    });
    this._input.files = transfer.files;
  };

  function init(element, config) {
    if (!element) return null;
    var existing = instances.get(element);
    if (existing) return existing;
    var instance = new Dropzone(element, config);
    return instances.get(element) || instance;
  }

  function getOrCreateInstance(element, config) {
    return instances.get(element) || init(element, config);
  }

  function initAll(root) {
    var scope = root || document;
    var elements = scope.querySelectorAll(SELECTOR_DATA_TOGGLE);
    Array.prototype.forEach.call(elements, function (element) {
      init(element);
    });
  }

  window.FileDropzone = {
    NAME: NAME,
    Dropzone: Dropzone,
    init: init,
    getOrCreateInstance: getOrCreateInstance,
    initAll: initAll
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      initAll(document);
    });
  } else {
    initAll(document);
  }
})();
