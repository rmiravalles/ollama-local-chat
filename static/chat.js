document.querySelectorAll('.markdown-source').forEach((source) => {
    const target = source.previousElementSibling;
    if (!target) {
        return;
    }

    const markdown = JSON.parse(source.textContent);
    const renderedHtml = marked.parse(markdown, {
        breaks: true,
        gfm: true,
    });

    target.innerHTML = DOMPurify.sanitize(renderedHtml);
    target.querySelectorAll('pre code').forEach((block) => {
        hljs.highlightElement(block);
    });
});

document.querySelectorAll('.copy-button').forEach((button) => {
    button.addEventListener('click', async () => {
        const turn = button.closest('.turn');
        const source = turn.querySelector('.markdown-source');
        const text = source
            ? JSON.parse(source.textContent)
            : turn.querySelector('.turn-content').textContent;

        try {
            await navigator.clipboard.writeText(text);
            button.textContent = 'Copied';
            button.setAttribute('aria-label', 'Copied');
        } catch (error) {
            button.textContent = 'Copy failed';
            button.setAttribute('aria-label', 'Copy failed');
        }

        window.setTimeout(() => {
            button.textContent = 'Copy';
            button.setAttribute('aria-label', `Copy ${turn.querySelector('.turn-label').textContent} message`);
        }, 2000);
    });
});

const chatForm = document.querySelector('#chat-form');
const chatMessage = document.querySelector('#chat-message');
const thinkingStatus = document.querySelector('#thinking-status');

chatForm.addEventListener('submit', () => {
    if (chatMessage.value.trim()) {
        thinkingStatus.hidden = false;
    }
});

window.addEventListener('pageshow', () => {
    thinkingStatus.hidden = true;
});
