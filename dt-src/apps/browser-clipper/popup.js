const ARXIV_RE = /(?:arxiv\.org\/(?:abs|pdf)\/|arxiv[:\s])(\d{4}\.\d{4,5}(?:v\d+)?)/i;
const DOI_RE = /\b(10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+)\b/;

function detectAcademicId(url, text) {
  const combined = `${url || ""}\n${text || ""}`;
  const a = combined.match(ARXIV_RE);
  if (a) return `arXiv:${a[1]}`;
  const d = combined.match(DOI_RE);
  if (d) return `DOI:${d[1].replace(/[.,;)]+$/, "")}`;
  return "";
}

/** Executed strictly in the active tab on popup click via MV3 `activeTab` + `scripting`. */
function extractActivePageContext() {
  const selection = (window.getSelection && window.getSelection().toString() || "").trim();
  const meta = (name) => {
    const el = document.querySelector(`meta[name="${name}"]`);
    return el ? (el.getAttribute("content") || "").trim() : "";
  };
  const citationTitle = meta("citation_title");
  const citationDoi = meta("citation_doi");
  const citationArxiv = meta("citation_arxiv_id");
  const citationPdfUrl = meta("citation_pdf_url");
  let abstractText = "";
  const arxivAbs = document.querySelector("blockquote.abstract");
  if (arxivAbs) {
    abstractText = (arxivAbs.textContent || "").replace(/^Abstract:\s*/i, "").trim();
  } else {
    abstractText = meta("description") || meta("citation_abstract") || "";
  }
  return {
    selection: selection.slice(0, 2000),
    citationTitle: citationTitle.slice(0, 200),
    citationDoi: citationDoi.slice(0, 120),
    citationArxiv: citationArxiv.slice(0, 64),
    citationPdfUrl: citationPdfUrl.slice(0, 500),
    abstractText: abstractText.slice(0, 1200),
  };
}

// A runtime disconnect must also release popup controls.
function request(message, callback) {
  let settled = false;
  function finish(result) {
    if (settled) return;
    settled = true;
    clearTimeout(timer);
    callback(result);
  }
  const timer = setTimeout(() => finish({ ok: false, error: "Sync may still be running. Check the queue before retrying." }), 30000);
  try {
    chrome.runtime.sendMessage(message, reply => {
      finish(chrome.runtime.lastError || !reply ? { ok: false, error: "Could not reach the clipper." } : reply);
    });
  } catch {
    finish({ ok: false, error: "Could not reach the clipper." });
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const serverInput = document.getElementById("serverInput");
  const tokenInput = document.getElementById("tokenInput");
  const settingsPanel = document.getElementById("settingsPanel");
  const toggleSettingsBtn = document.getElementById("toggleSettingsBtn");
  const detectServerBtn = document.getElementById("detectServerBtn");
  const saveSettingsBtn = document.getElementById("saveSettingsBtn");
  const titleInput = document.getElementById("titleInput");
  const urlInput = document.getElementById("urlInput");
  const excerptInput = document.getElementById("excerptInput");
  const paperBadge = document.getElementById("paperBadge");
  const queueBanner = document.getElementById("queueBanner");
  const queueBannerText = document.getElementById("queueBannerText");
  const flushQueueBtn = document.getElementById("flushQueueBtn");
  const clipSubmitBtn = document.getElementById("clipSubmitBtn");
  const statusMsg = document.getElementById("statusMsg");

  const stored = await chrome.storage.local.get(["lucernServerUrl", "lucernClipToken"]);
  serverInput.value = stored.lucernServerUrl || "http://127.0.0.1:8001";
  tokenInput.value = stored.lucernClipToken || "";
  if (!stored.lucernClipToken) {
    settingsPanel.classList.remove("hidden");
  }

  const failedPanel = document.createElement("div");
  queueBanner.after(failedPanel);
  const draftKey = "lucernClipDraft";
  let badgeVersion = 0;

  function showFailure(item) {
    const details = document.createElement("details");
    const label = document.createElement("summary");
    label.textContent = `HTTP ${item.httpStatus} · ${item.title || item.url}`;
    details.append(label);
    const fields = {};
    for (const name of ["title", "url", "excerpt", "tags"]) {
      const field = document.createElement(name === "excerpt" ? "textarea" : "input");
      field.setAttribute("aria-label", name);
      field.value = name === "tags" ? (item.tags || []).join(", ") : item[name] || "";
      fields[name] = field;
      details.append(field);
    }
    const retry = document.createElement("button");
    const remove = document.createElement("button");
    retry.textContent = "Save edits & retry";
    remove.textContent = "Remove";
    function submit(message) {
      retry.disabled = remove.disabled = true;
      request(message, reply => {
        retry.disabled = remove.disabled = false;
        statusMsg.className = reply.ok ? "status ok" : "status err";
        statusMsg.textContent = reply.ok ? "Updated clip queue." : reply.error;
        refreshQueueBadge();
      });
    }
    retry.onclick = () => submit({
      type: "LUCERN_CLIP_INGEST", editId: item.operation_id,
      payload: { url: fields.url.value.trim(), title: fields.title.value.trim(),
        excerpt: fields.excerpt.value.trim(), tags: fields.tags.value.split(",").map(x => x.trim()).filter(Boolean) },
    });
    remove.onclick = () => submit({ type: "LUCERN_CLIP_DELETE_FAILED", id: item.operation_id });
    details.append(retry, remove);
    failedPanel.append(details);
  }

  function refreshQueueBadge() {
    const version = ++badgeVersion;
    request({ type: "LUCERN_CLIP_QUEUE_STATUS" }, reply => {
      if (version !== badgeVersion) return;
      if (!reply.ok) {
        statusMsg.className = "status err";
        statusMsg.textContent = reply.error;
        return;
      }
      queueBannerText.textContent = `${reply.remaining} pending · ${reply.failedCount} failed · ${reply.count}/100`;
      queueBanner.classList.toggle("hidden", !reply.count);
      failedPanel.replaceChildren();
      for (const item of reply.failed) showFailure(item);
    });
  }
  refreshQueueBadge();

  toggleSettingsBtn.addEventListener("click", () => {
    settingsPanel.classList.toggle("hidden");
  });

  if (detectServerBtn) {
    detectServerBtn.addEventListener("click", () => {
      detectServerBtn.disabled = true;
      statusMsg.className = "status";
      statusMsg.textContent = "Probing local Lucern ports (18801-18810, 8001)...";
      request({ type: "LUCERN_CLIP_DISCOVER" }, (reply) => {
        detectServerBtn.disabled = false;
        if (reply && reply.ok && reply.serverUrl) {
          serverInput.value = reply.serverUrl;
          statusMsg.className = "status ok";
          statusMsg.textContent = `Detected Lucern at ${reply.serverUrl}`;
        } else {
          statusMsg.className = "status err";
          statusMsg.textContent = (reply && reply.error) || "No local Lucern server responded.";
        }
      });
    });
  }

  if (flushQueueBtn) {
    flushQueueBtn.addEventListener("click", () => {
      flushQueueBtn.disabled = true;
      request({ type: "LUCERN_CLIP_FLUSH_QUEUE" }, (reply) => {
        flushQueueBtn.disabled = false;
        if (reply && reply.ok) {
          statusMsg.className = "status ok";
          statusMsg.textContent = `Synced ${reply.flushed || 0} queued clip(s).`;
          if (reply.serverUrl) serverInput.value = reply.serverUrl;
        } else {
          statusMsg.className = "status err";
          statusMsg.textContent = `${reply.flushed ?? 0} synced. ${reply.error || "Could not flush queue."}`;
        }
        refreshQueueBadge();
      });
    });
  }

  saveSettingsBtn.addEventListener("click", async () => {
    await chrome.storage.local.set({
      lucernServerUrl: serverInput.value.trim() || "http://127.0.0.1:8001",
      lucernClipToken: tokenInput.value.trim(),
    });
    settingsPanel.classList.add("hidden");
    statusMsg.className = "status ok";
    statusMsg.textContent = "Saved local Lucern connection.";
  });

  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  const activeTab = tabs && tabs[0];
  let extraTags = ["browser-clip"];
  if (activeTab) {
    titleInput.value = activeTab.title || "";
    urlInput.value = activeTab.url || "";
    let pageMeta = null;
    if (
      activeTab.id &&
      chrome.scripting &&
      typeof activeTab.url === "string" &&
      /^https?:\/\//i.test(activeTab.url)
    ) {
      try {
        const results = await chrome.scripting.executeScript({
          target: { tabId: activeTab.id },
          func: extractActivePageContext,
        });
        pageMeta = results && results[0] ? results[0].result : null;
      } catch {
        pageMeta = null;
      }
    }
    if (pageMeta) {
      if (pageMeta.citationTitle && (!titleInput.value || /arxiv\.org/i.test(activeTab.url || ""))) {
        titleInput.value = pageMeta.citationTitle;
      }
      if (pageMeta.selection) {
        excerptInput.value = pageMeta.selection;
      } else if (pageMeta.abstractText) {
        excerptInput.value = pageMeta.abstractText;
      }
      if (pageMeta.citationPdfUrl) {
        extraTags.push("has-pdf");
      }
    }
    const idSeed = [
      activeTab.url || "",
      titleInput.value || "",
      pageMeta ? `${pageMeta.citationDoi} ${pageMeta.citationArxiv}` : "",
    ].join("\n");
    const detected = detectAcademicId(activeTab.url || "", idSeed);
    if (detected) {
      paperBadge.textContent = `Detected Academic Paper · ${detected}`;
      paperBadge.classList.remove("hidden");
    }
  }

  const { [draftKey]: draft } = await chrome.storage.local.get([draftKey]);
  let usingDraft = false;
  if (draft) {
    const restore = document.createElement("button");
    restore.textContent = "Restore unsent draft";
    restore.onclick = () => {
      titleInput.value = draft.title;
      urlInput.value = draft.url;
      excerptInput.value = draft.excerpt;
      extraTags = draft.tags;
      usingDraft = true;
      restore.remove();
    };
    clipSubmitBtn.before(restore);
  }

  clipSubmitBtn.addEventListener("click", () => {
    clipSubmitBtn.disabled = true;
    statusMsg.className = "status";
    statusMsg.textContent = "Sending to Lucern Pocket...";
    const payload = {
      title: titleInput.value.trim(), url: urlInput.value.trim(),
      excerpt: excerptInput.value.trim(), tags: extraTags,
    };
    request({ type: "LUCERN_CLIP_INGEST", payload }, async reply => {
      try {
        if (reply.full) {
          usingDraft = true;
        } else if (usingDraft && (reply.ok || reply.queued || reply.failed)) {
          await chrome.storage.local.remove(draftKey);
          usingDraft = false;
        }
        if (reply.ok && reply.data?.ok === true && typeof reply.data.capture_id === "string" && reply.data.capture_id.trim()) {
          if (reply.serverUrl) serverInput.value = reply.serverUrl;
          statusMsg.className = "status ok";
          const extra = reply.data.detected_academic_id ? ` (${reply.data.detected_academic_id})` : "";
          const note = reply.flushed ? ` + ${reply.flushed} queued synced` : "";
          const failed = reply.failedCount ? ` ${reply.failedCount} failed. Review below.` : "";
          statusMsg.textContent = `Clipped to Lucern Pocket${extra}${note}!${failed}`;
        } else {
          statusMsg.className = reply.queued ? "status" : "status err";
          statusMsg.textContent = reply.error || "Missing capture receipt. Check the queue.";
        }
      } catch {
        statusMsg.className = "status err";
        statusMsg.textContent = "Could not update the saved draft. Keep this popup open.";
      } finally {
        clipSubmitBtn.disabled = false;
        refreshQueueBadge();
      }
    });
  });
});
