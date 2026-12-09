const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function setup(message, copyButtons = [], writeText = async () => {}) {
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
        querySelectorAll: (selector) => selector === '.copy-button' ? copyButtons : [],
        querySelector: (selector) => elements[selector],
    };
    const script = fs.readFileSync(path.join(__dirname, '../static/chat.js'), 'utf8');
    vm.runInNewContext(script, {
        document,
        navigator: { clipboard: { writeText } },
        window: { addEventListener: page.addEventListener.bind(page), setTimeout: () => {} },
    });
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

function setupCopyButton(message, role, writeText) {
    const source = role === 'assistant' ? { textContent: JSON.stringify(message) } : null;
    const content = { textContent: message };
    const label = { textContent: role };
    const turn = {
        querySelector: (selector) => ({
            '.markdown-source': source,
            '.turn-content': content,
            '.turn-label': label,
        })[selector],
    };
    const button = {
        addEventListener: (_type, listener) => { button.clickHandler = listener; },
        closest: () => turn,
        setAttribute: (name, value) => { button[name] = value; },
        textContent: 'Copy',
    };
    setup('', [button], writeText);
    return button;
}

test('copies the exact text of a user message', async () => {
    let copiedText;
    const button = setupCopyButton('A user message', 'user', async (text) => {
        copiedText = text;
    });

    await button.clickHandler();

    assert.equal(copiedText, 'A user message');
    assert.equal(button.textContent, 'Copied');
});

test('copies raw Markdown from an assistant response', async () => {
    let copiedText;
    const button = setupCopyButton('**formatted** response', 'assistant', async (text) => {
        copiedText = text;
    });

    await button.clickHandler();

    assert.equal(copiedText, '**formatted** response');
    assert.equal(button.textContent, 'Copied');
});

test('shows an error when the clipboard write fails', async () => {
    const button = setupCopyButton('A user message', 'user', async () => {
        throw new Error('Clipboard unavailable');
    });

    await button.clickHandler();

    assert.equal(button.textContent, 'Copy failed');
    assert.equal(button['aria-label'], 'Copy failed');
});
