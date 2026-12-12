from contextlib import closing

import fabric.functions as fn

udf = fn.UserDataFunctions()

KNOWN_USERGROUP = """
SELECT COUNT(*)
FROM sec.TR_AUTH_PERMISSIONS_FACT_VIEW
WHERE [Usergroup] = ?
"""

INSERT_REQUEST = """
INSERT INTO app.access_request (upn, user_group)
OUTPUT INSERTED.request_id
VALUES (?, ?)
"""

INSERT_AUDIT = """
INSERT INTO app.audit_log (request_id, action, actor_upn, new_status)
VALUES (?, 'requested', ?, 'pending')
"""


def require_known_usergroup(warehouse: fn.FabricSqlConnection, usergroup: str) -> None:
    with closing(warehouse.connect()) as connection:
        cursor = connection.cursor()
        cursor.execute(KNOWN_USERGROUP, usergroup)
        if cursor.fetchone()[0] == 0:
            raise fn.UserThrownError("Unknown user group", {"user_group": usergroup})


def insert_request(sqlDB: fn.FabricSqlConnection, upn: str, usergroup: str) -> int:
    with closing(sqlDB.connect()) as connection:
        cursor = connection.cursor()
        cursor.execute(INSERT_REQUEST, upn, usergroup)
        request_id = cursor.fetchone()[0]
        cursor.execute(INSERT_AUDIT, request_id, upn)
        connection.commit()
    return request_id


@udf.connection(argName="sqlDB", alias="sqlapp")
@udf.connection(argName="warehouse", alias="whgold")
@udf.context(argName="ctx")
@udf.function()
def request_access(sqlDB: fn.FabricSqlConnection, warehouse: fn.FabricSqlConnection, ctx: fn.UserDataFunctionContext, usergroup: str) -> dict:
    upn = ctx.executing_user["PreferredUsername"]
    require_known_usergroup(warehouse, usergroup)
    request_id = insert_request(sqlDB, upn, usergroup)
    return {"request_id": request_id, "upn": upn, "user_group": usergroup, "status": "pending"}
