"use strict";

const mockNodes = new Map();
const mockFields = new Map();
function mockElement() {
  return {
    value: "", hidden: true, checked: true, innerHTML: "", attrs: {},
    addEventListener(type, handler) { this[type] = handler; },
    hasAttribute() { return true; },
    getAttribute(key) { return this.attrs[key] ?? null; },
    setAttribute(key, value) { this.attrs[key] = value; },
    validity: { valid: true },
    replaceChildren() {},
    append() {},
    insertRow() { return mockElement(); },
    insertCell() { return mockElement(); },
    focus() {},
    dispatchEvent() {},
    get valueAsNumber() { return this.value === "" ? NaN : Number(this.value); },
  };
}
const mockForm = {
  ...mockElement(),
  elements: { namedItem(name) {
    if (!mockFields.has(name)) mockFields.set(name, mockElement());
    return mockFields.get(name);
  } },
  requestSubmit() { this.submit({ preventDefault() {} }); },
  checkValidity() { return true; },
};
const document = {
  documentElement: { dataset: {} },
  querySelector(id) {
    if (id === "#calculator") return mockForm;
    if (!mockNodes.has(id)) mockNodes.set(id, mockElement());
    return mockNodes.get(id);
  },
  querySelectorAll() { return []; },
  createElement() { return mockElement(); },
};
const window = { matchMedia: () => ({ matches: false }) };
