# Third-party notices

Dev tools installed by `make setup`: pytest 9.2.0, pytest-cov 7.1.0, pytest-xdist 3.8.0, hypothesis 6.170.17, ruff 0.17.6 and mypy 2.4.1. The build tool hatchling (1.33.0) builds the package. types-jsonschema 4.26.0.20261006 (type hints for the check) is also a dev tool. Each keeps its own license. Licenses as listed in the installed package metadata (check, in your venv: `python -c "from importlib.metadata import metadata; print(metadata('pytest')['License-Expression'])"`, repeated for each name):

- pytest 9.2.0: MIT
- pytest-cov 7.1.0: MIT
- pytest-xdist 3.8.0: MIT
- hypothesis 6.170.17: MPL-2.0
- ruff 0.17.6: MIT
- mypy 2.4.1: MIT
- types-jsonschema 4.26.0.20261006: Apache-2.0

Runtime Python dependencies, used by the flow schema check: jsonschema 4.26.0, and the packages it installs: attrs 26.1.0, jsonschema-specifications 2025.9.1, referencing 0.37.0, rpds-py 2026.9.1 and, for referencing on this Python, typing-extensions 4.16.0 (the versions are pinned with hashes in `requirements-dev.txt`). Licenses as listed in the installed package metadata (same check as above):

- jsonschema 4.26.0: MIT
- attrs 26.1.0: MIT
- jsonschema-specifications 2025.9.1: MIT
- referencing 0.37.0: MIT
- rpds-py 2026.9.1: MIT
- typing-extensions 4.16.0: PSF-2.0

Third-party file in this repo: `src/ledgerpower/schemas/workflowdefinition-2016-06-01.json`, the Logic Apps workflow definition schema, copied unchanged from [this file at a pinned commit](https://github.com/Azure/logicapps-migration-agent/blob/9138077cc6b104178aeab388aec2ba6ebadd1aa3/src/workflowSchema/workflowDefinitionSchema.json). MIT License, Copyright (c) 2026 Microsoft Corporation; the text is in `src/ledgerpower/schemas/LICENSE-workflowdefinition.txt`. The repo license does not cover these two files. Check the license: `gh api "repos/Azure/logicapps-migration-agent/contents/LICENSE?ref=9138077cc6b104178aeab388aec2ba6ebadd1aa3" -H "Accept: application/vnd.github.raw+json"`

hatchling is the build backend and is not installed in the check environment. Its license is MIT. Check: `gh api repos/pypa/hatch/license --jq .license.spdx_id`.

Node dev tools for the code component (`component/package.json`, installed by `make setup` with `npm ci` from `component/package-lock.json`). The component bundle holds the component's own code and small helper code that the build tools write into it. Licenses as listed in the installed `package.json` of each package (check, in `component/`: `node -p "require('./node_modules/vitest/package.json').license"`, repeated for each name):

- vitest 5.1.2: MIT
- @vitest/coverage-v8 5.1.2: MIT
- fast-check 4.11.0: MIT
- jsdom 31.0.1: MIT
- axe-core 4.14.1: MPL-2.0
- eslint 9.39.5: MIT
- @eslint/js 9.39.5: MIT
- typescript-eslint 8.74.0: MIT
- eslint-plugin-promise 7.3.0: ISC
- globals 15.15.0: MIT
- @microsoft/eslint-plugin-power-apps 0.2.51: MIT
- typescript 5.9.3: Apache-2.0
- @types/node 22.20.7: MIT
- @types/powerapps-component-framework 1.3.18: MIT
- pcf-scripts 1.51.1 and pcf-start 1.51.1: "SEE LICENSE IN LICENSE". The package file `LICENSE` is titled "Microsoft Software License Terms, Microsoft PowerApps CLI". Read the terms before you install them.

Licenses in the lock file (run in `component/`; a package with no license field shows as "none", and its installed `package.json` has to be read by hand):

`node -e 'const c={};for(const[k,v]of Object.entries(require("./package-lock.json").packages)){if(k){const l=v.license||"none";c[l]=(c[l]||0)+1}}console.log(c)'`

At the time of writing the licenses named are MIT, Apache-2.0, ISC, BSD-2-Clause, BSD-3-Clause, MPL-2.0, BlueOak-1.0.0, 0BSD, CC-BY-4.0, Python-2.0 and "SEE LICENSE IN LICENSE", and a few packages show "none".

- pcf-scripts and pcf-start: Microsoft's terms (file `LICENSE`, "Microsoft Software License Terms, Microsoft PowerApps CLI"). Section 1 of those terms grants the right to install and use copies to develop and test applications. These two packages are development tools only and are not redistributed. Check that the build output holds none of them: `make node-build` greps the built bundle (`bundle.js` under the `out` folder) for the dev tool names and fails on a hit.
- The built bundle is copied into `demo/index.html`. Besides this repo's code it holds the webpack runtime code (webpack, MIT) and helper functions written by Babel (@babel/helpers, MIT). The same bundle is in the zip that `make pack` builds. That code keeps its own license, shown under "Code inside the component bundle" below, and is excluded from the all rights reserved notice. Check, in `component/`: `node -p "require('./node_modules/webpack/package.json').license"` and the same for `@babel/helpers`; the texts are the `LICENSE` files of the two packages.
- caniuse-lite (a dependency of the build tools, license CC-BY-4.0): attribution is to the caniuse.com data authors. Its data is not in the bundle (the same grep checks the name).
- Microsoft.PowerApps.MSBuild.Pcf 1.52.1 (pinned in `component/component.pcfproj`): never restored here, so only its `.nuspec` and `LICENSE.txt` were read from the nupkg on nuget.org. The license is the same Microsoft terms ("Microsoft Software License Terms, Microsoft PowerApps CLI"), which allow use to develop and test your applications. The `.nuspec` marks it a development dependency.

synthbiz 0.3.0 (the author's own project, installed by `make setup` at commit 5ce1ee1e0b555e52c168f271303bb99308a3eaa7, used by the tests, `tools/seed_approvals.py`, `tools/build_demo.py` and `scripts/reproduce_readme.py`): all rights reserved by the same author, and its data is not stored in the repo except for the values on the demo pages. See [DATA.md](DATA.md) for the check commands. The repo license does not cover the synthbiz code or its data.

GitHub Actions used by the workflow are pinned by commit hash in `.github/workflows/ci.yml` and are not stored in the repo. License of each repository as GitHub reports it (check: `gh api repos/actions/checkout/license --jq .license.spdx_id`, repeated for each name):

- actions/checkout 7.0.1: MIT
- astral-sh/setup-uv 10.4.0: MIT
- actions/setup-dotnet 6.1.0: MIT
- actions/setup-node 7.1.0: MIT
- actions/upload-artifact 7.0.2: MIT

Microsoft tools, not redistributed (restored from NuGet when `make setup` runs):

- Microsoft.PowerApps.CLI.Tool 2.16.1: Microsoft's own license terms, in the package file `LICENSE.md`. The package marks license acceptance as required (`requireLicenseAcceptance` in its `.nuspec`). Read the terms before you restore it.
- Microsoft.PowerApps.MSBuild.Solution 1.52.1: Microsoft's own license terms, in the package file `LICENSE.txt`. Restored by `dotnet build` of the solution project.
- Microsoft.NETFramework.ReferenceAssemblies 1.0.0: restored by `dotnet build`; its `.nuspec` names `https://github.com/Microsoft/dotnet/blob/master/LICENSE` as the license URL.
- The .NET SDK 11.0.100 is installed by the reader. The Homebrew formula lists it as MIT (check: `brew info dotnet --json`).

NuGet packages of the Power Fx test project (`powerfx/LedgerPower.Fx.Tests`), pinned in its `packages.lock.json` and restored from nuget.org by `make fx`. None is stored in the repo or shipped. Licenses as listed in the license expression of each restored `.nuspec`. Check, from the repo root after `make fx`:

```
python3 -c 'import json,os,re,pathlib; root=pathlib.Path(os.environ.get("NUGET_PACKAGES") or os.path.expanduser("~/.nuget/packages")); lock=json.load(open("powerfx/LedgerPower.Fx.Tests/packages.lock.json"))["dependencies"]["net11.0"]; [print(n, e["resolved"], re.findall("<license type=.expression.>([^<]+)<", (root / n.lower() / e["resolved"] / (n.lower() + ".nuspec")).read_text("utf-8-sig"))) for n, e in lock.items()]'
```

- Microsoft.Bcl.AsyncInterfaces 6.0.0: MIT
- Microsoft.CodeCoverage 18.12.0: MIT
- Microsoft.NET.Test.Sdk 18.12.0: MIT
- Microsoft.PowerFx.Core 1.8.1: MIT
- Microsoft.PowerFx.Interpreter 1.8.1: MIT
- Microsoft.PowerFx.Transport.Attributes 1.8.1: MIT
- Microsoft.TestPlatform.ObjectModel 18.12.0: MIT
- Microsoft.TestPlatform.TestHost 18.12.0: MIT
- Microsoft.Win32.Registry 5.0.0: MIT
- System.Security.AccessControl 6.0.1: MIT
- xunit.analyzers 2.3.0: Apache-2.0
- xunit.runner.visualstudio 4.0.1: Apache-2.0
- xunit.v3.assert 4.0.3: Apache-2.0
- xunit.v3.common 4.0.3: Apache-2.0
- xunit.v3.core.mtp-off 4.0.3: Apache-2.0
- xunit.v3.extensibility.core 4.0.3: Apache-2.0
- xunit.v3.mtp-off 4.0.3: Apache-2.0
- xunit.v3.runner.common 4.0.3: Apache-2.0
- xunit.v3.runner.inproc.console 4.0.3: Apache-2.0
- YamlDotNet 18.1.0: MIT

Microsoft documentation: the command names, the layout facts in docs/spec.md and some connector names in the flow were read from learn.microsoft.com pages (URLs and read dates are in the spec, the ADRs, docs/local-limits.md and docs/benchmark.md). No documentation text is copied; the one Microsoft file copied into the repo is the schema named above. Power Platform, Dataverse and Power Fx are trademarks of Microsoft, and this repo is not affiliated with Microsoft.

## Code inside the component bundle

webpack runtime code (webpack 5.113.0), MIT License:

```
Copyright JS Foundation and other contributors

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files (the
'Software'), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to
the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED 'AS IS', WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

Babel helper code (@babel/helpers 7.29.15), MIT License:

```
MIT License

Copyright (c) 2014-present Sebastian McKenzie and other contributors
Copyright (c) 2014-present, Facebook, Inc. (ONLY ./src/helpers/regenerator* files)

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files (the
"Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to
the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE
LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```
