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

  function refreshQueueBadge() {
    chrome.runtime.sendMessage({ type: "LUCERN_CLIP_QUEUE_STATUS" }, (reply) => {
      const count = (reply && reply.count) || 0;
      if (count > 0 && queueBanner && queueBannerText) {
        queueBannerText.textContent = `${count} offline clip(s) waiting to sync`;
        queueBanner.classList.remove("hidden");
      } else if (queueBanner) {
        queueBanner.classList.add("hidden");
      }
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
      chrome.runtime.sendMessage({ type: "LUCERN_CLIP_DISCOVER" }, (reply) => {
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
      chrome.runtime.sendMessage({ type: "LUCERN_CLIP_FLUSH_QUEUE" }, (reply) => {
        flushQueueBtn.disabled = false;
        if (reply && reply.ok) {
          statusMsg.className = "status ok";
          statusMsg.textContent = `Synced ${reply.flushed || 0} queued clip(s).`;
          if (reply.serverUrl) serverInput.value = reply.serverUrl;
        } else {
          statusMsg.className = "status err";
          statusMsg.textContent = (reply && reply.error) || "Could not flush queue.";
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

  clipSubmitBtn.addEventListener("click", () => {
    clipSubmitBtn.disabled = true;
    statusMsg.className = "status";
    statusMsg.textContent = "Sending to Lucern Pocket...";
    chrome.runtime.sendMessage(
      {
        type: "LUCERN_CLIP_INGEST",
        payload: {
          title: titleInput.value.trim(),
          url: urlInput.value.trim(),
          excerpt: excerptInput.value.trim(),
          tags: extraTags,
        },
      },
      (reply) => {
        clipSubmitBtn.disabled = false;
        if (reply && reply.ok) {
          if (reply.serverUrl) serverInput.value = reply.serverUrl;
          statusMsg.className = "status ok";
          const extra = reply.data && reply.data.detected_academic_id
            ? ` (${reply.data.detected_academic_id})`
            : "";
          const flushedNote = reply.flushed ? ` + ${reply.flushed} queued synced` : "";
          statusMsg.textContent = `Clipped to Lucern Pocket${extra}${flushedNote}!`;
        } else if (reply && reply.queued) {
          statusMsg.className = "status ok";
          statusMsg.textContent = reply.error;
        } else {
          statusMsg.className = "status err";
          statusMsg.textContent = (reply && reply.error) || "Clip failed.";
        }
        refreshQueueBadge();
      },
    );
  });
});
