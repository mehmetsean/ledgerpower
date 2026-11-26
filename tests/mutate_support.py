ROLES = "solution/src/Roles/Ledgerpower"
ENTITIES = "solution/src/Entities"
RELATION = "solution/src/Other/Relationships/tzk_invoice.xml"
FLOW = (
    "solution/src/Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json"
)
SWAGGER = "connector/apiDefinition.swagger.json"
SETTINGS = "solution/deployment-settings.json"
END = "</RolePrivileges>"
APPROVALS = "/providers/Microsoft.PowerApps/apis/shared_approvals"


def privilege(name: str) -> str:
    return f'<RolePrivilege name="{name}" level="Local" />' + END


PRIMARY_NAME = (
    '<attribute PhysicalName="tzk_name">'
    "<Type>nvarchar</Type>"
    "<Name>tzk_name</Name>"
    "<LogicalName>tzk_name</LogicalName>"
    "<RequiredLevel>required</RequiredLevel>"
    "<DisplayMask>PrimaryName|ValidForAdvancedFind|ValidForCreate|ValidForUpdate</DisplayMask>"
    "<IsCustomField>1</IsCustomField>"
    "<MaxLength>100</MaxLength>"
    "<displaynames>"
    '<displayname description="Approval number" languagecode="1033" />'
    "</displaynames>"
    "</attribute>"
)
REFERENCE = (
    "<connectionreference "
    'connectionreferencelogicalname="tzk_ledgerpower_approvals">\r\n'
    "      <connectionreferencedisplayname>ledgerpower Approvals"
    "</connectionreferencedisplayname>\r\n"
    f"      <connectorid>{APPROVALS}</connectorid>\r\n"
    "      <iscustomizable>1</iscustomizable>\r\n"
    "      <statecode>0</statecode>\r\n"
    "      <statuscode>1</statuscode>\r\n"
    "    </connectionreference>"
)
FIRST_REFERENCE = (
    "    {\n"
    '      "LogicalName": "tzk_ledgerpower_approvals",\n'
    '      "ConnectionId": "",\n'
    f'      "ConnectorId": "{APPROVALS}"\n'
    "    },\n"
)
LAST_VARIABLE = '"SchemaName": "tzk_approveremail",\n      "Value": ""\n    }'
LEFTOVER = ',\n    {\n      "SchemaName": "tzk_leftover",\n      "Value": ""\n    }'
ASSIGNED = "\"@parameters('Approver email (tzk_approveremail)')"

EXPECTED: dict[str, tuple[str, str, str | None]] = {
    "broken-role-xml": (f"{ROLES} Approver.xml", f"  {END}\n", "  \n"),
    "broken-flow-json": (
        FLOW,
        '"schemaVersion": "1.0.0.0"\n}\n',
        '"schemaVersion": "1.0.0.0"\n',
    ),
    "column-without-prefix": (
        f"{ENTITIES}/tzk_vendor/Entity.xml",
        "<Name>tzk_vendorcode</Name>",
        "<Name>vendorcode</Name>",
    ),
    "role-with-delete": (
        f"{ROLES} Approver.xml",
        END,
        privilege("prvDeletetzk_invoice"),
    ),
    "clerk-writes-approval": (
        f"{ROLES} Clerk.xml",
        END,
        privilege("prvWritetzk_approval"),
    ),
    "reader-writes": (f"{ROLES} Reader.xml", END, privilege("prvWritetzk_invoice")),
    "lookup-to-unknown-table": (
        RELATION,
        "<ReferencedEntityName>tzk_invoice</ReferencedEntityName>",
        "<ReferencedEntityName>tzk_ghost</ReferencedEntityName>",
    ),
    "money-limit-changed": (
        f"{ENTITIES}/tzk_invoice/Entity.xml",
        "<MaxValue>21474836.47</MaxValue>",
        "<MaxValue>1000000000000</MaxValue>",
    ),
    "cascade-delete": (
        RELATION,
        "<CascadeDelete>Restrict</CascadeDelete>",
        "<CascadeDelete>Cascade</CascadeDelete>",
    ),
    "app-without-table": (
        "solution/src/AppModules/tzk_ledgerpower/AppModule.xml",
        '<AppModuleComponent type="1" schemaName="tzk_vendor" />',
        "",
    ),
    "dangling-run-after": (
        FLOW,
        '"Record_decision": {\n          "runAfter": {\n'
        '            "Update_invoice_status": [',
        '"Record_decision": {\n          "runAfter": {\n'
        '            "Update_invoice_status_old": [',
    ),
    "missing-connection-reference": (
        "solution/src/Other/Customizations.xml",
        REFERENCE,
        "",
    ),
    "unknown-flow-column": (
        FLOW,
        '"item/tzk_decision": 512900003',
        '"item/tzk_decision_old": 512900003',
    ),
    "approval-without-failure-path": (
        FLOW,
        '"Wait_for_approval": [\n              "Succeeded",\n'
        '              "TimedOut"\n',
        '"Wait_for_approval": [\n              "Succeeded"\n',
    ),
    "literal-email-in-flow": (
        FLOW,
        ASSIGNED + '"',
        ASSIGNED + ' someone@example.invalid"',
    ),
    "missing-variable-definition": (
        "solution/src/environmentvariabledefinitions/tzk_approvalthresholdcents/"
        "environmentvariabledefinition.xml",
        "",
        None,
    ),
    "missing-x-ms-summary": (
        SWAGGER,
        ',\n          "x-ms-summary": "Payment terms (days)"',
        "",
    ),
    "repeated-operation-id": (
        SWAGGER,
        '"operationId": "getAging"',
        '"operationId": "listInvoices"',
    ),
    "swagger-version-3": (SWAGGER, '"swagger": "2.0"', '"swagger": "3.0"'),
    "setting-missing": (SETTINGS, FIRST_REFERENCE, ""),
    "connection-id-filled": (
        SETTINGS,
        '"tzk_ledgerpower_approvals",\n      "ConnectionId": ""',
        '"tzk_ledgerpower_approvals",\n      "ConnectionId": "filled-in-by-mistake"',
    ),
    "setting-extra": (SETTINGS, LAST_VARIABLE, LAST_VARIABLE + LEFTOVER),
    "primary-name-column-removed": (
        f"{ENTITIES}/tzk_approval/Entity.xml",
        PRIMARY_NAME,
        "",
    ),
    "element-outside-the-schema": (
        f"{ENTITIES}/tzk_vendor/Entity.xml",
        "</entity>",
        "<tzk_unknown /></entity>",
    ),
}
