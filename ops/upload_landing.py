import argparse
import re
from pathlib import Path

from fabric_auth import STORAGE_SCOPE, build_session

GUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
ONELAKE_DFS = "https://onelake.dfs.fabric.microsoft.com"


def landing_url(workspace, lakehouse, file_name, endpoint=ONELAKE_DFS):
    item = lakehouse if GUID.fullmatch(lakehouse) else f"{lakehouse}.Lakehouse"
    return f"{endpoint}/{workspace}/{item}/Files/landing/{file_name}"


def upload_file(session, url, content):
    session.put(url, params={"resource": "file"}).raise_for_status()
    if content:
        session.patch(
            url, params={"action": "append", "position": 0}, data=content
        ).raise_for_status()
    session.patch(
        url, params={"action": "flush", "position": len(content)}
    ).raise_for_status()


def upload_all(session, workspace, lakehouse, data_dir):
    urls = []
    for path in sorted(Path(data_dir).glob("*.csv")):
        url = landing_url(workspace, lakehouse, path.name)
        upload_file(session, url, path.read_bytes())
        urls.append(url)
    return urls


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", default="ws-fabriclab-dev")
    parser.add_argument("--lakehouse", default="lh_bronze")
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()
    session = build_session(STORAGE_SCOPE)
    for url in upload_all(session, args.workspace, args.lakehouse, args.data_dir):
        print(url)


if __name__ == "__main__":
    main()
