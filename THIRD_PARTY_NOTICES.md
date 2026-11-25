# Third-party notices

Dev tools installed by `make setup`: pytest 9.2.0, pytest-cov 7.1.0, pytest-xdist 3.8.0, hypothesis 6.170.17, ruff 0.17.6 and mypy 2.4.1. The build tool hatchling (1.33.0) builds the package. There are no runtime Python dependencies. Each keeps its own license. Licenses as listed in the installed package metadata (check, in your venv: `python -c "from importlib.metadata import metadata; print(metadata('pytest')['License-Expression'])"`, repeated for each name):

- pytest 9.2.0: MIT
- pytest-cov 7.1.0: MIT
- pytest-xdist 3.8.0: MIT
- hypothesis 6.170.17: MPL-2.0
- ruff 0.17.6: MIT
- mypy 2.4.1: MIT

hatchling is the build backend and is not installed in the check environment. Its license is MIT. Check: `gh api repos/pypa/hatch/license --jq .license.spdx_id`.

Microsoft tools, not redistributed (restored from NuGet when `make setup` runs):

- Microsoft.PowerApps.CLI.Tool 2.16.1: Microsoft's own license terms, in the package file `LICENSE.md`. The package marks license acceptance as required (`requireLicenseAcceptance` in its `.nuspec`). Read the terms before you restore it.
- Microsoft.PowerApps.MSBuild.Solution 1.52.1: Microsoft's own license terms, in the package file `LICENSE.txt`. Restored by `dotnet build` of the solution project.
- Microsoft.NETFramework.ReferenceAssemblies 1.0.0: restored by `dotnet build`; its `.nuspec` names `https://github.com/Microsoft/dotnet/blob/master/LICENSE` as the license URL.
- The .NET SDK 11.0.100 is installed by the reader. The Homebrew formula lists it as MIT (check: `brew info dotnet --json`).

Microsoft documentation: the command names and the layout facts in docs/spec.md were read from learn.microsoft.com pages (URLs and read dates are in the spec and the ADRs). No Microsoft text or code is copied. Power Platform, Dataverse and Power Fx are trademarks of Microsoft, and this repo is not affiliated with Microsoft.
