import { checkPracticeAnswer } from '@/lib/practice-api'

export async function gradeWithPyodide(id: number, answer: string, workspaceId?: string, language = 'zh') {
  let verdict = await checkPracticeAnswer(id, answer, workspaceId)
  const harness = verdict.pyodide_harness
  if (verdict.correct !== null || !verdict.client_pyodide_required || !harness)
    return { verdict, report: null }
  const { gradePythonCodeInPyodide } = await import('@/lib/pyodide-sandbox')
  const result = await gradePythonCodeInPyodide(harness)
  if (result.rawStdout) verdict = await checkPracticeAnswer(id, answer, workspaceId, language, result.rawStdout)
  else if (result.passed !== null) verdict = { ...verdict, correct: result.passed }
  const report = {
    passed: result.passed,
    testsRun: result.tests_run ?? 0,
    counterexample: result.counterexample ?? null,
    error: result.error,
  }
  return { verdict, report }
}
