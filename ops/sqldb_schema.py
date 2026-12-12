import re

COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
CREATE_OBJECT = re.compile(r"CREATE\s+(SCHEMA|TABLE|VIEW)\s+\[?(\w+)\]?(?:\.\[?(\w+)\]?)?", re.IGNORECASE)
TABLE_ELEMENT = re.compile(r"\[?(\w+)\]?\s+\[?(\w+)\]?\s*(?:\(([^)]*)\))?(.*)", re.DOTALL)
VIEW_SELECT = re.compile(r"\bAS\s+SELECT\s+(.*?)\s+FROM\s", re.IGNORECASE | re.DOTALL)
TRAILING_NAME = re.compile(r"\[?(\w+)\]?\s*$")
NOT_NULL = re.compile(r"\bNOT\s+NULL\b|\bPRIMARY\s+KEY\b|\bIDENTITY\b", re.IGNORECASE)
TABLE_CONSTRAINTS = {"constraint", "primary", "foreign", "unique", "check", "index"}
TYPE_SYNONYMS = {"integer": "int", "dec": "decimal"}
DEFAULT_ARGUMENTS = {"datetime2": "7", "datetimeoffset": "7", "time": "7", "decimal": "18,0", "numeric": "18,0"}
DOUBLE_BYTE_TYPES = {"nvarchar", "nchar"}
LENGTH_TYPES = {"varchar", "char", "varbinary", "binary"} | DOUBLE_BYTE_TYPES
SCALE_TYPES = {"datetime2", "datetimeoffset", "time"}
PRECISION_TYPES = {"decimal", "numeric"}
CATALOG_COLUMNS_QUERY = """
SELECT c.name, t.name, c.max_length, c.precision, c.scale, c.is_nullable
FROM sys.columns AS c
JOIN sys.types AS t ON t.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID(N'{name}') AND c.is_hidden = 0
"""


def created_object(script):
    kind, first, second = CREATE_OBJECT.search(script).groups()
    return kind.upper(), first if second is None else f"{first}.{second}"


def split_top_level(text):
    parts, depth, start = [], 0, 0
    for position, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:position].strip())
            start = position + 1
    return [*parts, text[start:].strip()]


def declared_type(name, arguments):
    base = TYPE_SYNONYMS.get(name.lower(), name.lower())
    if base not in LENGTH_TYPES | SCALE_TYPES | PRECISION_TYPES:
        return base
    values = re.sub(r"\s", "", arguments or DEFAULT_ARGUMENTS.get(base, "1")).lower()
    if base in PRECISION_TYPES and "," not in values:
        values += ",0"
    return f"{base}({values})"


def catalog_type(name, max_length, precision, scale):
    if name in LENGTH_TYPES:
        length = max_length // 2 if name in DOUBLE_BYTE_TYPES else max_length
        return f"{name}({'max' if max_length == -1 else length})"
    if name in SCALE_TYPES:
        return f"{name}({scale})"
    if name in PRECISION_TYPES:
        return f"{name}({precision},{scale})"
    return name


def with_nullability(column_type, nullable):
    return f"{column_type} {'null' if nullable else 'not null'}"


def table_columns(script):
    body = script[script.index("(") + 1 : script.rindex(")")]
    columns = {}
    for element in split_top_level(body):
        name, type_name, arguments, rest = TABLE_ELEMENT.match(element).groups()
        if name.lower() not in TABLE_CONSTRAINTS:
            columns[name.lower()] = with_nullability(declared_type(type_name, arguments), not NOT_NULL.search(rest))
    return columns


def view_columns(script):
    selected = split_top_level(VIEW_SELECT.search(script).group(1))
    return {TRAILING_NAME.search(column).group(1).lower(): None for column in selected}


def project_columns(script):
    text = COMMENT.sub("", script)
    kind, _ = created_object(text)
    return {"TABLE": table_columns, "VIEW": view_columns}[kind](text)


def database_columns(cursor, name):
    cursor.execute(CATALOG_COLUMNS_QUERY.format(name=name))
    return {
        column.lower(): with_nullability(catalog_type(type_name, max_length, precision, scale), nullable)
        for column, type_name, max_length, precision, scale, nullable in cursor.fetchall()
    }


def column_drift(name, project, database):
    drift = [f"{name}: column {column} is missing in the database" for column in project if column not in database]
    drift += [f"{name}: column {column} is not in the project" for column in database if column not in project]
    drift += [
        f"{name}: column {column} is {database[column]}, the project has {expected}"
        for column, expected in project.items()
        if expected and column in database and database[column] != expected
    ]
    return drift
