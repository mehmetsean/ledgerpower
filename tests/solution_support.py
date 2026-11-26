import shutil
from pathlib import Path

from ledgerpower.solutioncheck import finder_names

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "solution" / "src"
CLERK = "Roles/Ledgerpower Clerk.xml"
APPROVER = "Roles/Ledgerpower Approver.xml"
READER = "Roles/Ledgerpower Reader.xml"
VENDOR = "Entities/tzk_vendor/Entity.xml"
INVOICE = "Entities/tzk_invoice/Entity.xml"
APPROVAL = "Entities/tzk_approval/Entity.xml"
VENDOR_LINKS = "Other/Relationships/tzk_vendor.xml"
STUBS = "Other/Relationships.xml"
APP = "AppModules/tzk_ledgerpower/AppModule.xml"


def copy_solution(target: Path) -> Path:
    shutil.copytree(SOURCE, target, ignore=finder_names)
    return target


def edit(root: Path, name: str, old: str, new: str) -> None:
    path = root / name
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{name}: {old!r} found {text.count(old)} times"
    path.write_text(text.replace(old, new), encoding="utf-8")


def add_privilege(root: Path, name: str, privilege: str, level: str) -> None:
    line = f'    <RolePrivilege name="{privilege}" level="{level}" />\n'
    edit(root, name, "  </RolePrivileges>", line + "  </RolePrivileges>")
