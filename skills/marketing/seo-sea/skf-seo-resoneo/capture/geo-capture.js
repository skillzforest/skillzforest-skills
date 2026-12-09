// GEO capture: one click in an open ChatGPT conversation downloads it as JSON (fan-out searches, sources, answer).
// The owner runs it from a bookmark, in their own browser, on the conversation they just had: nothing is typed
// in ChatGPT, nothing leaves the browser except the downloaded file. Same request as ChatGPT's own page
// (/backend-api/conversation/<id>, with the page's session), as in Peak Ace's bookmarklet (June 2025).
// The account's hidden context (custom instructions, memory) is removed before the file is written.
// build-bookmarklet.py turns this file into the « javascript: » address of the bookmark.
(async () => {
  const id = (location.pathname.match(/\/c\/([0-9a-f-]{20,})/i) || [])[1];
  if (!id) {
    alert("GEO capture : ouvre la conversation (adresse en /c/…) une fois la réponse terminée, puis reclique.");
    return;
  }
  try {
    const session = await (await fetch("/api/auth/session", { credentials: "include" })).json();
    const response = await fetch("/backend-api/conversation/" + id, {
      credentials: "include",
      headers: { Authorization: "Bearer " + session.accessToken },
    });
    if (!response.ok) throw new Error("HTTP " + response.status);
    const conversation = await response.json();
    for (const node of Object.values(conversation.mapping || {})) {
      const m = node.message;
      if (!m) continue;
      const type = (m.content || {}).content_type || "";
      if ((m.author || {}).role === "system" || type === "user_editable_context" || type === "model_editable_context"
          || (m.metadata || {}).is_user_system_message) {
        node.message = null;
      }
    }
    let queries = 0;
    const walk = (v) => {
      if (Array.isArray(v)) return v.forEach(walk);
      if (!v || typeof v !== "object") return;
      for (const [k, x] of Object.entries(v)) {
        if ((k === "search_queries" || k === "search_query") && Array.isArray(x)) queries += x.length;
        walk(x);
      }
    };
    walk(conversation.mapping);
    const capture = {
      format: "geo-capture/chatgpt-conversation", version: 1, capturedAt: new Date().toISOString(),
      conversation,
    };
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(capture)], { type: "application/json" }));
    link.download = "geo-chatgpt-" + new Date().toISOString().slice(0, 10) + "-" + id.slice(0, 8) + ".json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    alert("GEO capture : " + link.download + " téléchargé (" + queries + " recherche(s) vue(s)).");
  } catch (error) {
    alert("GEO capture : échec (" + error.message + "). Es-tu connecté à ChatGPT, dans la conversation ?");
  }
})();
