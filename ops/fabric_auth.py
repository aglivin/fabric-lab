import time

import requests
from azure.identity import AzureCliCredential

FABRIC_SCOPE = "https://api.fabric.microsoft.com/.default"
POWERBI_SCOPE = "https://analysis.windows.net/powerbi/api/.default"
STORAGE_SCOPE = "https://storage.azure.com/.default"
SQL_SCOPE = "https://database.windows.net/.default"
FABRIC_API = "https://api.fabric.microsoft.com/v1"
POWERBI_ADMIN_API = "https://api.powerbi.com/v1.0/myorg/admin"


TOKEN_REFRESH_MARGIN_SECONDS = 300


class RefreshingSession(requests.Session):
    def __init__(self, credential, scope):
        super().__init__()
        self.credential = credential
        self.scope = scope
        self.token = None

    def authenticate(self):
        if self.token is None or self.token.expires_on - time.time() < TOKEN_REFRESH_MARGIN_SECONDS:
            self.token = self.credential.get_token(self.scope)
            self.headers["Authorization"] = f"Bearer {self.token.token}"

    def request(self, method, url, **kwargs):
        self.authenticate()
        return super().request(method, url, **kwargs)


def build_session(scope=FABRIC_SCOPE, credential=None):
    return RefreshingSession(credential or AzureCliCredential(), scope)
