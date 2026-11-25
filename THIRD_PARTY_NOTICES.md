# Third-party notices

Dev tools installed by `make setup`: pytest 9.2.0, pytest-cov 7.1.0, pytest-xdist 3.8.0, hypothesis 6.170.17, ruff 0.17.6 and mypy 2.4.1. The build tool hatchling (1.33.0) builds the package. There are no runtime Python dependencies. Each keeps its own license. Licenses as listed in the installed package metadata (check, in your venv: `python -c "from importlib.metadata import metadata; print(metadata('pytest')['License-Expression'])"`, repeated for each name):

- pytest 9.2.0: MIT
- pytest-cov 7.1.0: MIT
- pytest-xdist 3.8.0: MIT
- hypothesis 6.170.17: MPL-2.0
- ruff 0.17.6: MIT
- mypy 2.4.1: MIT

hatchling is the build backend and is not installed in the check environment. Its license is MIT. Check: `gh api repos/pypa/hatch/license --jq .license.spdx_id`.

Node dev tools for the code component (`component/package.json`, installed by `make setup` with `npm ci` from `component/package-lock.json`). None is shipped inside the component bundle except the component's own code. Licenses as listed in the installed `package.json` of each package (check, in `component/`: `node -p "require('./node_modules/vitest/package.json').license"`, repeated for each name):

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

The lock file lists 633 packages in all. Their `license` fields count as: MIT 502, Apache-2.0 42, ISC 36, BSD-2-Clause 15, MPL-2.0 13, BSD-3-Clause 9, BlueOak-1.0.0 5, "SEE LICENSE IN LICENSE" 2 (the two Microsoft packages above), and one each of 0BSD, CC-BY-4.0 (caniuse-lite) and Python-2.0 (argparse). Six packages have no `license` field in the lock; their installed `package.json` names MIT (dev-ip, limiter, resp-modifier, xmlhttprequest-ssl) or Apache-2.0 (easy-extender, eazy-logger). Count them again with the lock file: `node -e` over `packages[*].license` in `component/package-lock.json`.

Microsoft tools, not redistributed (restored from NuGet when `make setup` runs):

- Microsoft.PowerApps.CLI.Tool 2.16.1: Microsoft's own license terms, in the package file `LICENSE.md`. The package marks license acceptance as required (`requireLicenseAcceptance` in its `.nuspec`). Read the terms before you restore it.
- Microsoft.PowerApps.MSBuild.Pcf, version range `1.*` in `component/component.pcfproj`: asked for by the component project, never restored here, so its license terms were not read.
- Microsoft.PowerApps.MSBuild.Solution 1.52.1: Microsoft's own license terms, in the package file `LICENSE.txt`. Restored by `dotnet build` of the solution project.
- Microsoft.NETFramework.ReferenceAssemblies 1.0.0: restored by `dotnet build`; its `.nuspec` names `https://github.com/Microsoft/dotnet/blob/master/LICENSE` as the license URL.
- The .NET SDK 11.0.100 is installed by the reader. The Homebrew formula lists it as MIT (check: `brew info dotnet --json`).

Microsoft documentation: the command names and the layout facts in docs/spec.md were read from learn.microsoft.com pages (URLs and read dates are in the spec and the ADRs). No Microsoft text or code is copied. Power Platform, Dataverse and Power Fx are trademarks of Microsoft, and this repo is not affiliated with Microsoft.
