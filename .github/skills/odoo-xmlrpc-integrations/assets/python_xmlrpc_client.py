import os
import xmlrpc.client
from xmlrpc.client import Fault, ProtocolError


class OdooXmlRpcClient:
    def __init__(self, url, db, username, password):
        self.url = url.rstrip('/')
        self.db = db
        self.username = username
        self.password = password
        self.common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common", allow_none=True)
        self.models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object", allow_none=True)
        self.uid = None

    def connect(self):
        version = self.common.version()
        self.uid = self.common.authenticate(self.db, self.username, self.password, {})
        if not self.uid:
            raise RuntimeError('Authentication failed')
        return version

    def execute(self, model, method, *args, **kwargs):
        if not self.uid:
            raise RuntimeError('Client is not authenticated')
        try:
            return self.models.execute_kw(
                self.db,
                self.uid,
                self.password,
                model,
                method,
                list(args),
                kwargs,
            )
        except Fault as exc:
            raise RuntimeError(f'Odoo fault calling {model}.{method}: {exc.faultString}') from exc
        except ProtocolError as exc:
            raise RuntimeError(f'HTTP error {exc.errcode} while calling {model}.{method}: {exc.errmsg}') from exc


def main():
    client = OdooXmlRpcClient(
        url=os.environ['ODOO_URL'],
        db=os.environ['ODOO_DB'],
        username=os.environ['ODOO_USERNAME'],
        password=os.environ['ODOO_API_KEY'],
    )
    version = client.connect()
    print('Connected to Odoo', version['server_version'])

    partners = client.execute(
        'res.partner',
        'search_read',
        [('is_company', '=', True)],
        fields=['name', 'email', 'country_id'],
        limit=5,
    )
    for partner in partners:
        print(partner)


if __name__ == '__main__':
    main()