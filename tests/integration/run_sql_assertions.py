import argparse
import re
import struct
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

SQL_SCOPE = "https://database.windows.net/.default"
SQL_COPT_SS_ACCESS_TOKEN = 1256
GO = re.compile(r"^\s*GO\s*;?\s*$", re.IGNORECASE | re.MULTILINE)
MAX_REPORTED_ROWS = 20


@dataclass
class Assertion:
    name: str
    batches: list[str]


@dataclass
class Result:
    name: str
    result_sets: list[tuple[list[str], list[tuple]]] = field(default_factory=list)
    error: str | None = None
    skipped: bool = False
    seconds: float = 0.0

    @property
    def rows(self) -> list[tuple]:
        return [row for _, rows in self.result_sets for row in rows]

    @property
    def passed(self) -> bool:
        return not self.skipped and self.error is None and not self.rows


def split_batches(sql: str) -> list[str]:
    return [batch.strip() for batch in GO.split(sql) if batch.strip()]


def sql_files(paths: list[Path]) -> list[Path]:
    files = []
    for path in paths:
        files.extend(sorted(path.glob("*.sql")) if path.is_dir() else [path])
    return files


def load_assertions(paths: list[Path]) -> list[Assertion]:
    return [Assertion(path.stem, split_batches(path.read_text(encoding="utf-8"))) for path in sql_files(paths)]


def token_struct(credential) -> bytes:
    token = credential.get_token(SQL_SCOPE).token.encode("utf-16-le")
    return struct.pack(f"<I{len(token)}s", len(token), token)


def connection_string(server: str, database: str) -> str:
    host = server if "," in server else f"{server},1433"
    return f"Server={host};Database={database};Encrypt=yes;TrustServerCertificate=no"


def connect(server: str, database: str, credential=None):
    import mssql_python
    from azure.identity import AzureCliCredential

    return mssql_python.connect(
        connection_string(server, database),
        autocommit=True,
        attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct(credential or AzureCliCredential())},
    )


def failing_result_sets(cursor) -> list[tuple[list[str], list[tuple]]]:
    found = []
    while True:
        if cursor.description:
            columns = [column[0] for column in cursor.description]
            rows = [tuple(row) for row in cursor.fetchall()]
            if rows:
                found.append((columns, rows))
        if not cursor.nextset():
            return found


def run_batches(cursor, batches: list[str]) -> list[tuple[list[str], list[tuple]]]:
    found = []
    for batch in batches:
        cursor.execute(batch)
        found += failing_result_sets(cursor)
    return found


def run_assertion(cursor, assertion: Assertion, clock=time.perf_counter) -> Result:
    started = clock()
    result = Result(assertion.name)
    try:
        result.result_sets = run_batches(cursor, assertion.batches)
    except Exception as error:  # noqa: BLE001
        result.error = f"{type(error).__name__}: {error}"
    result.seconds = clock() - started
    return result


def describe_failure(result: Result) -> str:
    if result.error:
        return result.error
    lines = []
    for columns, rows in result.result_sets:
        lines.append(f"{len(rows)} unexpected row(s); columns: {', '.join(columns)}")
        lines += [" | ".join(str(value) for value in row) for row in rows[:MAX_REPORTED_ROWS]]
    return "\n".join(lines)


def to_junit(suite: str, results: list[Result]) -> str:
    testsuite = ET.Element(
        "testsuite",
        name=suite,
        tests=str(len(results)),
        failures=str(sum(1 for r in results if r.rows and not r.error)),
        errors=str(sum(1 for r in results if r.error)),
        skipped=str(sum(1 for r in results if r.skipped)),
        time=f"{sum(r.seconds for r in results):.3f}",
    )
    for result in results:
        case = ET.SubElement(testsuite, "testcase", classname=suite, name=result.name, time=f"{result.seconds:.3f}")
        if result.skipped:
            ET.SubElement(case, "skipped", message="dry run")
        elif result.error:
            ET.SubElement(case, "error", message=result.error.splitlines()[0][:200]).text = result.error
        elif result.rows:
            ET.SubElement(case, "failure", message=f"{len(result.rows)} unexpected row(s)").text = describe_failure(result)
    root = ET.Element("testsuites")
    root.append(testsuite)
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def print_summary(results: list[Result]) -> None:
    for result in results:
        status = "SKIP" if result.skipped else "PASS" if result.passed else "FAIL"
        print(f"{status} {result.name} ({result.seconds:.1f}s)")
        if status == "FAIL":
            print("  " + describe_failure(result).replace("\n", "\n  "))


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Run zero-row SQL assertions against a Fabric SQL endpoint")
    parser.add_argument("--server", help="SQL connection string host, e.g. xxx.datawarehouse.fabric.microsoft.com")
    parser.add_argument("--database", help="Warehouse or SQL database name")
    parser.add_argument("--setup", type=Path, action="append", default=[], help="SQL file or folder run before the assertions")
    parser.add_argument("--assertions", type=Path, action="append", required=True, help="SQL file or folder of assertions")
    parser.add_argument("--suite", default="sql-assertions")
    parser.add_argument("--junit", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Parse files and write a skipped report without connecting")
    args = parser.parse_args(argv)
    if not args.dry_run and not (args.server and args.database):
        parser.error("--server and --database are required unless --dry-run is set")
    return args


def main(argv=None, connect_fn=connect) -> int:
    args = parse_args(argv)
    setup = load_assertions(args.setup)
    assertions = load_assertions(args.assertions)
    if not assertions:
        print("no assertions found", file=sys.stderr)
        return 2
    if args.dry_run:
        results = [Result(assertion.name, skipped=True) for assertion in assertions]
    else:
        connection = connect_fn(args.server, args.database)
        try:
            cursor = connection.cursor()
            for script in setup:
                run_batches(cursor, script.batches)
            results = [run_assertion(cursor, assertion) for assertion in assertions]
        finally:
            connection.close()
    print_summary(results)
    if args.junit:
        args.junit.parent.mkdir(parents=True, exist_ok=True)
        args.junit.write_text(to_junit(args.suite, results), encoding="utf-8")
    return 0 if all(result.passed or result.skipped for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
