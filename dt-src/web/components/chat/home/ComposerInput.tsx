"use client";

import dynamic from "next/dynamic";
import {
  forwardRef,
  lazy,
  memo,
  Suspense,
  useCallback,
  useEffect,
  useId,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, Bot, Check, Languages, Sparkles, UserRound, X } from "lucide-react";
import type { ChatSpaceSelectionCounts } from "@/components/chat/space/ChatSpaceMenu";
import {
  COGNITIVE_LENS_DESCRIPTORS,
  slashCommandToLensId,
  type ComposerSlashCommand,
} from "@/features/pedagogy/model/lenses";
import type { CognitiveLensId } from "@/features/pedagogy/model/types";

const ChatSpaceMenu = dynamic(
  () => import("@/components/chat/space/ChatSpaceMenu"),
  { ssr: false },
);
import { MathSlashPopup } from "@/components/common/math/MathSlashPopup";
import type { InlineMathEditorHandle } from "@/components/common/math/InlineMathEditor";
import { agentGlyph } from "@/components/agents/agent-icons";
import { shouldSubmitOnEnter } from "@/lib/composer-keyboard";
import {
  applyMathInsertion,
  applyMathSlashCompletion,
  applyRawLatexInsertion,
  extractMathExpressions,
  getClosedValidMathExpressions,
  hasMathCandidate,
  jumpNextMathSlot,
  loadRecentMathIds,
  matchMathSlashQuery,
  recordRecentMathId,
  wrapSelectionWithDollar,
  type MathInsertMode,
  type MathSlashMatch,
  type MathSymbolItem,
} from "@/lib/math-input";

const InlineMathEditor = lazy(() =>
  import("@/components/common/math/InlineMathEditor").then((mod) => ({
    default: mod.InlineMathEditor,
  })),
);
import type { MathFormulaEditTarget } from "@/components/common/math/MathSymbolPalette";
import { useAutoSizedTextarea } from "@/lib/use-auto-sized-textarea";
import { useImeComposing } from "@/lib/use-ime-composing";
import { ComposerLead, type LeadToken } from "./ComposerLead";

/** The lead strip overhangs by its tokens' own padding; text starts a gap after it. */
const LEAD_BLEED = 6;
const LEAD_GAP = 4;

interface ComposerInputProps {
  textareaRef: RefObject<HTMLTextAreaElement | null>;
  disabled?: boolean;
  isVisualizeMode: boolean;
  isStreaming?: boolean;
  // When true, parent has attachments/references queued and will accept a
  // send even if the text body is empty. Without this, Enter would silently
  // do nothing for an attachment-only message.
  canSendEmpty: boolean;
  onSend: (content: string) => boolean | void;
  onInputChange: (content: string) => void;
  onPaste: (e: React.ClipboardEvent) => void;
  selectedCounts: ChatSpaceSelectionCounts;
  /**
   * Hide the Knowledge entry in the @ menu. Knowledge now lives in the
   * toolbar KnowledgeSelector chip, so this is currently always false —
   * kept as a prop in case a surface wants the @ entry back.
   */
  knowledgeAvailable: boolean;
  /** Hide the Persona entry (main chat: persona has its own selector). */
  personaAvailable: boolean;
  /**
   * Connected subagents selectable via the ``@`` mention. When provided, ``@``
   * opens an agent picker (the main-chat behavior) instead of the Space menu;
   * surfaces that omit this (e.g. the quiz follow-up) keep the Space menu on @.
   */
  connectedAgents?: { name: string; kind?: string }[];
  selectedAgent?: string | null;
  onSelectAgent?: (name: string | null) => void;
  onSelectAttach: () => void;
  onSelectKnowledge?: () => void;
  onSelectNotebookPicker: () => void;
  onSelectBookPicker: () => void;
  onSelectReadingPicker?: () => void;
  onSelectHistoryPicker: () => void;
  onSelectQuestionBankPicker: () => void;
  onSelectPersonaPicker: () => void;
  onSelectMemoryPicker: () => void;
  /**
   * Opens the session persona selector from `/persona`. Surfaces without
   * session personas (e.g. quiz follow-up) omit this command.
   */
  onOpenPersonaSelector?: () => void;
  /** Current conversation's reply-language choice. Null follows the account default. */
  replyLanguageOverride?: string | null;
  replyLanguageOptions?: readonly { value: string; label: string }[];
  replyLanguageDefaultLabel?: string;
  replyLanguageDisabled?: boolean;
  onReplyLanguageChange?: (value: string) => void;
  languagePickerBelow?: boolean;
  /**
   * Override the default placeholder. When unset, falls back to the
   * main chat ("How can I help you today?") / visualize defaults.
   */
  placeholder?: string;
  /**
   * A line Tab accepts into the empty composer.
   *
   * The mastery study screen offers a question the learner could ask; reading
   * it and then retyping it is exactly the work the offer was meant to save,
   * so Tab takes it. Only while the composer is empty — past the first
   * character the learner is writing their own question, and stealing Tab
   * there would break moving focus out of the box.
   */
  placeholderCompletion?: string;
  /**
   * Minimum textarea height in pixels. The auto-sized hook grows the
   * textarea past this as the user types. Bumped on the empty-state
   * composer so the resting box looks inviting rather than crammed.
   */
  minHeight?: number;
  /**
   * What this message uses — skills and connectors from the tray — written
   * at the start of the text. Backspace at the very start marks the last
   * one, and a second Backspace removes it.
   */
  lead?: LeadToken[];
  onToggleMathPalette?: () => void;
  onEditMathFormula?: (target: MathFormulaEditTarget) => void;
  /** One-turn cognitive lens selected via `/analogy`, `/steelman`, `/stakes`, or `/diagram`. */
  pendingLens?: CognitiveLensId | null;
  onSelectLens?: (lens: CognitiveLensId | null) => void;
  /** Opens the inline Side-Quest pane when invoked via `/side`. */
  onTriggerSideQuest?: () => void;
}

export interface ComposerInputHandle {
  clear: () => void;
  focusComposer?: () => void;
  getValue: () => string;
  /**
   * Programmatically replace the textarea contents (used by the
   * ``AskUserOptions`` chip click handler — picks an option, prefills
   * the composer, leaves it to the user to edit/send rather than
   * auto-firing the message).
   */
  setValue: (value: string) => void;
  insertMathItem?: (
    item: MathSymbolItem,
    options?: { mode?: MathInsertMode; forceBlock?: boolean },
  ) => void;
  insertRawLatex?: (
    latex: string,
    options?: {
      forceBlock?: boolean;
      replaceRange?: { start: number; end: number } | null;
    },
  ) => void;
}

export function shouldOpenAtPopup(value: string, cursorPos: number): boolean {
  const prefix = value.slice(0, cursorPos);
  return /(^|\s)@[^\s]*$/.test(prefix);
}

export function stripTrailingAtMention(value: string): string {
  return value.replace(/(^|\s)@[^\s]*$/, "$1").replace(/\s+$/, "");
}

/** The text typed after a trailing ``@`` (the agent-mention query), or "". */
export function atMentionQuery(value: string, cursorPos: number): string {
  const match = /(^|\s)@([^\s]*)$/.exec(value.slice(0, cursorPos));
  return match ? match[2] : "";
}

type SlashCommand = ComposerSlashCommand;

/** Slash commands only match at the start of the composer. */
export function matchingSlashCommands(
  value: string,
  cursorPos: number,
  enabled: readonly SlashCommand[] = [
    "persona",
    "language",
    "analogy",
    "steelman",
    "stakes",
    "diagram",
  ],
): SlashCommand[] {
  const match = /^\/([a-z]*)$/i.exec(value.slice(0, cursorPos));
  if (!match) return [];
  const query = match[1].toLowerCase();
  return enabled.filter((command) => command.startsWith(query));
}

export function shouldOpenSlashPopup(
  value: string,
  cursorPos: number,
): boolean {
  return matchingSlashCommands(value, cursorPos).length > 0;
}

export const ComposerInput = memo(
  forwardRef<ComposerInputHandle, ComposerInputProps>(function ComposerInput(
    {
      textareaRef,
      disabled = false,
      isVisualizeMode,
      isStreaming = false,
      canSendEmpty,
      onSend,
      onInputChange,
      onPaste,
      selectedCounts,
      knowledgeAvailable,
      personaAvailable,
      connectedAgents = [],
      selectedAgent = null,
      onSelectAgent,
      onSelectAttach,
      onSelectKnowledge,
      onSelectNotebookPicker,
      onSelectBookPicker,
      onSelectReadingPicker,
      onSelectHistoryPicker,
      onSelectQuestionBankPicker,
      onSelectPersonaPicker,
      onSelectMemoryPicker,
      onOpenPersonaSelector,
      replyLanguageOverride = null,
      replyLanguageOptions = [],
      replyLanguageDefaultLabel = "English",
      replyLanguageDisabled = false,
      onReplyLanguageChange,
      languagePickerBelow = false,
      placeholder,
      placeholderCompletion,
      minHeight = 28,
      lead = [],
      onToggleMathPalette,
      onEditMathFormula,
      pendingLens = null,
      onSelectLens,
      onTriggerSideQuest,
    },
    ref,
  ) {
    const { t } = useTranslation();
    const [input, setInput] = useState("");
    const [cursorPos, setCursorPos] = useState(0);
    const [leadWidth, setLeadWidth] = useState(0);
    const [armed, setArmed] = useState(false);
    const [scrolled, setScrolled] = useState(false);
    const indent = lead.length && leadWidth ? leadWidth - LEAD_BLEED + LEAD_GAP : 0;
    const [showAtPopup, setShowAtPopup] = useState(false);
    const [showSlashPopup, setShowSlashPopup] = useState(false);
    const [slashCommands, setSlashCommands] = useState<SlashCommand[]>([]);
    const [activeSlashIndex, setActiveSlashIndex] = useState(0);
    const [showLanguagePopup, setShowLanguagePopup] = useState(false);
    const [activeLanguageIndex, setActiveLanguageIndex] = useState(0);
    const [mathSlashMatch, setMathSlashMatch] = useState<MathSlashMatch | null>(null);
    const [activeMathSlashIndex, setActiveMathSlashIndex] = useState(0);
    const [atQuery, setAtQuery] = useState("");
    const slashListId = useId();
    const languageListId = useId();
    const mathSlashListId = useId();
    const availableSlashCommands = useMemo<SlashCommand[]>(() => [
      ...(onOpenPersonaSelector ? ["persona" as const] : []),
      ...(onReplyLanguageChange && !replyLanguageDisabled ? ["language" as const] : []),
      ...(onSelectLens
        ? (["analogy", "steelman", "stakes", "diagram"] as const)
        : []),
      ...(onTriggerSideQuest ? ["side" as const] : []),
    ], [
      onOpenPersonaSelector,
      onReplyLanguageChange,
      onSelectLens,
      onTriggerSideQuest,
      replyLanguageDisabled,
    ]);
    const languageChoices = useMemo(() => [
      {
        value: "",
        label: `${t("Account default")} (${replyLanguageDefaultLabel})`,
      },
      ...replyLanguageOptions,
    ], [replyLanguageDefaultLabel, replyLanguageOptions, t]);
    // Main chat passes ``onSelectAgent`` → ``@`` picks a connected agent. Other
    // surfaces (quiz follow-up) omit it and keep the @ Space menu.
    const agentMentionMode = Boolean(onSelectAgent);
    const filteredAgents = useMemo(
      () =>
        agentMentionMode
          ? connectedAgents.filter((agent) =>
              agent.name.toLowerCase().includes(atQuery.toLowerCase()),
            )
          : [],
      [agentMentionMode, atQuery, connectedAgents],
    );

    // Latest text mirrored into a ref by the change handlers (never updated
    // during render). The @space handlers and the imperative handle read
    // from this ref so their identities stay stable across keystrokes,
    // letting `memo` on ChatSpaceMenu actually skip re-renders when
    // `showAtPopup` doesn't change.
    const inputRef = useRef("");
    const cursorPosRef = useRef(0);
    const inlineEditorRef = useRef<InlineMathEditorHandle | null>(null);
    const inlineContainerRef = useRef<HTMLDivElement | null>(null);
    const { isComposingRef, onCompositionStart, onCompositionEnd } =
      useImeComposing();
    // Helper that always updates state and ref together so they can't drift.
    const setInputBoth = useCallback((value: string) => {
      inputRef.current = value;
      setInput(value);
    }, []);

    const setCursorBoth = useCallback((pos: number) => {
      cursorPosRef.current = pos;
      setCursorPos(pos);
    }, []);

    const getActiveSelection = useCallback((): { start: number; end: number } => {
      const current = inputRef.current;
      if (getClosedValidMathExpressions(current).length > 0 && inlineEditorRef.current) {
        return inlineEditorRef.current.getSelection();
      }
      const el = textareaRef.current;
      const start = el?.selectionStart ?? cursorPosRef.current ?? current.length;
      const end = el?.selectionEnd ?? start;
      return { start, end };
    }, [textareaRef]);

    const applyMathResult = useCallback(
      (res: { value: string; selectionStart: number; selectionEnd: number }) => {
        setInputBoth(res.value);
        onInputChange(res.value);
        setCursorBoth(res.selectionEnd);
        setMathSlashMatch(null);
        if (getClosedValidMathExpressions(res.value).length > 0) {
          requestAnimationFrame(() => {
            inlineEditorRef.current?.focusAt(res.selectionEnd);
          });
          return;
        }
        const el = textareaRef.current;
        if (el) {
          requestAnimationFrame(() => {
            el.focus();
            el.setSelectionRange(res.selectionStart, res.selectionEnd);
          });
        }
      },
      [onInputChange, setCursorBoth, setInputBoth, textareaRef],
    );

    useImperativeHandle(
      ref,
      () => ({
        clear: () => {
          setInputBoth("");
          onInputChange("");
          setCursorBoth(0);
          setMathSlashMatch(null);
        },
        focusComposer: () => {
          const current = inputRef.current;
          if (getClosedValidMathExpressions(current).length > 0 && inlineEditorRef.current) {
            inlineEditorRef.current.focusAt(cursorPosRef.current || current.length);
            return;
          }
          textareaRef.current?.focus();
        },
        getValue: () => inputRef.current,
        setValue: (value: string) => {
          const text = value ?? "";
          setInputBoth(text);
          onInputChange(text);
          setCursorBoth(text.length);
          setMathSlashMatch(null);
          if (getClosedValidMathExpressions(text).length > 0) {
            requestAnimationFrame(() => {
              inlineEditorRef.current?.focusAt(text.length);
            });
            return;
          }
          // Focus + move caret to the end so the user can immediately
          // edit or press Enter to send.
          const el = textareaRef.current;
          if (el) {
            requestAnimationFrame(() => {
              el.focus();
              el.setSelectionRange(text.length, text.length);
            });
          }
        },
        insertMathItem: (item, options) => {
          const current = inputRef.current;
          const { start, end } = getActiveSelection();
          const res = applyMathInsertion(current, start, end, item, options);
          applyMathResult(res);
        },
        insertRawLatex: (latex, options) => {
          const current = inputRef.current;
          const { start, end } = getActiveSelection();
          const res = applyRawLatexInsertion(current, start, end, latex, options);
          applyMathResult(res);
        },
      }),
      [applyMathResult, getActiveSelection, setCursorBoth, setInputBoth, onInputChange, textareaRef],
    );

    useAutoSizedTextarea(textareaRef, input, { min: minHeight, max: 200 });

    const updateSlashPopup = useCallback((value: string, cursorPos: number) => {
      if (!value.startsWith("/")) {
        setSlashCommands((prev) => (prev.length === 0 ? prev : []));
        setShowSlashPopup(false);
        setShowLanguagePopup(false);
        return;
      }
      const matches = matchingSlashCommands(value, cursorPos, availableSlashCommands);
      setSlashCommands((prev) =>
        prev.length === matches.length && prev.every((item, idx) => item === matches[idx])
          ? prev
          : matches,
      );
      setActiveSlashIndex(0);
      setShowSlashPopup(matches.length > 0);
      setShowLanguagePopup(false);
    }, [availableSlashCommands]);

    const syncDraftState = useCallback(
      (value: string, nextCursorPos: number) => {
        const hadClosedMath =
          hasMathCandidate(inputRef.current) &&
          getClosedValidMathExpressions(inputRef.current).length > 0;
        const willHaveClosedMath =
          hasMathCandidate(value) &&
          getClosedValidMathExpressions(value).length > 0;
        setArmed(false);
        setInputBoth(value);
        onInputChange(value);
        setCursorBoth(nextCursorPos);
        const atOpen = value.includes("@") && shouldOpenAtPopup(value, nextCursorPos);
        setShowAtPopup(atOpen);
        setAtQuery(atOpen ? atMentionQuery(value, nextCursorPos) : "");
        updateSlashPopup(value, nextCursorPos);
        if (value.includes("\\")) {
          const mathMatch = matchMathSlashQuery(
            value,
            nextCursorPos,
            loadRecentMathIds(),
          );
          setMathSlashMatch(mathMatch);
          setActiveMathSlashIndex(0);
        } else {
          setMathSlashMatch((prev) => (prev === null ? prev : null));
        }

        if (!hadClosedMath && willHaveClosedMath) {
          requestAnimationFrame(() => {
            inlineEditorRef.current?.focusAt(cursorPosRef.current);
          });
        }
      },
      [onInputChange, setCursorBoth, setInputBoth, updateSlashPopup],
    );

    const handleInputChange = useCallback(
      (e: React.ChangeEvent<HTMLTextAreaElement>) => {
        const value = e.target.value;
        const nextCursorPos = e.target.selectionStart ?? value.length;
        syncDraftState(value, nextCursorPos);
      },
      [syncDraftState],
    );

    const handleTextareaClick = useCallback(
      (e: React.MouseEvent<HTMLTextAreaElement>) => {
        const target = e.currentTarget;
        const nextCursorPos = target.selectionStart ?? target.value.length;
        setCursorBoth(nextCursorPos);
        const atOpen = shouldOpenAtPopup(target.value, nextCursorPos);
        setShowAtPopup(atOpen);
        setAtQuery(atOpen ? atMentionQuery(target.value, nextCursorPos) : "");
        updateSlashPopup(target.value, nextCursorPos);
        setMathSlashMatch(
          matchMathSlashQuery(
            target.value,
            nextCursorPos,
            loadRecentMathIds(),
          ),
        );
      },
      [setCursorBoth, updateSlashPopup],
    );

    const handleSelectMathSlashItem = useCallback(
      (item: MathSymbolItem) => {
        const current = inputRef.current;
        const { end: pos } = getActiveSelection();
        recordRecentMathId(item.id);
        const res = applyMathSlashCompletion(current, pos, item);
        applyMathResult(res);
      },
      [applyMathResult, getActiveSelection],
    );

    const handleSelectSlashCommand = useCallback((command: SlashCommand) => {
      // Command text is never part of the message sent to the model.
      setInputBoth("");
      onInputChange("");
      setShowSlashPopup(false);
      setSlashCommands([]);
      if (command === "persona") {
        onOpenPersonaSelector?.();
        return;
      }
      if (command === "side") {
        onTriggerSideQuest?.();
        textareaRef.current?.focus();
        return;
      }
      const lens = slashCommandToLensId(command);
      if (lens) {
        onSelectLens?.(lens);
        textareaRef.current?.focus();
        return;
      }
      const selectedIndex = languageChoices.findIndex(
        (choice) => choice.value === (replyLanguageOverride ?? ""),
      );
      setActiveLanguageIndex(Math.max(0, selectedIndex));
      setShowLanguagePopup(true);
      textareaRef.current?.focus();
    }, [
      setInputBoth,
      onInputChange,
      onOpenPersonaSelector,
      onTriggerSideQuest,
      onSelectLens,
      languageChoices,
      replyLanguageOverride,
      textareaRef,
    ]);

    const handleSelectReplyLanguage = useCallback((value: string) => {
      setShowLanguagePopup(false);
      onReplyLanguageChange?.(value);
      textareaRef.current?.focus();
    }, [onReplyLanguageChange, textareaRef]);

    const doSend = useCallback(() => {
      if (disabled) return;
      const content = inputRef.current.trim();
      // Allow sending when text is empty but the parent has attachments or
      // references queued (canSendEmpty). This matches the send-button's
      // own enablement logic in ChatComposer (`canSend`).
      if (!content && !canSendEmpty) return;
      if (onSend(content) === false) return;
      setInputBoth("");
      onInputChange("");
      setCursorPos(0);
      setShowAtPopup(false);
      setShowSlashPopup(false);
      setShowLanguagePopup(false);
      setMathSlashMatch(null);
    }, [canSendEmpty, disabled, onSend, setInputBoth, onInputChange]);

    const clearTrailingMention = useCallback(() => {
      const next = stripTrailingAtMention(inputRef.current);
      setInputBoth(next);
      onInputChange(next);
    }, [setInputBoth, onInputChange]);

    const handleSelectAgentMention = useCallback(
      (name: string) => {
        clearTrailingMention();
        setShowAtPopup(false);
        setAtQuery("");
        onSelectAgent?.(name);
      },
      [clearTrailingMention, onSelectAgent],
    );

    const handleKeyDown = useCallback(
      (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        // Backspace before the first character reaches back into the lead:
        // once to mark the last token, again to remove it, so holding the
        // key down to clear a draft never takes the skills with it.
        if (lead.length && !isComposingRef.current) {
          const target = e.currentTarget;
          if (e.key === "Backspace" && target.selectionStart === 0 && target.selectionEnd === 0) {
            e.preventDefault();
            if (!e.repeat && armed) {
              lead[lead.length - 1].onRemove();
              setArmed(false);
            } else if (!e.repeat) setArmed(true);
            return;
          }
          if (armed && e.key !== "Shift") setArmed(false);
        }
        if (showLanguagePopup && !isComposingRef.current) {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setActiveLanguageIndex((index) =>
              (index + (e.key === "ArrowDown" ? 1 : -1) + languageChoices.length) % languageChoices.length,
            );
            return;
          }
          if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            handleSelectReplyLanguage(languageChoices[activeLanguageIndex]?.value ?? "");
            return;
          }
          if (e.key === "Escape") {
            e.preventDefault();
            setShowLanguagePopup(false);
            return;
          }
        }
        if (showSlashPopup && !isComposingRef.current) {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setActiveSlashIndex((index) =>
              (index + (e.key === "ArrowDown" ? 1 : -1) + slashCommands.length) % slashCommands.length,
            );
            return;
          }
          if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            const command = slashCommands[activeSlashIndex];
            if (command) handleSelectSlashCommand(command);
            return;
          }
          if (e.key === "Escape") {
            e.preventDefault();
            setShowSlashPopup(false);
            return;
          }
        }
        // With the agent-mention popup open, Enter/Tab confirm the first match.
        if (
          showAtPopup &&
          agentMentionMode &&
          filteredAgents.length > 0 &&
          !isComposingRef.current &&
          (e.key === "Enter" || e.key === "Tab")
        ) {
          e.preventDefault();
          handleSelectAgentMention(filteredAgents[0].name);
          return;
        }
        if (
          !isComposingRef.current &&
          ((e.ctrlKey && !e.metaKey && !e.shiftKey) ||
            (e.metaKey && e.shiftKey && !e.ctrlKey)) &&
          !e.altKey &&
          e.key.toLowerCase() === "m"
        ) {
          e.preventDefault();
          onToggleMathPalette?.();
          return;
        }
        // A cached suggestion belongs to the caret position that opened it.
        // Keyboard navigation must not insert it at a different location.
        let currentMathSlashMatch = mathSlashMatch;
        if (
          currentMathSlashMatch &&
          (e.key === "ArrowLeft" ||
            e.key === "ArrowRight" ||
            e.key === "Home" ||
            e.key === "End" ||
            e.currentTarget.selectionStart !== currentMathSlashMatch.tokenEnd ||
            e.currentTarget.selectionEnd !== currentMathSlashMatch.tokenEnd ||
            e.currentTarget.value.slice(
              currentMathSlashMatch.tokenStart,
              currentMathSlashMatch.tokenEnd,
            ).toLowerCase() !== `\\${currentMathSlashMatch.query}`)
        ) {
          currentMathSlashMatch = null;
          setMathSlashMatch(null);
        }
        if (
          currentMathSlashMatch &&
          currentMathSlashMatch.matches.length > 0 &&
          !isComposingRef.current
        ) {
          const mathMatches = currentMathSlashMatch.matches;
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setActiveMathSlashIndex(
              (index) =>
                (index +
                  (e.key === "ArrowDown" ? 1 : -1) +
                  mathMatches.length) %
                mathMatches.length,
            );
            return;
          }
          if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            const picked =
              mathMatches[activeMathSlashIndex] ?? mathMatches[0];
            if (picked) handleSelectMathSlashItem(picked);
            return;
          }
          if (e.key === "Escape") {
            e.preventDefault();
            setMathSlashMatch(null);
            return;
          }
        }
        if (
          !isComposingRef.current &&
          e.key === "$" &&
          (e.currentTarget.selectionEnd ?? 0) >
            (e.currentTarget.selectionStart ?? 0)
        ) {
          const wrapped = wrapSelectionWithDollar(
            inputRef.current,
            e.currentTarget.selectionStart ?? 0,
            e.currentTarget.selectionEnd ?? 0,
          );
          if (wrapped) {
            e.preventDefault();
            applyMathResult(wrapped);
            return;
          }
        }
        if (
          e.key === "Tab" &&
          !e.shiftKey &&
          !isComposingRef.current &&
          inputRef.current.trim()
        ) {
          const nextSlot = jumpNextMathSlot(
            inputRef.current,
            e.currentTarget.selectionStart ?? 0,
            e.currentTarget.selectionEnd ?? 0,
          );
          if (nextSlot) {
            e.preventDefault();
            e.currentTarget.setSelectionRange(
              nextSlot.selectionStart,
              nextSlot.selectionEnd,
            );
            setCursorPos(nextSlot.selectionEnd);
            return;
          }
        }
        // Tab takes the offered question — but only into an empty composer, so
        // Tab keeps meaning "leave this box" the moment there is a draft in it.
        if (
          e.key === "Tab" &&
          !e.shiftKey &&
          placeholderCompletion &&
          !inputRef.current.trim()
        ) {
          e.preventDefault();
          setInputBoth(placeholderCompletion);
          onInputChange(placeholderCompletion);
          return;
        }
        if (shouldSubmitOnEnter(e, isComposingRef.current)) {
          e.preventDefault();
          if (!isStreaming && !disabled) doSend();
        } else if (e.key === "Escape") {
          setShowAtPopup(false);
          setShowSlashPopup(false);
          setShowLanguagePopup(false);
        }
      },
      [
        disabled,
        doSend,
        isStreaming,
        showSlashPopup,
        slashCommands,
        activeSlashIndex,
        handleSelectSlashCommand,
        showLanguagePopup,
        languageChoices,
        activeLanguageIndex,
        handleSelectReplyLanguage,
        showAtPopup,
        agentMentionMode,
        filteredAgents,
        handleSelectAgentMention,
        isComposingRef,
        onInputChange,
        placeholderCompletion,
        setInputBoth,
        lead,
        armed,
        onToggleMathPalette,
        mathSlashMatch,
        activeMathSlashIndex,
        handleSelectMathSlashItem,
        applyMathResult,
      ],
    );

    const handleSelectSpaceItem = useCallback(
      (
        key:
          | "attach"
          | "knowledge"
          | "chat_history"
          | "books"
          | "reading"
          | "notebooks"
          | "question_bank"
          | "persona"
          | "memory",
      ) => {
        clearTrailingMention();
        setShowAtPopup(false);
        if (key === "attach") onSelectAttach();
        else if (key === "knowledge") onSelectKnowledge?.();
        else if (key === "chat_history") onSelectHistoryPicker();
        else if (key === "books") onSelectBookPicker();
        else if (key === "reading") onSelectReadingPicker?.();
        else if (key === "notebooks") onSelectNotebookPicker();
        else if (key === "question_bank") onSelectQuestionBankPicker();
        else if (key === "persona") onSelectPersonaPicker();
        else if (key === "memory") onSelectMemoryPicker();
      },
      [
        clearTrailingMention,
        onSelectAttach,
        onSelectKnowledge,
        onSelectHistoryPicker,
        onSelectBookPicker,
        onSelectReadingPicker,
        onSelectNotebookPicker,
        onSelectQuestionBankPicker,
        onSelectPersonaPicker,
        onSelectMemoryPicker,
      ],
    );

    // Close the @/slash popups on outside click. Without this, clicking
    // anywhere outside the popup or textarea left the menu hovering
    // indefinitely. We bind on mousedown so the close fires before a
    // synthetic click on a sibling button (e.g. the Tools menu) can
    // re-open something else.
    const popupRef = useRef<HTMLDivElement>(null);
    const slashPopupRef = useRef<HTMLDivElement>(null);
    const languagePopupRef = useRef<HTMLDivElement>(null);
    const mathSlashPopupRef = useRef<HTMLDivElement>(null);
    const languageListRef = useRef<HTMLDivElement>(null);
    useEffect(() => {
      if (!showLanguagePopup) return;
      const option = languageListRef.current?.children[activeLanguageIndex];
      if (option && "scrollIntoView" in option) {
        option.scrollIntoView({ block: "nearest" });
      }
    }, [showLanguagePopup, activeLanguageIndex]);
    useEffect(() => {
      if (
        !showAtPopup &&
        !showSlashPopup &&
        !showLanguagePopup &&
        !mathSlashMatch
      ) {
        return;
      }
      const handler = (e: MouseEvent) => {
        const target = e.target as Node | null;
        if (!target) return;
        if (popupRef.current?.contains(target)) return;
        if (slashPopupRef.current?.contains(target)) return;
        if (languagePopupRef.current?.contains(target)) return;
        if (mathSlashPopupRef.current?.contains(target)) return;
        if (textareaRef.current?.contains(target)) return;
        if (inlineContainerRef.current?.contains(target)) return;
        setShowAtPopup(false);
        setShowSlashPopup(false);
        setShowLanguagePopup(false);
        setMathSlashMatch(null);
      };
      document.addEventListener("mousedown", handler);
      return () => document.removeEventListener("mousedown", handler);
    }, [
      showAtPopup,
      showSlashPopup,
      showLanguagePopup,
      mathSlashMatch,
      textareaRef,
    ]);

    const basePlaceholder =
      placeholder ??
      (isVisualizeMode
        ? t(
            "Describe the chart, diagram, or animation you want to visualize...",
          )
        : t("How can I help you today?"));
    // The Tab hint used to be a separate pill under the textarea — its own
    // block that appeared and disappeared as the offer came and went,
    // nudging the composer's height around it. Rendered as an overlay over
    // the (now empty) native placeholder instead: same muted tone, same
    // line, no layout of its own. Two spans rather than one concatenated
    // string — a hint long enough to fill the line would otherwise wrap the
    // textarea onto a second line and silently clip the very text that
    // explains how to accept it; the hint span truncates with an ellipsis
    // instead, while "→ Tab to complete" stays pinned and fully visible.
    const showHintOverlay = Boolean(placeholderCompletion) && !input.trim();
    const closedMathCount = useMemo(
      () => getClosedValidMathExpressions(input).length,
      [input],
    );
    const syntaxWarning = useMemo(() => {
      const exprs = extractMathExpressions(input, cursorPos);
      return exprs.find((expr) => expr.errorHint)?.errorHint ?? null;
    }, [cursorPos, input]);
    const inlineMathActive = closedMathCount > 0;

    const handleInlineKeyDownIntercept = useCallback(
      (
        e: React.KeyboardEvent<HTMLDivElement>,
        sel: { start: number; end: number },
      ): boolean => {
        if (lead.length && !isComposingRef.current) {
          if (e.key === "Backspace" && sel.start === 0 && sel.end === 0) {
            e.preventDefault();
            if (!e.repeat && armed) {
              lead[lead.length - 1].onRemove();
              setArmed(false);
            } else if (!e.repeat) setArmed(true);
            return true;
          }
          if (armed && e.key !== "Shift") setArmed(false);
        }
        if (showLanguagePopup && !isComposingRef.current) {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setActiveLanguageIndex(
              (index) =>
                (index +
                  (e.key === "ArrowDown" ? 1 : -1) +
                  languageChoices.length) %
                languageChoices.length,
            );
            return true;
          }
          if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            handleSelectReplyLanguage(
              languageChoices[activeLanguageIndex]?.value ?? "",
            );
            return true;
          }
          if (e.key === "Escape") {
            e.preventDefault();
            setShowLanguagePopup(false);
            return true;
          }
        }
        if (showSlashPopup && !isComposingRef.current) {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setActiveSlashIndex(
              (index) =>
                (index +
                  (e.key === "ArrowDown" ? 1 : -1) +
                  slashCommands.length) %
                slashCommands.length,
            );
            return true;
          }
          if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            const command = slashCommands[activeSlashIndex];
            if (command) handleSelectSlashCommand(command);
            return true;
          }
          if (e.key === "Escape") {
            e.preventDefault();
            setShowSlashPopup(false);
            return true;
          }
        }
        if (
          showAtPopup &&
          agentMentionMode &&
          filteredAgents.length > 0 &&
          !isComposingRef.current &&
          (e.key === "Enter" || e.key === "Tab")
        ) {
          e.preventDefault();
          handleSelectAgentMention(filteredAgents[0].name);
          return true;
        }
        if (
          !isComposingRef.current &&
          ((e.ctrlKey && !e.metaKey && !e.shiftKey) ||
            (e.metaKey && e.shiftKey && !e.ctrlKey)) &&
          !e.altKey &&
          e.key.toLowerCase() === "m"
        ) {
          e.preventDefault();
          onToggleMathPalette?.();
          return true;
        }
        if (
          mathSlashMatch &&
          mathSlashMatch.matches.length > 0 &&
          !isComposingRef.current
        ) {
          const mathMatches = mathSlashMatch.matches;
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setActiveMathSlashIndex(
              (index) =>
                (index +
                  (e.key === "ArrowDown" ? 1 : -1) +
                  mathMatches.length) %
                mathMatches.length,
            );
            return true;
          }
          if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            const picked =
              mathMatches[activeMathSlashIndex] ?? mathMatches[0];
            if (picked) handleSelectMathSlashItem(picked);
            return true;
          }
          if (e.key === "Escape") {
            e.preventDefault();
            setMathSlashMatch(null);
            return true;
          }
        }
        if (
          e.key === "Enter" &&
          !e.shiftKey &&
          !e.altKey &&
          !isComposingRef.current
        ) {
          e.preventDefault();
          if (!isStreaming && !disabled) doSend();
          return true;
        }
        if (e.key === "Escape") {
          setShowAtPopup(false);
          setShowSlashPopup(false);
          setShowLanguagePopup(false);
        }
        return false;
      },
      [
        activeLanguageIndex,
        activeMathSlashIndex,
        activeSlashIndex,
        agentMentionMode,
        armed,
        disabled,
        doSend,
        filteredAgents,
        handleSelectAgentMention,
        handleSelectMathSlashItem,
        handleSelectReplyLanguage,
        handleSelectSlashCommand,
        isComposingRef,
        isStreaming,
        languageChoices,
        lead,
        mathSlashMatch,
        onToggleMathPalette,
        showAtPopup,
        showLanguagePopup,
        showSlashPopup,
        slashCommands,
      ],
    );

    return (
      <div className="px-4 pt-3.5 pb-2">
        {(syntaxWarning || closedMathCount > 0) && (
          <div className="mb-1.5 flex min-h-5 items-center justify-between gap-2 text-[11px]">
            <div className="min-w-0 flex-1">
              {syntaxWarning ? (
                <span
                  role="status"
                  data-math-preview-status="warning"
                  className="inline-flex items-center gap-1 rounded-md bg-[var(--warning-surface)] px-2 py-0.5 font-medium text-[var(--warning-foreground)]"
                >
                  <AlertTriangle size={11.5} className="shrink-0 text-[var(--warning)]" />
                  <span className="truncate">{t(syntaxWarning)}</span>
                </span>
              ) : (
                <span className="text-[11px] text-muted-foreground/80">
                  {t("mathInput.clickChipToEdit")}
                </span>
              )}
            </div>
          </div>
        )}
        {mathSlashMatch && mathSlashMatch.matches.length > 0 && (
          <MathSlashPopup
            listId={mathSlashListId}
            popupRef={mathSlashPopupRef}
            query={mathSlashMatch.query}
            matches={mathSlashMatch.matches}
            activeIndex={activeMathSlashIndex}
            onHoverIndex={setActiveMathSlashIndex}
            onSelect={handleSelectMathSlashItem}
            placement="above"
          />
        )}
        {showAtPopup && agentMentionMode && (
          <div
            ref={popupRef}
            className="absolute bottom-full left-0 z-[70] mb-2"
          >
            <div
              role="listbox"
              aria-label={t("Talk to an agent")}
              className="w-[300px] overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--popover)] py-1 shadow-lg"
            >
              <div className="px-3 pb-1 pt-1.5 text-[11px] font-medium uppercase tracking-[0.05em] text-[var(--muted-foreground)]">
                {t("Talk to an agent")}
              </div>
              {filteredAgents.length === 0 ? (
                <div className="px-3 py-2 text-[12px] text-[var(--muted-foreground)]">
                  {connectedAgents.length === 0
                    ? t("No connected agents — connect one in My Agents.")
                    : t("No matching agent")}
                </div>
              ) : (
                <div className="max-h-[260px] overflow-y-auto">
                  {filteredAgents.map((agent) => {
                    const Glyph = agentGlyph(agent.kind) ?? Bot;
                    const active = selectedAgent === agent.name;
                    return (
                      <button
                        key={agent.name}
                        type="button"
                        role="option"
                        data-liquid-control="menu-item"
                        aria-selected={active}
                        onClick={() => handleSelectAgentMention(agent.name)}
                        className={`flex w-full items-center gap-2.5 px-3 py-1.5 text-left transition-colors active:bg-muted/70 ${
                          active
                            ? "bg-primary/[0.06]"
                            : "hover:bg-muted/45"
                        }`}
                      >
                        <Glyph size={15} className="shrink-0" />
                        <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-[var(--foreground)]">
                          {agent.name}
                        </span>
                        {active && (
                          <Check
                            size={14}
                            strokeWidth={2}
                            className="shrink-0 text-[var(--primary)]"
                          />
                        )}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        )}
        {showAtPopup && !agentMentionMode && (
          <div
            ref={popupRef}
            className="absolute bottom-full left-0 z-[70] mb-2"
          >
            <ChatSpaceMenu
              variant="mention"
              selectedCounts={selectedCounts}
              knowledgeAvailable={knowledgeAvailable}
              personaAvailable={personaAvailable}
              readingAvailable={Boolean(onSelectReadingPicker)}
              onSelectItem={handleSelectSpaceItem}
            />
          </div>
        )}
        {showSlashPopup && (
          <div
            ref={slashPopupRef}
            className="absolute bottom-full left-0 z-[70] mb-2"
          >
            <div
              id={slashListId}
              role="listbox"
              aria-label={t("Commands")}
              className="w-[300px] rounded-xl border border-[var(--border)] bg-[var(--popover)] py-1.5 shadow-lg"
            >
              {slashCommands.map((command, index) => {
                const lensId = slashCommandToLensId(command);
                const lensDescriptor = lensId
                  ? COGNITIVE_LENS_DESCRIPTORS[lensId]
                  : null;
                const Icon =
                  command === "persona"
                    ? UserRound
                    : command === "language"
                      ? Languages
                      : Sparkles;
                const slashToken = `/${command}`;
                const slashDesc =
                  command === "persona"
                    ? t("Switch the persona for this chat session")
                    : command === "language"
                      ? t("Switch the reply language for this chat session")
                      : command === "side"
                        ? t("pedagogy.slash.side.desc")
                        : lensDescriptor
                          ? t(lensDescriptor.descriptionKey)
                          : "";
                return (
                  <button
                    key={command}
                    id={`${slashListId}-option-${index}`}
                    type="button"
                    role="option"
                    data-liquid-control="menu-item"
                    aria-selected={index === activeSlashIndex}
                    onMouseEnter={() => setActiveSlashIndex(index)}
                    onClick={() => handleSelectSlashCommand(command)}
                    className={`flex w-full items-center gap-2.5 px-3 py-2 text-left text-[12.5px] transition-colors ${
                      index === activeSlashIndex
                        ? "bg-muted/60"
                        : "hover:bg-muted/45"
                    }`}
                  >
                    <Icon
                      size={14}
                      strokeWidth={1.7}
                      className="shrink-0 text-[var(--muted-foreground)]"
                    />
                    {/* Command syntax tokens must not be localized. */}
                    <span className="font-medium text-[var(--foreground)]">
                      {slashToken}
                    </span>
                    <span className="min-w-0 truncate text-[var(--muted-foreground)]">
                      {slashDesc}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
        {showLanguagePopup && (
          <div
            ref={languagePopupRef}
            className={`absolute left-0 z-[70] ${
              languagePickerBelow ? "top-full mt-2" : "bottom-full mb-2"
            }`}
          >
            <div
              id={languageListId}
              role="listbox"
              aria-label={t("Reply language")}
              className="w-[300px] overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--popover)] py-1.5 shadow-lg"
            >
              <div className="px-3 pb-1 pt-1 text-[11px] font-medium uppercase tracking-[0.05em] text-[var(--muted-foreground)]">
                {t("Reply language")}
              </div>
              <div ref={languageListRef} className="max-h-[280px] overflow-y-auto">
                {languageChoices.map((choice, index) => {
                  const selected = choice.value === (replyLanguageOverride ?? "");
                  return (
                    <button
                      key={choice.value}
                      id={`${languageListId}-option-${index}`}
                      type="button"
                      role="option"
                      data-liquid-control="menu-item"
                      aria-selected={selected}
                      onMouseEnter={() => setActiveLanguageIndex(index)}
                      onClick={() => handleSelectReplyLanguage(choice.value)}
                      className={`flex w-full items-center gap-2.5 px-3 py-1.5 text-left text-[12.5px] transition-colors ${
                        index === activeLanguageIndex
                          ? "bg-muted/60"
                          : "hover:bg-muted/45"
                      } ${index === 1 ? "border-t border-[var(--border)]" : ""}`}
                    >
                      <span className="min-w-0 flex-1 truncate text-[var(--foreground)]">
                        {choice.label}
                      </span>
                      {selected && <Check size={14} strokeWidth={2} className="shrink-0 text-[var(--primary)]" />}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        )}
        {pendingLens && (
          <div
            data-testid="composer-pending-lens-chip"
            className="mb-2 inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1 text-xs text-[var(--foreground)]"
          >
            <Sparkles size={12} strokeWidth={1.7} className="shrink-0 text-[var(--primary)]" />
            <span>{t(COGNITIVE_LENS_DESCRIPTORS[pendingLens].labelKey)}</span>
            {onSelectLens && (
              <button
                type="button"
                aria-label={t("Remove")}
                onClick={() => onSelectLens(null)}
                className="ml-0.5 rounded p-0.5 text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              >
                <X size={12} />
              </button>
            )}
          </div>
        )}
        <div ref={inlineContainerRef} className="relative">
          {inlineMathActive && (
            <Suspense fallback={null}>
              <InlineMathEditor
                ref={inlineEditorRef}
                value={input}
                autoFocusOffset={cursorPos}
                placeholder={placeholderCompletion ? "" : basePlaceholder}
                minHeight={minHeight}
                indent={indent}
                ariaLabel={
                  placeholderCompletion
                    ? `${placeholderCompletion} — ${t("Tab to complete")}`
                    : basePlaceholder
                }
                onChange={(nextVal, nextPos) => {
                  syncDraftState(nextVal, nextPos);
                }}
                onCursorChange={(nextPos) => {
                  setCursorBoth(nextPos);
                  const currentVal = inputRef.current;
                  const atOpen = shouldOpenAtPopup(currentVal, nextPos);
                  setShowAtPopup(atOpen);
                  setAtQuery(atOpen ? atMentionQuery(currentVal, nextPos) : "");
                  updateSlashPopup(currentVal, nextPos);
                  setMathSlashMatch(
                    matchMathSlashQuery(currentVal, nextPos, loadRecentMathIds()),
                  );
                }}
                onKeyDownIntercept={handleInlineKeyDownIntercept}
                onPaste={onPaste}
                onEditFormula={onEditMathFormula}
                onScrollTopChange={setScrolled}
                onBlur={() => setArmed(false)}
              />
            </Suspense>
          )}
          <textarea
            ref={textareaRef}
            // Each message takes the direction of what is typed, so Arabic and
            // Hebrew lines start on the right without a setting.
            dir="auto"
            value={input}
            readOnly={disabled}
            onChange={handleInputChange}
            onKeyDown={handleKeyDown}
            onCompositionStart={onCompositionStart}
            onCompositionEnd={onCompositionEnd}
            onClick={handleTextareaClick}
            onKeyUp={(e) => {
              if (
                e.key === "ArrowLeft" ||
                e.key === "ArrowRight" ||
                e.key === "ArrowUp" ||
                e.key === "ArrowDown" ||
                e.key === "Home" ||
                e.key === "End"
              ) {
                setCursorBoth(e.currentTarget.selectionStart ?? e.currentTarget.value.length);
              }
            }}
            onBlur={() => setArmed(false)}
            onScroll={(event) => setScrolled(event.currentTarget.scrollTop > 0)}
            onPaste={onPaste}
            rows={1}
            // Cap input at 32k chars. A bigger paste (e.g. an entire textbook
            // dumped via Cmd+V) would force a layout reflow on every keystroke
            // and lock the page; the cap is a defensive guard, not a real
            // product limit. Users hit by this cap should be using the
            // attachment path, not the composer body.
            maxLength={32000}
            suppressHydrationWarning
            tabIndex={inlineMathActive ? -1 : undefined}
            aria-hidden={inlineMathActive || undefined}
            placeholder={placeholderCompletion ? "" : basePlaceholder}
            aria-haspopup={showSlashPopup || showLanguagePopup ? "listbox" : undefined}
            aria-controls={showSlashPopup ? slashListId : showLanguagePopup ? languageListId : undefined}
            aria-activedescendant={showSlashPopup
              ? `${slashListId}-option-${activeSlashIndex}`
              : showLanguagePopup
                ? `${languageListId}-option-${activeLanguageIndex}`
                : undefined}
            // The overlay below replaces the native placeholder visually
            // (so a long hint can truncate instead of wrapping), but an
            // empty placeholder would otherwise leave the field with no
            // accessible name — this restores one that reads the same as
            // what's on screen.
            aria-label={
              placeholderCompletion
                ? `${placeholderCompletion} — ${t("Tab to complete")}`
                : undefined
            }
            className={
              inlineMathActive
                ? "sr-only"
                : "w-full resize-none overflow-hidden bg-transparent text-[16px] leading-relaxed text-[var(--foreground)] outline-none placeholder:text-[var(--muted-foreground)]"
            }
            style={{
              textIndent: indent || undefined,
              transition: "height 0.15s ease-out, text-indent 0.18s cubic-bezier(0.16, 1, 0.3, 1)",
            }}
          />
          {showHintOverlay ? (
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 flex items-start gap-1 overflow-hidden text-[16px] leading-relaxed text-[var(--muted-foreground)]"
              style={{ paddingLeft: indent || undefined }}
            >
              <span className="min-w-0 flex-1 overflow-hidden text-ellipsis whitespace-nowrap">
                {placeholderCompletion}
              </span>
              <span className="shrink-0 whitespace-nowrap">
                → {t("Tab to complete")}
              </span>
            </div>
          ) : null}
          {lead.length > 0 && (
            <ComposerLead tokens={lead} armed={armed} hidden={scrolled} onWidth={setLeadWidth} />
          )}
        </div>
      </div>
    );
  }),
);
