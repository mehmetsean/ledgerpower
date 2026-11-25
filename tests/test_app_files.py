import xml.etree.ElementTree as ET
from pathlib import Path

from tests.solution_support import APPROVER, CLERK, INVOICE, READER, ROOT, SOURCE

APP = SOURCE / "AppModules" / "tzk_ledgerpower" / "AppModule.xml"
SITEMAP = SOURCE / "AppModuleSiteMaps" / "tzk_ledgerpower" / "AppModuleSiteMap.xml"
VIEWS = SOURCE / "Entities" / "tzk_invoice" / "SavedQueries"
MANIFEST = ROOT / "component" / "AgingBuckets" / "ControlManifest.Input.xml"
KINDS = {
    "SingleLine.Text": ("nvarchar", None),
    "DateAndTime.DateOnly": ("datetime", "date"),
    "Whole.None": ("int", None),
}


def parse(path: Path) -> ET.Element:
    return ET.fromstring(path.read_text(encoding="utf-8-sig"))


def table_names() -> list[str]:
    return sorted(p.parent.name for p in (SOURCE / "Entities").glob("*/Entity.xml"))


def role_ids() -> list[str]:
    return sorted(
        parse(SOURCE / name).get("id", "") for name in (CLERK, APPROVER, READER)
    )


def view_file() -> Path:
    files = sorted(VIEWS.glob("*.xml"))
    assert len(files) == 1
    return files[0]


def test_app_lists_every_table_once() -> None:
    items = parse(APP).findall("AppModuleComponents/AppModuleComponent")
    names = sorted(i.get("schemaName", "") for i in items if i.get("type") == "1")
    assert names == table_names()
    assert len(names) == 3


def test_app_has_the_site_map_and_the_view() -> None:
    items = parse(APP).findall("AppModuleComponents/AppModuleComponent")
    site_maps = [i.get("schemaName") for i in items if i.get("type") == "62"]
    assert site_maps == ["tzk_ledgerpower"]
    views = [i.get("id") for i in items if i.get("type") == "26"]
    assert views == ["{" + view_file().stem.strip("{}") + "}"]


def test_app_maps_the_three_roles() -> None:
    roles = parse(APP).findall("AppModuleRoleMaps/Role")
    assert sorted(r.get("id", "") for r in roles) == role_ids()
    assert len(roles) == 3


def test_solution_root_component_matches_the_app_id() -> None:
    manifest = parse(SOURCE / "Other" / "Solution.xml")
    items = manifest.findall("SolutionManifest/RootComponents/RootComponent")
    apps = [i.get("id") for i in items if i.get("type") == "80"]
    assert apps == [parse(APP).findtext("AppModuleId")]


def test_solution_root_component_lists_the_site_map() -> None:
    manifest = parse(SOURCE / "Other" / "Solution.xml")
    items = manifest.findall("SolutionManifest/RootComponents/RootComponent")
    maps = [i.get("schemaName") for i in items if i.get("type") == "62"]
    assert maps == [SITEMAP.parent.name]
    assert parse(SITEMAP).tag == "AppModuleSiteMap"
    assert parse(APP).tag == "AppModule"


def test_site_map_points_at_the_tables() -> None:
    areas = parse(SITEMAP).findall("SiteMap/Area/Group/SubArea")
    assert sorted(a.get("Entity", "") for a in areas) == table_names()


def columns() -> dict[str, tuple[str, str | None]]:
    root = parse(SOURCE / INVOICE)
    result = {}
    for item in root.findall("EntityInfo/entity/attributes/attribute"):
        result[item.findtext("Name") or ""] = (
            item.findtext("Type") or "",
            item.findtext("Format"),
        )
    return result


def test_view_cells_and_fetch_columns_exist() -> None:
    view = parse(view_file()).find("savedquery")
    assert view is not None
    cells = [c.get("name", "") for c in view.findall("layoutxml/grid/row/cell")]
    fetched = [
        a.get("name", "") for a in view.findall("fetchxml/fetch/entity/attribute")
    ]
    assert len(cells) == 4
    assert set(cells) <= set(columns())
    assert set(fetched) <= set(columns())
    assert view.findtext("savedqueryid") == "{" + view_file().stem.strip("{}") + "}"


def test_view_binds_the_component_by_its_manifest() -> None:
    manifest = parse(MANIFEST).find("control")
    assert manifest is not None
    namespace = manifest.get("namespace")
    constructor = manifest.get("constructor")
    dataset = manifest.find("data-set")
    assert dataset is not None
    view = parse(view_file())
    control = view.find(
        "savedquery/controlDescriptions/controlDescription/customControl"
    )
    assert control is not None
    assert control.get("name") == f"tzk_{namespace}.{constructor}"
    bound = control.find("data-set")
    assert bound is not None
    assert bound.get("name") == dataset.get("name")
    wanted = {p.get("name"): p.get("of-type") for p in dataset.findall("property-set")}
    mapped = {p.get("name"): p.get("attribute") for p in bound.findall("property-set")}
    assert len(wanted) == 3
    assert set(mapped) == set(wanted)
    table = columns()
    for name, kind in wanted.items():
        column = mapped[name]
        assert column in table
        assert table[column] == KINDS[kind or ""]
