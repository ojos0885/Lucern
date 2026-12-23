# Third-party notices

## PDF reading

- pypdfium2 provides the Python bindings. Its distribution includes Apache-2.0, BSD-3-Clause, and CC-BY-4.0 (documentation/auxiliary material) notices, the PDFium notice, and licenses for the libraries compiled into the native binary. The corresponding texts are retained under `pypdfium2-*.dist-info/licenses/` in the Python runtime. [Bindings and build sources](https://github.com/pypdfium2-team/pypdfium2), [PDFium source and license](https://pdfium.googlesource.com/pdfium/+/refs/heads/main/LICENSE), [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/).
- pypdf reads and writes PDF structure under BSD-3-Clause. [Source and license](https://github.com/py-pdf/pypdf).
- pdfplumber is available for layout extraction under the MIT license. Its PDF parser, pdfminer.six, is also MIT-licensed. [pdfplumber source](https://github.com/jsvine/pdfplumber), [pdfminer.six source](https://github.com/pdfminer/pdfminer.six).

## Editor, certificates and browser data

- `@blocknote/core` and `@blocknote/react` are the MPL-2.0 packages used by the editor. The Web lockfile identifies the exact release. The published source packages for version 0.56.0 are available for [@blocknote/core](https://registry.npmjs.org/@blocknote/core/-/core-0.56.0.tgz) and [@blocknote/react](https://registry.npmjs.org/@blocknote/react/-/react-0.56.0.tgz). [BlockNote source](https://github.com/TypeCellOS/BlockNote), [MPL-2.0](https://www.mozilla.org/MPL/2.0/).
- certifi distributes Mozilla's certificate authority bundle under MPL-2.0. Its installed distribution identifies the version and includes its license. [certifi source and releases](https://github.com/certifi/python-certifi), [Mozilla CA program](https://www.mozilla.org/about/governance/policies/security-group/certs/).
- tqdm carries MPL-2.0 and MIT notices. Its `LICENCE` identifies the terms and authors for individual contributions. [Source and release history](https://github.com/tqdm/tqdm).
- caniuse-lite packages the Can I Use browser compatibility data by Alexis Deveria and contributors in compressed form under CC-BY-4.0. [Original data](https://caniuse.com/), [caniuse-lite source](https://github.com/browserslist/caniuse-lite), [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/).

## Native numerical libraries and Windows packaging

The NumPy Windows wheel includes OpenBLAS and LAPACK. The reviewed NumPy 2.5.4 and CPython 3.12 NumPy 2.5.5 wheels identify GCC runtime library code statically linked into `numpy.libs/libscipy_openblas*.dll` as `GPL-3.0-or-later WITH GCC-exception-3.1`, copyright (C) 2002–2017 Free Software Foundation, Inc. Lucern's reviewed exception applies to the GCC runtime material identified in the relevant wheel. The full GPL and GCC Runtime Library Exception remain alongside NumPy's license in its installed distribution. [NumPy source](https://github.com/numpy/numpy), [OpenBLAS source](https://github.com/OpenMathLib/OpenBLAS), [GCC Runtime Library Exception 3.1](https://www.gnu.org/licenses/gcc-exception-3.1.html).

The Windows NumPy 2.5.5 wheel also includes a private Microsoft C++ runtime DLL under `numpy.libs/msvcp140-*.dll`. The wheel license inventory does not state its redistribution terms. U4 tracks this file separately under `U4-WINDOWS-CPP-RUNTIME`. For Windows desktop builds, Lucern strips the private `numpy.libs/msvcp140-*.dll` binary (and removes its `RECORD` entry) and ships verified official App-Local Microsoft Visual Studio Redistributable C++ Runtime DLLs (`msvcp140.dll`, `msvcp140_1.dll`, `vcruntime140.dll`, `vcruntime140_1.dll`, `concrt140.dll`) whitelisted in `license-policy.json` under the Microsoft Visual Studio Redistributable Code license terms (`https://visualstudio.microsoft.com/license-terms/`). [NumPy distribution files](https://pypi.org/project/numpy/2.5.5/#files).

The reviewed Windows x64 lxml 6.1.3 and CPython 3.12 lxml 6.2.0 wheels statically link GNU libiconv under the LGPL. The lean Windows release gate rejects this binary. For Windows desktop releases, `U4-LXML-GNU-ICONV` builds `lxml` against `win-iconv` (MIT / Public Domain, [win-iconv source](https://github.com/win-iconv/win-iconv)) and pins the verified `etree.cp312-win_amd64.pyd` SHA-256 in `license-policy.json`. lxml itself uses BSD-3-Clause. [lxml source and build](https://github.com/lxml/lxml), [GNU libiconv](https://www.gnu.org/software/libiconv/).

## CSSwitch

- Project: [SuperJJ007/CSSwitch](https://github.com/SuperJJ007/CSSwitch)
- Source commit: `4e0af6ba7909dca22f1257b168172ecbe4af4836`
- License: MIT
- Copyright: Copyright (c) 2026 shanjunjie
- Adapted concepts: PKCE loopback login, auth generations, atomic credential updates, model-catalog cache invalidation, and redacted operation states.

DeepTutor's Codex OAuth support draws on the design concepts listed above and
implements them independently against DeepTutor's own settings directory, model
catalog, and provider lifecycle. The MIT license text from that source commit
follows:

```text
MIT License

Copyright (c) 2026 shanjunjie

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Hermes Agent

- Project: [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent)
- Source commit: `7d6db4efb885856078e4d19f804035226df81e0d`
- License: MIT
- Copyright: Copyright (c) 2025 Nous Research
- Adapted concepts: Feishu/Lark device-code bot registration and the WeCom AI
  Bot QR creation flow, including their retry and terminal-error semantics.

DeepTutor implements these protocols with its own async HTTP service, in-memory
session model, partner configuration merge, and Web administration interface.
The MIT license text from that source commit follows:

```text
MIT License

Copyright (c) 2025 Nous Research

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## thinking-orbs

- Project: [Jakubantalik/Libraries](https://github.com/Jakubantalik/Libraries) (`packages/thinking-orbs`)
- Source commit: `3862ffa345217443b63696a8c331a0664eea4b04`
- License: MIT
- Copyright: Copyright (c) 2026 Jakub Antalik
- Vendored files: `web/vendor/thinking-orbs/`

DeepTutor vendors this package's source rather than depending on the published
`thinking-orbs` npm package, so the dotted thought-orbs can take the host row's
`currentColor` instead of a flat greyscale ramp. Those local changes are listed at the top of
`web/vendor/thinking-orbs/index.ts` and marked at each site. Everything else is
upstream's, unmodified. The MIT license text from that source commit follows:

```text
MIT License

Copyright (c) 2026 Jakub Antalik

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```


## R65–R66 local video learning and embedded browser

- Electron 45.3.2 (MIT), including Chromium notices shipped as `LICENSES.chromium.html`: https://github.com/electron/electron
- faster-whisper 1.2.1 (MIT): https://github.com/SYSTRAN/faster-whisper
- Whisper small converted weights, Systran revision 536b0662742c02347bc0e980a01041f333bce120 (MIT); downloaded separately with integrity verification: https://huggingface.co/Systran/faster-whisper-small
- yt-dlp 2026.10.26 (Unlicense): https://github.com/yt-dlp/yt-dlp
- PyAV 19.0.2 (BSD-3-Clause) and its FFmpeg libraries (LGPL notices included in the wheel): https://github.com/PyAV-Org/PyAV
- CTranslate2 4.9.0 (MIT): https://github.com/OpenNMT/CTranslate2

The independent `deeptutor_video_vendor` directory retains each distribution’s license files and metadata. These tools do not grant rights to download or redistribute third-party videos. The application imports only the selected video, with no automatic playlist, cookie extraction, or paywall bypass.

## Optional browser scientific runtime (Interactive Learning Lab 2.0)

- Pyodide 0.27.5 (`MPL-2.0`): https://github.com/pyodide/pyodide, [MPL-2.0](https://www.mozilla.org/MPL/2.0/). Pyodide is NOT bundled in Lucern's default `lean` desktop installer (+0 MB bundle impact). It is loaded optionally at runtime inside an opaque-origin sandboxed browser Worker either from an allowlisted CDN mirror (`cdn.jsdelivr.net` / `fastly.jsdelivr.net`) or from an operator-provided local `/pyodide/` static directory.

## Open-source textbook experience chapter excerpts

Unedited page excerpts are bundled under `dt-src/deeptutor/services/practice/assets/experience_chapters/` (with full provenance in `ATTRIBUTION.md`) for offline PDF reading demonstrations:

- Dale Hoffman & Jeff Eldridge, *Contemporary Calculus*, Section 3.2 (pp. 229–233) — `CC-BY-SA-3.0` US (<https://www.contemporarycalculus.com/>, <https://creativecommons.org/licenses/by-sa/3.0/us/>).
- Ken Kuttler (Lyryx Learning Open Texts), *A First Course in Linear Algebra* (2017 Revision A), Chapter 7 excerpts (pp. 347, 349, 350, 364, 368) — `CC-BY-4.0` (<https://archive.org/details/2017AFirstCourseInLinearAlgebra>, <https://creativecommons.org/licenses/by/4.0/>).
- Nathan Favero (adapted from David M. Lane, *Online Statistics Education*), *Statistics Minus The Math* (2026 Edition), Section 6.2 (pp. 91–93) — `CC-BY-4.0` (<https://minusthemath.com/>, <https://creativecommons.org/licenses/by/4.0/>).

## Provider icons

ModelScope and other LobeHub icons come from [LobeHub Icons](https://github.com/lobehub/lobe-icons)
under the MIT license. The copyright notice and permission text ship in
`public/provider-icons/LICENSE.lobehub` with the web assets. Brand marks belong to their respective owners.

## Embedded fonts

The desktop and web builds include the following unmodified Fontsource variable fonts.

- @fontsource-variable/geist 5.3.1 (OFL-1.1)
Copyright 2024 The Geist Project Authors (https://github.com/vercel/geist-font) Geist-Italic[wght].ttf: Copyright 2024 The Geist Project Authors (https://github.com/vercel/geist-font)

- @fontsource-variable/lora 5.3.1 (OFL-1.1)
Copyright 2011 The Lora Project Authors (https://github.com/cyrealtype/Lora-Cyrillic), with Reserved Font Name "Lora". Lora-Italic[wght].ttf: Copyright 2011 The Lora Project Authors (https://github.com/cyrealtype/Lora-Cyrillic), with Reserved Font Name "Lora".

- @fontsource-variable/noto-sans-sc 5.3.2 (OFL-1.1)
Google Inc.

- @fontsource-variable/noto-serif-sc 5.3.2 (OFL-1.1)
Google Inc.

The following SIL Open Font License applies to all four families.

This Font Software is licensed under the SIL Open Font License, Version 1.1.
This license is copied below, and is also available with a FAQ at:
http://scripts.sil.org/OFL


-----------------------------------------------------------
SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007
-----------------------------------------------------------

PREAMBLE
The goals of the Open Font License (OFL) are to stimulate worldwide
development of collaborative font projects, to support the font creation
efforts of academic and linguistic communities, and to provide a free and
open framework in which fonts may be shared and improved in partnership
with others.

The OFL allows the licensed fonts to be used, studied, modified and
redistributed freely as long as they are not sold by themselves. The
fonts, including any derivative works, can be bundled, embedded,
redistributed and/or sold with any software provided that any reserved
names are not used by derivative works. The fonts and derivatives,
however, cannot be released under any other type of license. The
requirement for fonts to remain under this license does not apply
to any document created using the fonts or their derivatives.

DEFINITIONS
"Font Software" refers to the set of files released by the Copyright
Holder(s) under this license and clearly marked as such. This may
include source files, build scripts and documentation.

"Reserved Font Name" refers to any names specified as such after the
copyright statement(s).

"Original Version" refers to the collection of Font Software components as
distributed by the Copyright Holder(s).

"Modified Version" refers to any derivative made by adding to, deleting,
or substituting -- in part or in whole -- any of the components of the
Original Version, by changing formats or by porting the Font Software to a
new environment.

"Author" refers to any designer, engineer, programmer, technical
writer or other person who contributed to the Font Software.

PERMISSION & CONDITIONS
Permission is hereby granted, free of charge, to any person obtaining
a copy of the Font Software, to use, study, copy, merge, embed, modify,
redistribute, and sell modified and unmodified copies of the Font
Software, subject to the following conditions:

1) Neither the Font Software nor any of its individual components,
in Original or Modified Versions, may be sold by itself.

2) Original or Modified Versions of the Font Software may be bundled,
redistributed and/or sold with any software, provided that each copy
contains the above copyright notice and this license. These can be
included either as stand-alone text files, human-readable headers or
in the appropriate machine-readable metadata fields within text or
binary files as long as those fields can be easily viewed by the user.

3) No Modified Version of the Font Software may use the Reserved Font
Name(s) unless explicit written permission is granted by the corresponding
Copyright Holder. This restriction only applies to the primary font name as
presented to the users.

4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font
Software shall not be used to promote, endorse or advertise any
Modified Version, except to acknowledge the contribution(s) of the
Copyright Holder(s) and the Author(s) or with their explicit written
permission.

5) The Font Software, modified or unmodified, in part or in whole,
must be distributed entirely under this license, and must not be
distributed under any other license. The requirement for fonts to
remain under this license does not apply to any document created
using the Font Software.

TERMINATION
This license becomes null and void if any of the above conditions are
not met.

DISCLAIMER
THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE
COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
OTHER DEALINGS IN THE FONT SOFTWARE.
