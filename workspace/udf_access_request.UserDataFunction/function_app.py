import fabric.functions as fn

udf = fn.UserDataFunctions()

INSERT_REQUEST = """
INSERT INTO app.access_request (upn, user_group)
OUTPUT INSERTED.request_id
VALUES (?, ?)
"""

INSERT_AUDIT = """
INSERT INTO app.audit_log (request_id, action, actor_upn, new_status)
VALUES (?, 'requested', ?, 'pending')
"""


@udf.connection(argName="sqlDB", alias="sqlapp")
@udf.context(argName="ctx")
@udf.function()
def request_access(sqlDB: fn.FabricSqlConnection, ctx: fn.UserDataFunctionContext, user_group: str) -> dict:
    upn = ctx.executing_user["PreferredUsername"]
    connection = sqlDB.connect()
    cursor = connection.cursor()
    cursor.execute(INSERT_REQUEST, upn, user_group)
    request_id = cursor.fetchone()[0]
    cursor.execute(INSERT_AUDIT, request_id, upn)
    connection.commit()
    cursor.close()
    connection.close()
    return {"request_id": request_id, "upn": upn, "user_group": user_group, "status": "pending"}
