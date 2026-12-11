import requests
from azure.identity import AzureCliCredential

FABRIC_SCOPE = "https://api.fabric.microsoft.com/.default"
POWERBI_SCOPE = "https://analysis.windows.net/powerbi/api/.default"
STORAGE_SCOPE = "https://storage.azure.com/.default"
SQL_SCOPE = "https://database.windows.net/.default"
FABRIC_API = "https://api.fabric.microsoft.com/v1"
POWERBI_ADMIN_API = "https://api.powerbi.com/v1.0/myorg/admin"


def build_session(scope=FABRIC_SCOPE, credential=None):
    token = (credential or AzureCliCredential()).get_token(scope).token
    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {token}"
    return session
