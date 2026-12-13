"""A small QuickBooks Online client: OAuth refresh, query, create. Used by the desk's CLI (desk/_tools/qbo.py),
by 06_post when posting is switched on, and by the tools A/B to check what each variant actually did.

Config from the environment (.env): QUICKBOOKS_CLIENT_ID, QUICKBOOKS_CLIENT_SECRET, QUICKBOOKS_REALM_ID,
QUICKBOOKS_REFRESH_TOKEN (first run only), QUICKBOOKS_ENVIRONMENT (sandbox|production).
Rotated tokens go to .qbo_tokens.json (gitignored): Intuit issues a new refresh token on refresh.
"""

import json
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")  # whoever calls it (the CLI, 06_post, the A/B) gets the keys; set variables win
STORE = ROOT / ".qbo_tokens.json"
MAP = ROOT / ".qbo_map.json"  # our account codes and vendor ids -> this QBO company's ids (written by seed)
TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
HOSTS = {"sandbox": "https://sandbox-quickbooks.api.intuit.com", "production": "https://quickbooks.api.intuit.com"}
MINOR_VERSION = "75"  # ponytail: pinned; check Intuit's minor-version page if a call is refused for its version
# Account type and subtype by the code's first digit; QuickBooks refuses a fixed asset without a subtype.
TYPES = {"1": ("Fixed Asset", "MachineryAndEquipment"), "5": ("Cost of Goods Sold", "SuppliesMaterialsCogs")}
EXPENSE = ("Expense", "SuppliesMaterials")
TAX_ACCOUNT = "6990 Sales Tax on Purchases"  # bills carry tax as a line; the chart of accounts AP codes to omits it


class QBOError(Exception):
    pass


def configured() -> bool:
    return all(os.getenv(k) for k in ("QUICKBOOKS_CLIENT_ID", "QUICKBOOKS_CLIENT_SECRET", "QUICKBOOKS_REALM_ID"))


class QBO:
    def __init__(self, transport: httpx.BaseTransport | None = None, store: Path = STORE):
        if not configured():
            raise QBOError("QuickBooks isn't configured: set QUICKBOOKS_CLIENT_ID, _SECRET and _REALM_ID in .env")
        self.realm, self.store = os.environ["QUICKBOOKS_REALM_ID"], store
        self.base = f"{HOSTS[os.getenv('QUICKBOOKS_ENVIRONMENT', 'sandbox')]}/v3/company/{self.realm}"
        self.http = httpx.Client(transport=transport, timeout=30)

    def _token(self) -> str:
        t = json.loads(self.store.read_text()) if self.store.exists() else {}
        if t.get("access_token") and t.get("expires_at", 0) > time.time() + 60:
            return t["access_token"]
        refresh = t.get("refresh_token") or os.getenv("QUICKBOOKS_REFRESH_TOKEN")
        if not refresh:
            raise QBOError("no refresh token: set QUICKBOOKS_REFRESH_TOKEN in .env")
        r = self.http.post(TOKEN_URL, data={"grant_type": "refresh_token", "refresh_token": refresh},
                           auth=(os.environ["QUICKBOOKS_CLIENT_ID"], os.environ["QUICKBOOKS_CLIENT_SECRET"]),
                           headers={"Accept": "application/json"})
        if r.status_code != 200:
            raise QBOError(f"token refresh failed: {r.status_code} {r.text[:200]}")
        body = r.json()
        t = {"access_token": body["access_token"], "refresh_token": body["refresh_token"],
             "expires_at": time.time() + body["expires_in"]}
        self.store.write_text(json.dumps(t))
        self.store.chmod(0o600)
        return t["access_token"]

    def _call(self, method: str, path: str, **kw) -> dict:
        r = self.http.request(method, f"{self.base}/{path}", params={"minorversion": MINOR_VERSION} | kw.pop(
            "params", {}), headers={"Authorization": f"Bearer {self._token()}", "Accept": "application/json"}, **kw)
        if r.status_code >= 400:
            raise QBOError(f"{method} {path}: {r.status_code} {r.text[:300]}")
        return r.json()

    def query(self, sql: str) -> list[dict]:
        resp = self._call("GET", "query", params={"query": sql})["QueryResponse"]
        return next((v for v in resp.values() if isinstance(v, list)), [])

    def create(self, entity: str, body: dict) -> dict:
        return self._call("POST", entity.lower(), json=body)[entity]

    def find(self, entity: str, field: str, value: str) -> dict | None:
        escaped = value.replace("'", "\\'")  # QBO's query language escapes quotes with a backslash
        rows = self.query(f"select * from {entity} where {field} = '{escaped}'")
        return rows[0] if rows else None

    def seed(self, chart: dict[str, str], vendors: list[dict]) -> dict:
        """Make sure the desk's accounts and vendors exist in this company; save and return the id map."""
        accounts = {}
        for code, name in {**chart, TAX_ACCOUNT.split()[0]: TAX_ACCOUNT.split(" ", 1)[1]}.items():
            full = f"{code} {name}"
            kind, sub = TYPES.get(code[0], EXPENSE)
            a = self.find("Account", "Name", full) or self.create(
                "Account", {"Name": full, "AccountType": kind, "AccountSubType": sub})
            accounts[code] = a["Id"]
        ids = {}
        for v in vendors:
            got = self.find("Vendor", "DisplayName", v["name"]) or self.create("Vendor", {"DisplayName": v["name"]})
            ids[v["id"]] = got["Id"]
        m = {"realm": self.realm, "accounts": accounts, "vendors": ids}
        MAP.write_text(json.dumps(m, indent=1))
        return m


def to_qbo_bill(bill: dict, id_map: dict) -> dict:
    """core.build_bill's bill (our account codes and vendor id) as the QBO Bill the API takes."""
    acct = id_map["accounts"]
    return {"VendorRef": {"value": id_map["vendors"][bill["VendorRef"]]}, "DocNumber": bill["DocNumber"],
            "TxnDate": bill["TxnDate"],
            "Line": [{"DetailType": "AccountBasedExpenseLineDetail", "Amount": ln["Amount"],
                      "Description": ln["Description"],
                      "AccountBasedExpenseLineDetail": {"AccountRef": {"value": acct[
                          TAX_ACCOUNT.split()[0] if ln["AccountRef"] == "sales_tax" else ln["AccountRef"]]}}}
                     for ln in bill["Line"]]}
