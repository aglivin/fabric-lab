import fabric.functions as fn

udf = fn.UserDataFunctions()

SCOPE_QUERY = """
SELECT p.[Restriction], p.[Criterion], p.[Operator], p.[First Value], p.[Second Values]
FROM sec.user_directory AS ud
JOIN sec.TR_AUTH_PERMISSIONS AS p ON p.[User-ID] = ud.user_id
WHERE LOWER(ud.upn) = LOWER(?)
ORDER BY p.[Restriction], p.[Criterion]
"""

BYPASS_QUERY = """
SELECT COUNT(*)
FROM sec.user_directory AS ud
JOIN sec.TR_AUTH_PERMISSIONS_USER_USERGROUPS AS g ON g.[User] = ud.user_id
WHERE LOWER(ud.upn) = LOWER(?) AND g.[Usergroup] = 'g-controlling-all'
"""


@udf.connection(argName="warehouse", alias="wh_gold")
@udf.context(argName="context")
@udf.function()
def my_scope(warehouse: fn.FabricSqlConnection, context: fn.UserDataFunctionContext) -> dict:
    upn = context.executing_user["PreferredUsername"]
    connection = warehouse.connect()
    cursor = connection.cursor()
    cursor.execute(BYPASS_QUERY, upn)
    sees_all = cursor.fetchone()[0] > 0
    cursor.execute(SCOPE_QUERY, upn)
    restrictions: dict[str, list[dict]] = {}
    for restriction, criterion, operator, first_value, second_value in cursor.fetchall():
        restrictions.setdefault(restriction, []).append(
            {"criterion": criterion, "operator": operator, "low": first_value, "high": second_value}
        )
    cursor.close()
    connection.close()
    return {"upn": upn, "sees_all": sees_all, "restrictions": restrictions}
