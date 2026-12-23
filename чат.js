const chatTab = document.querySelector("[data-chat-role]");

if (chatTab) {
    const role = chatTab.dataset.chatRole;
    const badge = chatTab.querySelector(".chat-badge");
    const history = document.querySelector(".chat-history[data-history-url]");
    let lastHistory = history?.innerHTML;

    async function updateChat() {
        try {
            if (document.hidden) return;
            if (history) {
                const response = await fetch(history.dataset.historyUrl);
                if (response.ok && response.headers.get("Content-Type")?.includes("text/html")
                    && !response.redirected) {
                    const content = await response.text();
                    if (content !== lastHistory) {
                        history.innerHTML = content;
                        lastHistory = content;
                    }
                }
            }
            const response = await fetch(`/${role}/chat-count`);
            if (response.ok && !response.redirected) {
                const { count } = await response.json();
                if (badge.textContent !== String(count)) {
                    badge.textContent = count;
                    badge.setAttribute("aria-label", `Непрочитанных: ${count}`);
                    badge.hidden = count === 0;
                }
            }
        } catch {
            // Следующая проверка восстановит обновления после обрыва связи.
        } finally {
            window.setTimeout(updateChat, 3000);
        }
    }

    window.setTimeout(updateChat, 3000);
}
