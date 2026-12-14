import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import CourseMaterials from "@/features/course-study/CourseMaterials";
import { saveLinks, type StudyView } from "@/features/course-study/api";
import { listCourses } from "@/lib/courses-api";
import { listMaterials, uploadMaterial, type MaterialDetail } from "@/lib/reading-api";

vi.mock("@/features/course-study/api", () => ({ saveLinks: vi.fn() }));
vi.mock("@/lib/courses-api", () => ({ listCourses: vi.fn() }));
vi.mock("@/lib/reading-api", () => ({ listMaterials: vi.fn(), uploadMaterial: vi.fn() }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, data?: { n?: number }) => data?.n == null ? key : key + " " + data.n,
    i18n: { language: "zh" },
  }),
}));

const scope = { courseId: "calculus", workspaceId: "personal" };
const view = { version: 3, materials: [] } as unknown as StudyView;
const book = {
  material_id: "open-text", revision: 2, title: "Calculus", filename: "Calculus.pdf",
  unit: "page", unit_count: 769, created_at: 1700000000,
} as MaterialDetail;

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(listMaterials).mockResolvedValue([]);
  vi.mocked(listCourses).mockResolvedValue([]);
});

afterEach(() => { vi.useRealTimers(); });

async function open() {
  const request = Promise.withResolvers<MaterialDetail>();
  vi.mocked(uploadMaterial).mockReturnValue(request.promise);
  const ui = render(
    <CourseMaterials scope={scope} view={view} onSaved={vi.fn()} onClose={vi.fn()} />,
  );
  await screen.findByRole("button", { name: "study.import" });
  const choose = () => {
    const input = document.querySelector("input[type=file]")!;
    fireEvent.change(input, { target: { files: [new File(["pdf"], "Calculus.pdf")] } });
    return vi.mocked(uploadMaterial).mock.calls[0][1]!;
  };
  return { ui, request, choose };
}

it("distinguishes transfer, extraction and saved links, without repeating the status every second", async () => {
  const { request, choose } = await open();
  vi.useFakeTimers();
  const upload = choose();
  expect(upload.reuse).toBe(true);
  act(() => upload.onProgress?.(42));
  expect(screen.getByRole("status")).toHaveTextContent("study.uploading 42");
  expect(screen.getByText("Calculus.pdf")).toBeVisible();
  expect(screen.queryByText("study.noFiles")).toBeNull();
  expect(screen.getByRole("button", { name: "study.saveLinks" })).toBeDisabled();
  act(() => upload.onProgress?.(100));
  act(() => vi.advanceTimersByTime(13000));
  expect(screen.getByRole("status")).toHaveTextContent("study.processing");
  expect(screen.getByRole("status")).not.toHaveTextContent("13");
  expect(screen.getByRole("timer")).toHaveTextContent("study.waitSeconds 13");
  expect(screen.getByText("study.importCloseHint")).toBeVisible();
  await act(async () => request.resolve(book));
  expect(screen.queryByRole("timer")).toBeNull();
  expect(screen.getByRole("status")).toHaveTextContent("study.imported");
  expect(screen.getByRole("checkbox", { name: "Calculus" })).toBeChecked();
  expect(screen.getByRole("button", { name: "study.saveLinks" })).toBeEnabled();
  expect(saveLinks).not.toHaveBeenCalled();
});

it("lets a timed-out reader check the library without reimporting or losing a pending role", async () => {
  vi.mocked(listMaterials).mockResolvedValue([{ ...book, material_id: "paper", title: "Test 1" }]);
  const { request, choose } = await open();
  fireEvent.click(screen.getByRole("checkbox", { name: "Test 1" }));
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "paper" } });
  const upload = choose();
  act(() => upload.onProgress?.(100));
  await act(async () => request.reject(new DOMException("Upload timed out", "TimeoutError")));
  expect(screen.getByRole("alert")).toHaveTextContent("study.importTimedOut");
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "assignment" } });
  vi.mocked(listMaterials).mockResolvedValue([{ ...book, material_id: "paper", title: "Test 1" }, book]);
  fireEvent.click(screen.getByRole("button", { name: "study.checkLibrary" }));
  expect(await screen.findByRole("checkbox", { name: "Calculus" })).not.toBeChecked();
  expect(screen.getByRole("combobox")).toHaveValue("assignment");
  expect(uploadMaterial).toHaveBeenCalledTimes(1);
  expect(saveLinks).not.toHaveBeenCalled();
});

it("stops waiting when closed and does not attach a late response", async () => {
  const { ui, request, choose } = await open();
  const upload = choose();
  act(() => upload.onProgress?.(100));
  ui.unmount();
  expect(upload.signal?.aborted).toBe(true);
  await act(async () => request.resolve(book));
  expect(saveLinks).not.toHaveBeenCalled();
});

it("gives two papers with the same title distinct controls even when searching by file ID", async () => {
  vi.mocked(listMaterials).mockResolvedValue(["abc123", "def456"].map(suffix => ({
    ...book, material_id: "test-" + suffix, title: "Final",
  })));
  await open();
  const first = screen.getByRole("checkbox", { name: /Final.*abc123/ });
  const second = screen.getByRole("checkbox", { name: /Final.*def456/ });
  fireEvent.click(second);
  expect(first).not.toBeChecked();
  expect(second).toBeChecked();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "paper" } });
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "def456" } });
  expect(screen.getAllByRole("checkbox")).toEqual([second]);
  expect(second).toHaveAccessibleName(/Final.*def456/);
});
