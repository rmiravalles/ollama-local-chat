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
