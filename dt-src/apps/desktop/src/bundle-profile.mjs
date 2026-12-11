export const HEAVY_LOCAL_ASR_PACKAGES = Object.freeze([
  'faster-whisper',
  'ctranslate2',
  'onnxruntime',
  'av',
  'yt-dlp',
]);

/**
 * Resolves the Desktop runtime packaging profile (WP-09).
 *
 * Default (`lean`) omits the ~600MB+ local ASR/AV vendor stack (`video-local.txt`:
 * faster-whisper, ctranslate2, onnxruntime, av, yt-dlp) so the core installer
 * stays fast and lightweight, while allowing opt-in bundling via
 * `--include-local-asr`, `--profile full`, or `LUCERN_DESKTOP_INCLUDE_LOCAL_ASR=1`.
 */
export function resolveDesktopBundleProfile(argv = process.argv, env = process.env) {
  const args = Array.isArray(argv) ? argv : [];
  const profileIdx = args.indexOf('--profile');
  const explicitProfile =
    profileIdx >= 0 && args[profileIdx + 1]
      ? String(args[profileIdx + 1]).trim().toLowerCase()
      : (args.find(arg => arg.startsWith('--profile='))?.slice('--profile='.length).trim().toLowerCase() ?? '');
  const includeLocalAsr =
    args.includes('--include-local-asr') ||
    explicitProfile === 'full' ||
    String(env?.LUCERN_DESKTOP_INCLUDE_LOCAL_ASR ?? '').trim() === '1' ||
    String(env?.DEEPTUTOR_DESKTOP_INCLUDE_LOCAL_ASR ?? '').trim() === '1';

  return {
    name: includeLocalAsr ? 'full' : 'lean',
    includeLocalAsr,
    requirementsFile: 'requirements/full.txt',
    optionalAsrRequirements: 'requirements/video-local.txt',
    excludedPackages: includeLocalAsr ? [] : [...HEAVY_LOCAL_ASR_PACKAGES],
  };
}
