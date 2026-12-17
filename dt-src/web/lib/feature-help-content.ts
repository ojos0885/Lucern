export type GuideGroupId = 'start' | 'core' | 'practice' | 'organize' | 'setup' | 'extend';

export interface GuideGroupMeta {
  id: GuideGroupId;
  label: string;
  description: string;
}

export const GUIDE_GROUPS: readonly GuideGroupMeta[] = [
  {
    id: 'start',
    label: 'Getting Started',
    description: 'First-visit walkthrough and core workflow in 3 steps.',
  },
  {
    id: 'core',
    label: 'Core Study & Media',
    description: 'Read textbooks, ask questions with citations, and search across documents.',
  },
  {
    id: 'practice',
    label: 'Practice & Spaced Review',
    description: 'Daily review drills, question bank triage, and spaced repetition.',
  },
  {
    id: 'organize',
    label: 'Notes & Writing',
    description: 'Saved excerpts, study notebooks, and session history.',
  },
  {
    id: 'setup',
    label: 'Models, Network & Appearance',
    description: 'Provider connections, proxy checks, usage stats, and reading themes.',
  },
  {
    id: 'extend',
    label: 'Optional Extensions',
    description: 'Study memory, response styles, and reusable skills.',
  },
];

export interface GuideQuestion {
  question: string;
  answer: string;
}

export interface FeatureGuide {
  id: string;
  group: GuideGroupId;
  title: string;
  intro: string;
  ready: string;
  steps: string[];
  recovery: string;
  href: string;
  action: string;
  example?: string;
  saved?: string;
  costs?: string;
  keywords?: string[];
  questions?: GuideQuestion[];
}

export const FEATURE_GUIDES: FeatureGuide[] = [
  {
    id: 'quickstart',
    group: 'start',
    title: 'Quick start for first-time learners',
    intro: 'New to Lucern? Follow three simple steps—connect a model (or load a free sample pack), open a PDF textbook, and ask grounded questions with automatic review.',
    ready: 'One working model is needed for AI replies. Reading local PDFs, highlighting, and trying built-in sample packs work offline with zero API key.',
    steps: [
      'Step 1 · Connect a Model or Load a Sample Pack: Paste one cloud API key in the setup wizard (or connect an already-running local Ollama / LM Studio), or load a 3-minute offline sample pack right away.',
      'Step 2 · Import Your Own PDF Textbook: Open [[link:/learning/reading/materials|Immersive Reading]] and drop in any PDF or EPUB textbook or paper.',
      'Step 3 · Read, Snip Formulas & Review: Select text or drag to snip any formula to ask AI to explain, save highlights, and review key questions on schedule in Practice.',
    ],
    example: 'Try this first: import a PDF textbook, select a theorem or drag to snip a formula, and ask: "Explain why this step works in plain language, with one concrete numeric example."',
    saved: 'Chat threads, highlights, notebooks, and spaced review schedules are stored locally on your device. Clearing chat history never deletes your imported textbooks or API keys.',
    costs: 'Reading local PDFs, highlighting, switching themes, and practicing saved cards consume zero tokens. Only AI replies, formula OCR, or quiz generation call your configured model.',
    recovery: 'If a network probe reports HTTP 401 on a model endpoint, that green "Usable" verdict means your network reached the server—just verify your API key next. Amber 403/429 or red timeout means switch proxy nodes.',
    href: '/learning/reading/materials',
    action: 'Open Immersive Reading',
    keywords: ['onboarding', 'beginner', 'start', 'tutorial', '401', 'first time', 'lucern'],
    questions: [
      {
        question: 'Can I try Lucern before entering an API key?',
        answer: 'Yes. Open the Free Sample Pack tab in the setup wizard to load a 3-page sample PDF and 3 paired practice drills locally, and remove them in one click anytime.',
      },
      {
        question: 'Should I import a PDF into Immersive Reading or Knowledge Bases?',
        answer: 'Use Immersive Reading for single-book study with side-by-side highlights and page citations. Create a Knowledge Base only when you need cross-document search across many papers or handouts.',
      },
    ],
  },
  {
    id: 'materials',
    group: 'core',
    title: 'Textbooks & immersive reading',
    intro: 'Study PDFs, EPUBs, and web articles side-by-side with page-cited AI explanations, area formula snips, highlights, and pinned diagrams.',
    ready: 'Have a PDF, EPUB, or article ready to drop into the [[link:/learning/reading/materials|Material Library]].',
    steps: [
      'Import PDFs or EPUBs into the [[link:/learning/reading/materials|Material Library]] and group related files into Reading Collections.',
      'Inside the reader, select text to highlight or ask AI, or click the Scissors icon (or hold Alt + drag) to snip any formula or figure to Ask AI, Pin Figure, Mask & Memorize, or Create Practice Card.',
      'For scanned image-only PDFs, click the 1-click page OCR banner or use Area Snip directly on the specific problem you want solved.',
    ],
    example: 'Open a probability PDF, snip a tricky Bayes formula with the Scissors tool, and click "Ask AI to Explain" to see a step-by-step intuitive breakdown.',
    saved: 'Uploaded PDFs/EPUBs and all reader highlights persist in your local library even if you clear chat history.',
    costs: 'Reading PDFs, highlighting, pinning figures, and toggling dark ink are free. AI explanations and scanned-page OCR use your configured model.',
    recovery: 'If a scanned PDF has no selectable text layer, use the Scissors Area Snip tool or enable Document Parsing in Settings -> Document Parsing.',
    href: '/learning/reading/materials',
    action: 'Open textbooks & reading',
    keywords: ['pdf', 'epub', 'highlight', 'reader', 'ink', 'collections', 'snip', 'ocr'],
    questions: [
      {
        question: 'What is the difference between Reading Collections and Material Library?',
        answer: 'Material Library lists every raw file and webpage in your workspace; Collections group related files into one study desk with shared reading sessions.',
      },
    ],
  },
  {
    id: 'chat',
    group: 'core',
    title: 'Ask and learn in Chat',
    intro: 'Reference textbooks or notes with @, pick the study mode that fits your question, and explore follow-ups in side threads without cluttering your main dialogue.',
    ready: 'Confirm your active model is connected and attach or @-mention the textbook, knowledge base, or note you want grounded answers from.',
    steps: [
      'Type @ or use the source picker in the composer to attach a textbook, knowledge base, or note, and point to the exact chapter, formula, or step that feels unclear.',
      'Choose a mode—Chat, Solve, Guided Follow-up, Smart Quiz, Deep Research, or Visualize—then send your prompt and follow live progress.',
      'Click citation pills to jump straight to the exact source page, highlight any sentence in a reply to ask a side follow-up, or save key explanations to Notebooks.',
    ],
    example: 'Attach your linear algebra PDF, switch to Guided Follow-up mode, and ask: "Walk me through why orthogonal matrices preserve inner products—ask me one check question first."',
    saved: 'Conversations and side follow-up threads save automatically in your active workspace and can be reopened anytime from the sidebar or Chat History.',
    costs: 'Each sent prompt, regeneration, or side follow-up spends tokens on the selected model. Reading past threads is free.',
    recovery: 'If a reply is still streaming when you switch pages, click the live running-task pill in the top header to jump back instead of sending a duplicate request.',
    href: '/chat',
    action: 'Open Chat',
    keywords: ['citation', 'ask', 'pdf page', 'mode', 'solve', 'quiz', 'research', 'visualize', '@'],
    questions: [
      {
        question: 'How do response styles work in Chat?',
        answer: 'A response style adjusts tone, structure, and derivation depth inside regular Chat without changing your underlying workspace or materials.',
      },
    ],
  },
  {
    id: 'knowledge',
    group: 'core',
    title: 'Knowledge bases & retrieval',
    intro: 'Index multi-document collections—papers, slides, or linked local folders—so Chat and Reading can retrieve cited passages across files.',
    ready: 'Configure a working Embedding model in [[link:/settings/llm|Settings -> Models & Providers]] before building a vector Knowledge Base.',
    steps: [
      'Open [[link:/knowledge-bases|Knowledge Bases]], create a collection for your subject, and upload documents or link a local folder for one-click sync.',
      'Wait for document parsing and embedding slices to reach Ready status so physical page citations resolve accurately.',
      'Attach the Knowledge Base in Chat (@) whenever a question spans multiple documents.',
    ],
    example: 'Build an "Operating Systems" Knowledge Base from lecture slides and lab manuals, then ask Chat to compare page-replacement policies across both sources.',
    saved: 'Raw files, index versions, and chunk metadata persist locally until deleted; removing a Knowledge Base never deletes past chats.',
    costs: 'Browsing files is free. Building or syncing an index calls your Embedding model, and querying it in Chat uses LLM tokens.',
    recovery: 'If switching Embedding models triggers a dimension mismatch warning, open the Index Versions tab on that Knowledge Base and run Reindex.',
    href: '/learning/reading/materials?view=packs',
    action: 'Open knowledge center',
    keywords: ['rag', 'embedding', 'index', 'kb', 'search', 'folder sync'],
  },
  {
    id: 'practice',
    group: 'practice',
    title: 'Daily practice & spaced review',
    intro: 'Strengthen long-term recall with due review queues, 3-question warmups, and spreadsheet or Anki imports.',
    ready: 'Questions created from Reading, Chat, sample packs, or imported from CSV/Markdown/Anki automatically populate your review queue.',
    steps: [
      'Open [[link:/learning/practice|Practice]] to start due spaced reviews, launch a 3-question warmup, or import CSV/Markdown/JSON and Anki .apkg decks.',
      'Use Subject Diagnosis and Attempt History to inspect misconception patterns, handwriting steps, and launch targeted module drills.',
      'Use Export / Redo Worksheet to filter by textbook or topic, print clean A4 math worksheets, or export Anki .apkg decks.',
    ],
    example: 'Import a 20-question chapter sheet in Practice, complete a quick 5-question session, and revisit missed items right from their linked textbook pages.',
    saved: 'Every attempt, hint level used, and next review due date is recorded locally in your Question Bank.',
    costs: 'Practicing saved or imported questions with built-in answers is free; AI grading of open-ended answers uses your configured model.',
    recovery: 'If an AI-generated explanation disagrees with your textbook convention, open the linked source passage and edit the entry in Question Bank.',
    href: '/learning/practice',
    action: 'Open practice',
    keywords: ['quiz', 'drill', 'questions', 'grading', 'import', 'warmup', 'anki'],
  },
  {
    id: 'review',
    group: 'practice',
    title: 'Question bank and mistake review',
    intro: 'Triage, categorize, and revisit every saved or missed question with four-state mastery evidence (Independent, Used Hints, Answer Revealed, Unmastered).',
    ready: 'Saved quiz items from Reading, Chat, and Practice gather automatically in [[link:/learning/practice|Question Bank]].',
    steps: [
      'Filter the bank by Wrong, Unresolved, Bookmarked, Uncategorized, or Mastery Evidence state to isolate genuine weak points.',
      'Re-solve the stem before expanding the answer block, and click the evidence pill to see attempts, hint usage, and last review time.',
      'File related questions into custom categories or select a batch to launch a focused re-test session.',
    ],
    example: 'Filter Question Bank to "Unresolved" + "Used hints", select 5 calculus mistakes, file them into "Integration Traps", and re-practice them.',
    saved: 'Categories, bookmarks, resolved flags, and attempt evidence remain locally in your workspace Question Bank.',
    costs: 'Filtering, categorizing, and reading stored explanations make zero model calls.',
    recovery: 'If a filtered view looks empty, reset the state filter back to "All" to see questions across all evidence states.',
    href: '/learning/practice',
    action: 'Open question bank',
    keywords: ['mistakes', 'spaced repetition', 'categories', 'wrong questions', 'evidence'],
  },
  {
    id: 'notes',
    group: 'organize',
    title: 'Notebooks & saved excerpts',
    intro: 'Collect verbatim chat answers and reading excerpts into organized notebooks with clickable links back to the original page or conversation.',
    ready: 'Works completely offline—bookmark any passage in Reading or reply in Chat to start building your notebooks.',
    steps: [
      'Bookmark any helpful explanation in Chat or Immersive Reading to save it verbatim into [[link:/notebooks|Notebooks]] with a link back to its source.',
      'Search across notebooks or filter records inside Notebooks, and export any notebook as clean Markdown in one click.',
      'Reopen past sessions anytime from [[link:/space/chat-history|Chat History]] without re-sending prompts.',
    ],
    example: 'Save three tricky theorem counterexamples from Chat into a "Calculus Counterexamples" notebook, then export Markdown before exams.',
    saved: 'Notebooks and Chat History are saved locally per workspace and stay separate across workspaces.',
    costs: 'Saving, searching, moving, and exporting Notebooks consume zero model tokens.',
    recovery: 'If you cannot find a saved note, check whether it was saved under another workspace or clear the active search filter.',
    href: '/notebooks',
    action: 'Open Notebooks',
    keywords: ['favorites', 'notebooks', 'chat history', 'bookmarks', 'excerpts'],
  },
  {
    id: 'models',
    group: 'setup',
    title: 'Models, API keys and network proxy',
    intro: 'Connect cloud LLM, Embedding, and Speech providers (or local Ollama / LM Studio), configure local proxies, and read network probe verdicts accurately.',
    ready: 'Prepare an API key from a supported provider (such as SiliconFlow, Zhipu, DeepSeek, OpenAI, or Gemini), a custom OpenAI-compatible relay, or a running local Ollama / LM Studio instance.',
    steps: [
      'Open [[link:/settings/llm|Settings -> Models & Providers]] to paste your API key, fetch available models, test connectivity, and pick active defaults.',
      'If model hosts require a proxy, open [[link:/settings/network|Settings -> Network & Proxy]], select Direct or Local Proxy (with one-click port detection), and click "Test current connection".',
      'Read both HTTP status and the colored verdict: 2xx/3xx/405 and keyless LLM HTTP 401 show Green (Usable: route reached the API host); 403/404/429 show Amber (Restricted); 407/451/5xx or timeout show Red (Unavailable).',
    ],
    example: 'Seeing "HTTP 401" on SiliconFlow during an unauthenticated Network Test shows a green Usable badge—because the probe sends no key, 401 proves your network reached SiliconFlow; next save your key in Providers.',
    saved: 'API keys, proxy rules, and default model assignments are stored locally in your account configuration, separate from chat records.',
    costs: 'Saving keys, fetching model lists, and running unauthenticated network reachability probes cost zero tokens; clicking "Verify model" sends one tiny test completion.',
    recovery: 'If network reachability is green but model verification fails, check your remaining provider balance, exact model ID, and whether Base URL already ends with /v1.',
    href: '/settings/llm',
    action: 'Open model & network settings',
    keywords: ['api key', 'proxy', 'network', '401', '403', 'embedding', 'siliconflow', 'deepseek', 'ollama', 'connections'],
    questions: [
      {
        question: 'Why did my Network Test say HTTP 401 or 403—can I use the connection?',
        answer: 'Because Network Test intentionally sends no API key, HTTP 401 from an LLM endpoint turns Green (Usable: your route reached the provider auth gate—next test with your key in Providers). HTTP 403 or 429 turns Amber (Restricted: region/WAF block or rate limit; switch proxy nodes).',
      },
      {
        question: 'Where should I enter an API key safely?',
        answer: 'Only enter API keys inside the setup wizard or [[link:/settings/llm|Settings -> Models & Providers]]. Never paste secret keys into chat prompts or notes.',
      },
    ],
  },
  {
    id: 'billing',
    group: 'setup',
    title: 'Usage analytics, token heatmap & costs',
    intro: 'Inspect annual token KPIs, your daily token heatmap, per-model latency (TTFT/TPS), and distinguish measured spend from personal budget estimates.',
    ready: 'Token telemetry populates automatically from your very first local or cloud model call.',
    steps: [
      'Open [[link:/settings/usage|Settings -> Usage & Costs]] to view annual input/output/reasoning token totals, your daily activity heatmap, and per-model speed metrics.',
      'Expand Cost & Study Duration Estimates when you want to compare provider balance snapshots against manual unit-price estimates and set monthly budget alerts.',
      'Spot token-heavy workflows early and assign lighter models to background microtasks in Task Models.',
    ],
    example: 'Check your Usage heatmap after an exam week to review total tokens by model, inspect TTFT/TPS latency, and export a JSON billing record if needed.',
    saved: 'Token usage logs and budget policies stay preserved independently even when you delete old chat threads.',
    costs: 'Viewing usage charts, heatmaps, and cost breakdowns makes zero API calls; missing unit prices are labeled transparently rather than guessed.',
    recovery: 'If estimated remaining study hours show as unavailable, enter or refresh model unit prices and a reference balance inside the billing drawer.',
    href: '/settings/usage',
    action: 'Open usage & costs',
    keywords: ['tokens', 'cost', 'budget', 'price', 'usage', 'heatmap', 'ttft', 'tps'],
  },
  {
    id: 'settings',
    group: 'setup',
    title: 'Appearance and studio settings',
    intro: 'Choose between two themes, warm paper and dark, and adjust fonts, scale, and local backups.',
    ready: 'Every appearance and typography change previews live and can be switched anytime from Settings or the top-header palette menu.',
    steps: [
      'Open [[link:/settings/appearance|Settings -> Appearance]] to choose warm paper, dark, or follow the system appearance.',
      'Tune Interface Font (Sans-serif vs Book Serif), UI Scale (90%–115%), Learning Text Size, and Code Block syntax themes with live preview.',
      'Use [[link:/settings/data-migration|Settings -> Backup & Export]] anytime for full local backups or migrating to another computer.',
    ],
    example: 'For evening reading, select the dark theme and increase the learning text size until the page is comfortable to read.',
    saved: 'Theme, font, scale, and language settings apply immediately across the entire client without touching your study data.',
    costs: 'All appearance, layout, Zen mode, and workspace settings run locally at zero token cost.',
    recovery: 'Press Esc anytime to exit Zen Focus mode if the sidebar is tucked away, or reset UI scale to 100% in Appearance if panels feel zoomed.',
    href: '/settings/appearance',
    action: 'Open appearance settings',
    keywords: ['theme', 'warm paper', 'dark mode', 'language', 'font', 'scale', 'zen', 'backup'],
  },
  {
    id: 'memory',
    group: 'extend',
    title: 'Transparent study memory',
    intro: 'Inspect and edit how Lucern remembers your study preferences and weak points in transparent local Markdown documents.',
    ready: 'Optional—works automatically as you study, or open [[link:/memory|Memory Workbench]] anytime to read and edit your notes directly.',
    steps: [
      'Open [[link:/memory|Memory Workbench]] to inspect per-module study notes and your overall learner summary.',
      'Edit or delete any outdated preference directly in plain Markdown; explicit instructions in your current chat prompt always take top priority.',
      'Adjust memory budgets or turn automatic updates off anytime in Settings -> Memory.',
    ],
    example: 'Open Memory Workbench to remove an outdated preference (e.g. "keep answers ultra-short") when you switch to deep exam derivations.',
    saved: 'All memory documents are stored locally as plain Markdown files—never an opaque black box.',
    costs: 'Reading and editing memory notes are free; running automatic consolidation calls your configured memory model.',
    recovery: 'If the assistant follows an outdated habit, delete that bullet in [[link:/memory|Memory Workbench]] to reset it immediately.',
    href: '/memory',
    action: 'Open memory workbench',
    keywords: ['memory', 'preferences', 'habits'],
  },
  {
    id: 'personas',
    group: 'extend',
    title: 'Response styles and role library',
    intro: 'Save reusable tone, depth, and explanation presets to switch how Lucern responds on demand inside Chat.',
    ready: 'Optional feature—skip until you want a dedicated Socratic, concise, or bilingual teaching style.',
    steps: [
      'Browse built-in presets or create a custom style specifying tone, answer structure, and formula detail.',
      'Select your saved style from the Chat composer’s Preferences -> Response Style menu (choose Default to reset).',
      'Toggle "Keep this style" to stick across the conversation, or leave it off for a single reply.',
    ],
    example: 'Create a "Socratic Hint" style that asks two guiding questions first, and enable it only when tackling proof exercises.',
    saved: 'Custom styles belong to your account and stay reusable across workspaces; built-in presets stay read-only.',
    costs: 'Saving and picking styles make zero calls; only active instruction tokens inside chat prompts are counted.',
    recovery: 'Reset the response style back to Default inside the Chat composer if a custom preset feels too verbose or strict.',
    href: '/space/personas',
    action: 'Open style library',
    keywords: ['tone', 'style', 'preset', 'socratic', 'role'],
  },
];
