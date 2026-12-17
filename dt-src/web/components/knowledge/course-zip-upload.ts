import { apiFetch, apiUrl } from "@/lib/api";

export interface CourseZipUploadResult {
  files: string[];
  message?: string;
  task_id?: string;
}

/**
 * Upload a course `.zip` batch with `replace_existing=true` so existing files
 * at matching relative paths are safely updated in place while preserving
 * folder hierarchy.
 */
export async function uploadCourseZipWithReplace(
  kbName: string,
  files: File[],
  options?: { destSubdir?: string },
): Promise<CourseZipUploadResult> {
  const formData = new FormData();
  const relPaths: string[] = [];
  for (const file of files) {
    formData.append("files", file);
    const rel = (file as File & { webkitRelativePath?: string }).webkitRelativePath;
    relPaths.push(rel || file.name);
  }
  if (relPaths.some((p) => p.includes("/"))) {
    for (const rel of relPaths) {
      formData.append("rel_paths", rel);
    }
  }
  if (options?.destSubdir) {
    formData.append("dest_subdir", options.destSubdir);
  }
  formData.append("replace_existing", "true");

  const res = await apiFetch(
    apiUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/upload`),
    { method: "POST", body: formData },
  );
  if (!res.ok) {
    let detail = `Upload failed (${res.status})`;
    try {
      const payload = (await res.json()) as {
        detail?: string | { message?: string };
      };
      if (typeof payload.detail === "string" && payload.detail.trim()) {
        detail = payload.detail.trim();
      } else if (
        payload.detail &&
        typeof payload.detail === "object" &&
        typeof payload.detail.message === "string"
      ) {
        detail = payload.detail.message;
      }
    } catch {
      // Keep HTTP status fallback when response body is not JSON.
    }
    throw new Error(detail);
  }

  try {
    const payload = (await res.json()) as Partial<CourseZipUploadResult>;
    return {
      files: Array.isArray(payload.files)
        ? payload.files.filter((entry): entry is string => typeof entry === "string")
        : [],
      message: typeof payload.message === "string" ? payload.message : undefined,
      task_id: typeof payload.task_id === "string" ? payload.task_id : undefined,
    };
  } catch {
    return { files: [] };
  }
}
