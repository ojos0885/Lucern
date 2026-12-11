// Lucern for Windows (x64). Builds on Windows only.
const wheelhouse = (process.env.LUCERN_WHEELHOUSE ?? '').trim();

export default {
  id: 'windows-x64', platform: 'win32', arch: 'x64',
  python: { version: '3.12.13', build: 'cpython-3.12.13-windows-x86_64-none' },
  node: { version: '22.23.4', file: 'node-v22.23.4-win-x64.zip', sha256: 'cbc74b5e0982c9dbb41525fd8fb5dcd32fbee237863f7829072f4639a1ce5f20' },
  // Official immutable Microsoft Visual C++ 14.44.35211.0 Redistributable (matches CPython 3.12.13 vcruntime140.dll).
  vcRedist: {
    version: '14.44.35211.0',
    file: 'VC_redist.x64-14.44.35211.0.exe',
    url: 'https://download.visualstudio.microsoft.com/download/pr/7ebf5fdb-36dc-4145-b0a0-90d3d5990a61/CC0FF0EB1DC3F5188AE6300FAEF32BF5BEEBA4BDD6E8E445A9184072096B713B/VC_redist.x64.exe',
    sha256: 'cc0ff0eb1dc3f5188ae6300faef32bf5beeba4bdd6e8e445a9184072096b713b',
    dlls: {
      'msvcp140.dll': '0f885b509a685d2bbfa652fed26b5fb31d88fbdab0a978c641d1c7b8aa460aa9',
      'msvcp140_1.dll': 'bfad5aef4c63a669e3c140655cdfdf395b6c979b400a447bd5dcb65ed8826c3d',
      'vcruntime140.dll': 'd5e4d9a3e835fa679450145d6a7d94e36573a509317111904d9b3712c30d9066',
      'vcruntime140_1.dll': '1f2d41c4aa5db0bc33ebf7b66d72943a817d7ce6cbe880502a9403823633093f',
      'concrt140.dll': '2405355f0a58067b258f8df33c327e3a3d716eaac5a3a5aebb757842d85bd376',
    },
  },
  // CI-built clean Windows cp312 wheels (Run #48759328209):
  // - lxml 6.2.0 statically linked against MIT/Public-Domain win-iconv (zero GNU libiconv)
  // - numpy 2.5.5 built against official App-Local MSVCP140.dll (zero private delvewheel CRT / OpenBLAS)
  cleanWheels: [
    {
      name: 'lxml-6.2.0-cp312-cp312-win_amd64.whl',
      url: 'https://github.com/ojos0885/Lucern/releases/download/win-wheels-cp312-v1/lxml-6.2.0-cp312-cp312-win_amd64.whl',
      sha256: 'a04187b52facfe882b5e7632179997dca1845321a06e83e855421dbb6b567502',
    },
    {
      name: 'numpy-2.5.5-cp312-cp312-win_amd64.whl',
      url: 'https://github.com/ojos0885/Lucern/releases/download/win-wheels-cp312-v1/numpy-2.5.5-cp312-cp312-win_amd64.whl',
      sha256: 'afcef399b2006746f0e2600ce56bb7bb97aaf4fe10329a2d8d1d84fcde6d870b',
    },
  ],
  // Wheels only: the build machine needs no C/C++ or Rust toolchain.
  pip: [
    ...(wheelhouse ? ['--find-links', wheelhouse] : []),
    '--only-binary', ':all:',
  ],
  artifact: 'Lucern-Windows',
};
