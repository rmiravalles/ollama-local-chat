const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function setup(message) {
    const form = new EventTarget();
    const page = new EventTarget();
    const textarea = { value: message };
    const status = { hidden: true };
    const elements = {
        '#chat-form': form,
        '#chat-message': textarea,
        '#thinking-status': status,
    };
    const document = {
        querySelectorAll: () => [],
        querySelector: (selector) => elements[selector],
    };
    const script = fs.readFileSync(path.join(__dirname, '../static/chat.js'), 'utf8');
    vm.runInNewContext(script, { document, window: page });
    return { form, page, status };
}

test('shows thinking while a nonempty message is submitted', () => {
    const { form, status } = setup('Hello');
    assert.equal(status.hidden, true);
    form.dispatchEvent(new Event('submit', { cancelable: true }));
    assert.equal(status.hidden, false);
});

test('does not show thinking for an empty message', () => {
    const { form, status } = setup('   ');
    form.dispatchEvent(new Event('submit', { cancelable: true }));
    assert.equal(status.hidden, true);
});

test('clears thinking when a cached page is restored', () => {
    const { form, page, status } = setup('Hello');
    form.dispatchEvent(new Event('submit', { cancelable: true }));
    page.dispatchEvent(new Event('pageshow'));
    assert.equal(status.hidden, true);
});
