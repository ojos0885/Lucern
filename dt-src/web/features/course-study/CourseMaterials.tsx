"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Import, Search } from "lucide-react";
import { listCourses, type CourseResource } from "@/lib/courses-api";
import { randomUuid } from "@/lib/random-uuid";
import { listMaterials, uploadMaterial, type MaterialInfo } from "@/lib/reading-api";
import { saveLinks, type Scope, type StudyLink, type StudyView } from "./api";
import { courseLink, roles, studyError } from "./core";
import StudyDialog from "./StudyDialog";

type Props = {
  scope: Scope; view: StudyView; onClose: () => void;
  onSaved: (state: StudyView) => void;
};

export default function CourseMaterials({ scope, view, onSaved, onClose }: Props) {
  const { t, i18n } = useTranslation();
  const [links, setLinks] = useState<StudyLink[]>(() => view.materials.map(courseLink));
  const [pathId, setPathId] = useState(view.path_id ?? "");
  const [paths, setPaths] = useState<CourseResource[]>([]);
  const [files, setFiles] = useState<MaterialInfo[] | null>(null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [failed, setFailed] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [imported, setImported] = useState("");
  const [saving, setSaving] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const upload = useRef<AbortController | null>(null);
  const request = useRef({ key: "", id: "" });

  const load = useCallback(() => {
    let canceled = false;
    setFailed(false);
    void Promise.all([listMaterials(), listCourses({ force: true })]).then(([materials, courses]) => {
      if (canceled) return;
      // Sort once on opening. Ticking a box must not move the row out
      // from under the pointer or change the next keyboard target.
      const oldIds = new Set(view.materials.map(item => item.material_id));
      setFiles([...materials].sort((a, b) => Number(oldIds.has(b.material_id)) - Number(oldIds.has(a.material_id))));
      const course = courses.find(row => row.id === scope.courseId);
      setPaths(course?.resources.filter(row => row.kind === "mastery_path") ?? []);
    }).catch(() => { if (!canceled) setFailed(true); });
    return () => { canceled = true; upload.current?.abort(); };
  }, [scope.courseId, view.materials]);
  useEffect(load, [load]);

  const busy = saving || progress !== null;
  const byId = new Map(links.map(row => [row.material_id, row]));
  const visible = files?.filter(row =>
    [row.title, row.filename, row.material_id].some(value =>
      value.toLowerCase().includes(query.trim().toLowerCase()))
  );
  const missing = !files ? [] : view.materials.filter(row => byId.has(row.material_id) &&
    !files.some(item => item.material_id === row.material_id));
  const yearsValid = links.every(row => row.year == null ||
    (Number.isInteger(row.year) && row.year >= 1800 && row.year <= 2200));

  function update(item: StudyLink) {
    setLinks(prev => prev.map(row => row.material_id === item.material_id ? courseLink(item) : row));
    setError("");
  }
  function toggle(file: MaterialInfo) {
    setLinks(prev => prev.some(row => row.material_id === file.material_id)
      ? prev.filter(row => row.material_id !== file.material_id)
      : [...prev, { material_id: file.material_id, revision: file.revision ?? 1, role: "lecture" }]);
  }

  async function importFile(file: File) {
    if (upload.current) return;
    const controller = new AbortController();
    upload.current = controller;
    setError("");
    setProgress(0);
    setImported("");
    try {
      const row = await uploadMaterial(file, {
        reuse: true, onProgress: setProgress, signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      const found = files?.some(item => item.material_id === row.material_id);
      setFiles(prev => [row, ...(prev ?? []).filter(item => item.material_id !== row.material_id)]);
      if (!byId.has(row.material_id)) toggle(row);
      setQuery("");
      setImported(found ? "study.reused" : "study.imported");
    } catch (reason) {
      if (!controller.signal.aborted) setError(studyError(reason, "study.importFailed"));
    } finally {
      upload.current = null;
      setProgress(null);
    }
  }

  async function save() {
    setError("");
    setSaving(true);
    const data = { base_version: view.version, path_id: pathId || null, materials: links.map(courseLink) };
    const key = JSON.stringify(data);
    if (key !== request.current.key) request.current = { key, id: randomUuid() };
    try {
      onSaved(await saveLinks(scope, { ...data, request_id: request.current.id }));
    } catch (reason) {
      setError(studyError(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <StudyDialog title={t("study.manage")} busy={saving} onClose={onClose}
      footer={<>
        <span className="study-meta mr-auto">{t("study.linkCount", { n: links.length })}</span>
        {error && <p role="alert" className="basis-full text-destructive">{t(error)}</p>}
        <button type="button" className="study-action" disabled={saving} onClick={onClose}>{t("Cancel")}</button>
        <button type="button" className="study-primary" disabled={!files || failed || busy || !yearsValid || links.length > 96}
          onClick={() => void save()}>{t(saving ? "study.saving" : "study.saveLinks")}</button>
      </>}>
      <p className="study-meta">{t("study.linkPolicy")}</p>
      {failed ? (
        <div role="alert" className="py-6">
          {t("study.materialsFailed")}
          <button type="button" className="study-action" onClick={load}>{t("Retry")}</button>
        </div>
      ) : !files ? <p role="status" className="py-6">{t("Loading")}</p> : (
        <>
          <div className="my-3 flex items-center gap-3">
            <label className="study-field flex flex-1 items-center gap-2">
              <Search className="text-muted-foreground" size={16} aria-hidden />
              <input type="search" data-modal-initial-focus value={query} aria-label={t("study.searchFiles")}
                onChange={event => setQuery(event.target.value)} className="min-w-0 flex-1 bg-transparent"
                placeholder={t("study.searchFiles")} />
            </label>
            <input type="file" hidden ref={input}
              onChange={event => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) void importFile(file);
              }} />
            <button type="button" className="study-action" disabled={busy} onClick={() => input.current?.click()}>
              <Import size={16} aria-hidden />{t("study.import")}
            </button>
          </div>
          <p role="status" className="study-meta">
            {progress != null ? t(progress >= 100 ? "study.processing" : "study.uploading", { n: Math.round(progress) })
              : imported && t(imported)}
          </p>
          {!visible?.length && <p className="py-6">{t(files.length ? "study.noFilesFound" : "study.noFiles")}</p>}
          <ul className="divide-y divide-border">
            {missing.map(row => (
              <li className="flex items-center justify-between gap-2" key={row.material_id}>
                <span>{t("study.blockedSource")} · {row.material_id.slice(-8)}</span>
                <button type="button" className="study-action" disabled={busy}
                  onClick={() => setLinks(prev => prev.filter(link => link.material_id !== row.material_id))}>{t("Remove")}</button>
              </li>
            ))}
            {visible?.map(file => {
              const id = file.material_id;
              const name = file.title || file.filename;
              const item = byId.get(id);
              const changed = item && item.revision !== (file.revision ?? 1);
              return (
                <li key={id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                  <label className="flex min-h-11 min-w-36 flex-1 cursor-pointer items-center gap-3">
                    <input type="checkbox" className="study-check" checked={!!item} aria-label={name}
                      disabled={busy || (!item && links.length >= 96)} onChange={() => toggle(file)} />
                    <span className="min-w-0 break-words">{name}
                      <span className="study-meta block">{sourceSize(file)} · {new Date(file.created_at * 1000).toLocaleDateString(i18n.language)}
                        {files.some(other => other.material_id !== id && (other.title || other.filename) === name) && <span> · {id.slice(-6)}</span>}
                      </span>
                    </span>
                  </label>
                  {changed ? (
                    <button type="button" className="study-action" disabled={busy}
                      onClick={() => update({ ...item, revision: file.revision ?? 1 })}>{t("study.useLatest")}</button>
                  ) : item && <>
                    <select disabled={busy} className="study-field" aria-label={t("study.roleFor", { name })}
                      value={item.role} onChange={e => update({ ...item, role: e.target.value as StudyLink["role"] })}>
                      {roles.map(key => <option key={key} value={key}>{t(`study.role.${key}`)}</option>)}
                    </select>
                    {item.role === "paper" && (
                      <input disabled={busy} type="number" className="study-field w-32" min={1800} max={2200}
                        aria-label={t("study.yearFor", { name })} placeholder={t("study.yearUnknown")} value={item.year ?? ""}
                        onChange={e => update({ ...item, year: e.target.value === "" ? null : Number(e.target.value) })} />
                    )}
                  </>}
                </li>
              );
            })}
          </ul>
          {!yearsValid && <p role="alert" className="text-destructive">{t("study.yearInvalid")}</p>}
          {paths.length > 0 && <label className="mt-4 flex flex-wrap items-center gap-3 border-t border-border pt-3">
            {t("study.planPath")}
            <select className="study-field max-w-full" value={pathId} disabled={busy} onChange={e => setPathId(e.target.value)}>
              <option value="">{t("study.noPath")}</option>
              {paths.map(path => <option key={path.id} value={path.ref_id}>{path.label || path.ref_id}</option>)}
            </select>
          </label>}
        </>
      )}
    </StudyDialog>
  );

  function sourceSize(file: MaterialInfo) {
    return t(file.unit === "page" ? "study.pages" : file.unit === "slide" ? "study.slides" : "study.sections", { n: file.unit_count });
  }
}
