/**
 * Single source of truth for human-readable labels across all registered backend tools.
 *
 * Unknown tools NEVER expose raw `snake_case` internal identifiers; they fall back to
 * an honest localized generic label while technical details remain inspectable on demand.
 */

import { describeProviderTool, type ToolProvider } from "./trace-tools";

export type TranslateFn = (key: string, opts?: Record<string, unknown>) => string;

interface ToolLabelEntry {
  key: string;
  fallbackEn: string;
}

const TOOL_CATALOG: Readonly<Record<string, ToolLabelEntry>> = {
  get_prereq_neighborhood: { key: "traceTools.getPrereqNeighborhood", fallbackEn: "Checking prerequisite concepts" },
  plan_remediation_path: { key: "traceTools.planRemediationPath", fallbackEn: "Planning what to review" },
  search_concept: { key: "traceTools.searchConcept", fallbackEn: "Finding related concepts" },
  show_inline_visual: { key: "traceTools.showInlineVisual", fallbackEn: "Drawing a diagram" },
  visualize_guide: { key: "traceTools.visualizeGuide", fallbackEn: "Choosing a visual explanation" },
  // Textbook reading & locator tools
  read_material: { key: "traceTools.readMaterial", fallbackEn: "Reading textbook pages" },
  search_material: { key: "traceTools.searchMaterial", fallbackEn: "Searching textbook" },
  material_outline: { key: "traceTools.materialOutline", fallbackEn: "Scanning table of contents" },
  view_figure: { key: "traceTools.viewFigure", fallbackEn: "Inspecting figure" },
  reader_goto: { key: "traceTools.readerGoto", fallbackEn: "Locating source page" },
  reader_annotate: { key: "traceTools.readerAnnotate", fallbackEn: "Saving reading annotation" },
  reading_list_tabs: { key: "traceTools.readingListTabs", fallbackEn: "Checking open reading tabs" },
  reading_switch_tab: { key: "traceTools.readingSwitchTab", fallbackEn: "Switching reading tab" },
  reading_fts_search: { key: "traceTools.readingFtsSearch", fallbackEn: "Searching full-text citations" },
  doc_read: { key: "traceTools.docRead", fallbackEn: "Reading document pages" },
  doc_search: { key: "traceTools.docSearch", fallbackEn: "Searching document" },

  // Step-by-step solving & reasoning
  solve_plan: { key: "traceTools.solvePlan", fallbackEn: "Planning solution steps" },
  solve_finish_step: { key: "traceTools.solveFinishStep", fallbackEn: "Completing derivation step" },
  solve_replan: { key: "traceTools.solveReplan", fallbackEn: "Adjusting solution plan" },
  explore_context: { key: "traceTools.exploreContext", fallbackEn: "Gathering problem context" },
  reason: { key: "traceTools.reason", fallbackEn: "Reasoning through details" },
  brainstorm: { key: "traceTools.brainstorm", fallbackEn: "Exploring approaches" },

  // Knowledge bases, literature & web research
  rag: { key: "traceTools.rag", fallbackEn: "Searching knowledge base" },
  kb_files: { key: "traceTools.kbFiles", fallbackEn: "Listing knowledge base files" },
  read_source: { key: "traceTools.readSource", fallbackEn: "Checking original source" },
  knowledge_frontier: { key: "traceTools.knowledgeFrontier", fallbackEn: "Scanning knowledge frontier" },
  paper_search: { key: "traceTools.paperSearch", fallbackEn: "Searching academic papers" },
  preprint: { key: "traceTools.preprint", fallbackEn: "Checking preprints" },
  research_lit: { key: "traceTools.researchLit", fallbackEn: "Reviewing literature" },
  research_audit: { key: "traceTools.researchAudit", fallbackEn: "Auditing citations" },
  web_search: { key: "traceTools.webSearch", fallbackEn: "Searching the web" },
  web_fetch: { key: "traceTools.webFetch", fallbackEn: "Reading web page" },
  github: { key: "traceTools.github", fallbackEn: "Inspecting GitHub repository" },

  // Mastery paths, courses & learning progress
  mastery_assess: { key: "traceTools.masteryAssess", fallbackEn: "Assessing mastery" },
  mastery_build: { key: "traceTools.masteryBuild", fallbackEn: "Building mastery path" },
  mastery_defer_objective: { key: "traceTools.masteryDeferObjective", fallbackEn: "Deferring objective" },
  mastery_grade: { key: "traceTools.masteryGrade", fallbackEn: "Checking your answer" },
  mastery_leave: { key: "traceTools.masteryLeave", fallbackEn: "Closing mastery session" },
  mastery_mode: { key: "traceTools.masteryMode", fallbackEn: "Switching study mode" },
  mastery_new_session: { key: "traceTools.masteryNewSession", fallbackEn: "Starting study session" },
  mastery_note_explained: { key: "traceTools.masteryNoteExplained", fallbackEn: "Recording concept coverage" },
  mastery_open_session: { key: "traceTools.masteryOpenSession", fallbackEn: "Opening study session" },
  mastery_paths: { key: "traceTools.masteryPaths", fallbackEn: "Loading mastery paths" },
  mastery_prepare_lesson: { key: "traceTools.masteryPrepareLesson", fallbackEn: "Preparing lesson" },
  mastery_profile: { key: "traceTools.masteryProfile", fallbackEn: "Checking learner profile" },
  exam_weight_analyzer: { key: "traceTools.examWeightAnalyzer", fallbackEn: "Comparing past exam questions" },
  mastery_quiz: { key: "traceTools.masteryQuiz", fallbackEn: "Preparing practice question" },
  mastery_repair_question: { key: "traceTools.masteryRepairQuestion", fallbackEn: "Refining practice question" },
  mastery_revise: { key: "traceTools.masteryRevise", fallbackEn: "Adjusting learning path" },
  mastery_sessions: { key: "traceTools.masterySessions", fallbackEn: "Loading study sessions" },
  mastery_skip_question: { key: "traceTools.masterySkipQuestion", fallbackEn: "Skipping question" },
  mastery_status: { key: "traceTools.masteryStatus", fallbackEn: "Checking study progress" },
  mastery_switch: { key: "traceTools.masterySwitch", fallbackEn: "Switching waypoint" },
  mastery_topics: { key: "traceTools.masteryTopics", fallbackEn: "Reviewing mastery topics" },
  course_edit: { key: "traceTools.courseEdit", fallbackEn: "Updating course outline" },
  course_handoff: { key: "traceTools.courseHandoff", fallbackEn: "Routing to course studio" },
  course_material: { key: "traceTools.courseMaterial", fallbackEn: "Reading course material" },
  course_overview: { key: "traceTools.courseOverview", fallbackEn: "Reviewing course overview" },
  propose_mastery_course: { key: "traceTools.proposeMasteryCourse", fallbackEn: "Drafting mastery course" },
  propose_study_plan: { key: "traceTools.proposeStudyPlan", fallbackEn: "Drafting study plan" },
  propose_creation: { key: "traceTools.proposeCreation", fallbackEn: "Drafting study artifact" },
  learning_status: { key: "traceTools.learningStatus", fallbackEn: "Checking learning progress" },
  learning_update: { key: "traceTools.learningUpdate", fallbackEn: "Updating learning progress" },

  // Notes, Obsidian, question bank & memory
  note_read: { key: "traceTools.noteRead", fallbackEn: "Reading note" },
  note_suggest: { key: "traceTools.noteSuggest", fallbackEn: "Preparing note suggestion" },
  write_note: { key: "traceTools.writeNote", fallbackEn: "Updating note" },
  search_notes: { key: "traceTools.searchNotes", fallbackEn: "Searching notes" },
  list_notebook: { key: "traceTools.listNotebook", fallbackEn: "Listing notebook items" },
  list_favorites: { key: "traceTools.listFavorites", fallbackEn: "Listing saved items" },
  save_favorite: { key: "traceTools.saveFavorite", fallbackEn: "Saving to notebook" },
  question_bank: { key: "traceTools.questionBank", fallbackEn: "Searching question bank" },
  read_memory: { key: "traceTools.readMemory", fallbackEn: "Checking study memory" },
  write_memory: { key: "traceTools.writeMemory", fallbackEn: "Updating study memory" },
  read_skill: { key: "traceTools.readSkill", fallbackEn: "Loading study guide" },
  obsidian_append: { key: "traceTools.obsidianAppend", fallbackEn: "Appending to Obsidian note" },
  obsidian_backlinks: { key: "traceTools.obsidianBacklinks", fallbackEn: "Checking Obsidian backlinks" },
  obsidian_create_note: { key: "traceTools.obsidianCreateNote", fallbackEn: "Creating Obsidian note" },
  obsidian_links: { key: "traceTools.obsidianLinks", fallbackEn: "Checking Obsidian links" },
  obsidian_list: { key: "traceTools.obsidianList", fallbackEn: "Listing Obsidian notes" },
  obsidian_read: { key: "traceTools.obsidianRead", fallbackEn: "Reading Obsidian note" },
  obsidian_search: { key: "traceTools.obsidianSearch", fallbackEn: "Searching Obsidian vault" },
  obsidian_set_property: { key: "traceTools.obsidianSetProperty", fallbackEn: "Updating Obsidian metadata" },
  obsidian_tags: { key: "traceTools.obsidianTags", fallbackEn: "Checking Obsidian tags" },

  // Workspace, files, computation, media & helpers
  workspace_export: { key: "traceTools.workspaceExport", fallbackEn: "Exporting study file" },
  workspace_list: { key: "traceTools.workspaceList", fallbackEn: "Listing workspace files" },
  workspace_present: { key: "traceTools.workspacePresent", fallbackEn: "Presenting study artifact" },
  workspace_read: { key: "traceTools.workspaceRead", fallbackEn: "Reading workspace file" },
  workspace_search: { key: "traceTools.workspaceSearch", fallbackEn: "Searching workspace files" },
  read_file: { key: "traceTools.readFile", fallbackEn: "Reading file" },
  write_file: { key: "traceTools.writeFile", fallbackEn: "Writing file" },
  edit_file: { key: "traceTools.editFile", fallbackEn: "Editing file" },
  list_dir: { key: "traceTools.listDir", fallbackEn: "Inspecting directory" },
  exec: { key: "traceTools.exec", fallbackEn: "Running calculation" },
  geogebra_analysis: { key: "traceTools.geogebraAnalysis", fallbackEn: "Analyzing geometry figure" },
  submit_visualization: { key: "traceTools.submitVisualization", fallbackEn: "Preparing visualization" },
  visualize: { key: "traceTools.visualize", fallbackEn: "Preparing visualization" },
  math_animator: { key: "traceTools.mathAnimator", fallbackEn: "Preparing math animation" },
  imagegen: { key: "traceTools.imagegen", fallbackEn: "Generating illustration" },
  videogen: { key: "traceTools.videogen", fallbackEn: "Generating explanation clip" },
  inspect_setup: { key: "traceTools.inspectSetup", fallbackEn: "Checking runtime setup" },
  load_tools: { key: "traceTools.loadTools", fallbackEn: "Loading helper tools" },
  cron: { key: "traceTools.cron", fallbackEn: "Updating study reminder" },
  ask_user: { key: "traceTools.askUser", fallbackEn: "Waiting for your reply" },
  consult_subagent: { key: "traceTools.consultSubagent", fallbackEn: "Consulting specialist helper" },
};

export const REGISTERED_TOOL_CATALOG_NAMES: readonly string[] = Object.keys(TOOL_CATALOG);

export function hasHumanToolLabel(toolName: string): boolean {
  const normalized = String(toolName || "").trim().toLowerCase();
  return normalized in TOOL_CATALOG;
}

/**
 * Translate any internal or external provider tool name into calm, learner-facing copy.
 * Never returns raw `snake_case` names for unknown tools.
 */
export function describeTraceTool(
  toolName: string,
  t: TranslateFn,
  options?: {
    args?: Record<string, unknown>;
    provider?: ToolProvider | null;
  },
): string {
  const external = describeProviderTool(
    toolName,
    options?.args,
    options?.provider,
    t,
  );
  if (external) {
    return external.chip ? `${external.verb} · ${external.chip}` : external.verb;
  }

  const normalized = String(toolName || "").trim().toLowerCase();
  const entry = TOOL_CATALOG[normalized];
  if (entry) {
    if (normalized === "read_material" && options?.args?.page != null) {
      return t("traceTools.readMaterialPage", {
        page: String(options.args.page),
        defaultValue: `Reading textbook p.${String(options.args.page)}`,
      });
    }
    return t(entry.key, { defaultValue: entry.fallbackEn });
  }

  return t("traceTools.genericHelper", { defaultValue: "Running helper step" });
}
