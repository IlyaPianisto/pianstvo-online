"""
Platega API Client

@see https://docs.platega.io/llms.txt
"""

import hashlib
import hmac
import json
import time
from base64 import b64encode
from typing import Dict, Any, Optional, List, Union
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from .exceptions import PlategaAPIError


class Platega:
    """
    Main class for interacting with Platega API

    Example:
        client = Platega('merchant_id', 'secret')
        result = client.create_payment(1000, 'RUB', Platega.METHOD_SBP_QR)
    """

    API_URL = 'https://app.platega.io'
    VERSION = '1.1.0'

    # Payment methods (PaymentMethodInt)
    METHOD_SBP_QR = 2           # СБП QR + Sberpay
    METHOD_ERIP = 3             # ЕРИП
    METHOD_CARDS_RUB = 10       # Legacy; prefer METHOD_CARD_ACQUIRING
    METHOD_CARD_ACQUIRING = 11  # Карточный эквайринг
    METHOD_INTERNATIONAL = 12   # Международная оплата
    METHOD_CRYPTO = 13          # Криптовалюта
    METHOD_SUBSCRIPTION = 6     # Рекуррентная СБП-подписка

    INTERVAL_DAY = 1
    INTERVAL_WEEK = 2
    INTERVAL_MONTH = 3
    INTERVAL_YEAR = 4

    STATUS_PENDING = 'PENDING'
    STATUS_CONFIRMED = 'CONFIRMED'
    STATUS_CANCELED = 'CANCELED'
    STATUS_CHARGEBACKED = 'CHARGEBACKED'

    def __init__(self, merchant_id: str, secret: str, timeout: int = 30):
        self.merchant_id = merchant_id
        self.secret = secret
        self.timeout = timeout

    def create_payment(
        self,
        amount: float,
        currency: str,
        payment_method: Optional[int] = None,
        description: str = None,
        return_url: str = None,
        failed_url: str = None,
        payload: str = None,
        metadata: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        """
        Create a new payment.

        With payment_method — POST /transaction/process
        Without payment_method (None) — POST /v2/transaction/process
        """
        data: Dict[str, Any] = {
            'paymentDetails': {
                'amount': float(amount),
                'currency': str(currency)
            }
        }

        if description:
            data['description'] = str(description)
        if return_url:
            data['return'] = str(return_url)
        if failed_url:
            data['failedUrl'] = str(failed_url)
        if payload:
            data['payload'] = str(payload)
        if metadata:
            data['metadata'] = metadata

        if payment_method is None:
            return self._request('POST', '/v2/transaction/process', data)

        data['paymentMethod'] = int(payment_method)
        return self._request('POST', '/transaction/process', data)

    def get_payment_status(self, transaction_id: str) -> Dict[str, Any]:
        return self._request('GET', f'/transaction/{transaction_id}')

    def get_transaction_qr(self, transaction_id: str) -> Dict[str, Any]:
        return self._request('GET', f'/transaction/{transaction_id}/qr')

    def get_rate(
        self,
        payment_method: int,
        currency_from: str,
        currency_to: str
    ) -> Dict[str, Any]:
        params = urlencode({
            'merchantId': self.merchant_id,
            'paymentMethod': payment_method,
            'currencyFrom': currency_from,
            'currencyTo': currency_to
        })
        return self._request('GET', f'/rates/payment_method_rate?{params}')

    def get_balances(self) -> Any:
        return self._request('GET', '/balance/all')

    def is_cancel_supported(self, transaction_id: str) -> Dict[str, Any]:
        return self._request(
            'GET',
            f'/transaction/{transaction_id}/cancel-supported',
            extra_headers={'Accept': 'text/plain, application/json'}
        )

    def cancel_transaction(self, transaction_id: str) -> Dict[str, Any]:
        return self._request(
            'POST',
            f'/transaction/{transaction_id}/cancel',
            extra_headers={'Accept': 'text/plain, application/json'}
        )

    def get_conversions(
        self,
        from_dt: str,
        to_dt: str,
        page: Union[int, str] = 1,
        size: Union[int, str] = 20
    ) -> Dict[str, Any]:
        params = urlencode({
            'from': from_dt,
            'to': to_dt,
            'page': str(page),
            'size': str(size)
        })
        return self._request(
            'GET',
            f'/transaction/balance-unlock-operations?{params}',
            extra_headers={'Accept': 'text/plain, application/json'}
        )

    def create_subscription(
        self,
        amount: float,
        currency: str,
        interval: int,
        description: str
    ) -> Dict[str, Any]:
        data = {
            'paymentMethod': self.METHOD_SUBSCRIPTION,
            'paymentDetails': {
                'amount': int(amount),
                'currency': str(currency),
                'interval': int(interval)
            },
            'description': str(description)
        }
        return self._request('POST', '/transaction/process', data)

    def get_subscription(self, subscription_id: str) -> Dict[str, Any]:
        return self._request('GET', f'/subscription/{subscription_id}')

    def list_subscriptions(self, **filters) -> Dict[str, Any]:
        allowed = ('status', 'from', 'to', 'page', 'size')
        query = {k: str(v) for k, v in filters.items() if k in allowed and v is not None}
        endpoint = '/subscription'
        if query:
            endpoint += '?' + urlencode(query)
        return self._request('GET', endpoint)

    def cancel_subscription(self, subscription_id: str) -> Dict[str, Any]:
        return self._request('POST', f'/subscription/{subscription_id}/cancel')

    def get_cards(self, only_active: Optional[bool] = None) -> Any:
        path = '/api/v1/cards'
        if only_active is not None:
            path += '?onlyActive=' + ('true' if only_active else 'false')
        return self._request_hmac('GET', path)

    def export_transactions_csv(self, filters: Optional[Dict] = None) -> Dict[str, Any]:
        return self._request('POST', '/transaction/export/csv', filters or {})

    def export_transactions_excel(self, filters: Optional[Dict] = None) -> Dict[str, Any]:
        return self._request('POST', '/transaction/export/excel', filters or {})

    def export_transactions_json(self, filters: Optional[Dict] = None) -> Dict[str, Any]:
        return self._request('POST', '/transaction/export/json', filters or {})

    @staticmethod
    def get_payment_methods() -> List[Dict[str, Any]]:
        return [
            {
                'id': Platega.METHOD_SBP_QR,
                'name': 'СБП QR',
                'description': 'СБП (QR-код) + Sberpay (если подключён)'
            },
            {
                'id': Platega.METHOD_ERIP,
                'name': 'ЕРИП',
                'description': 'Оплата через ЕРИП'
            },
            {
                'id': Platega.METHOD_CARD_ACQUIRING,
                'name': 'Карточный эквайринг',
                'description': 'Карточный эквайринг'
            },
            {
                'id': Platega.METHOD_INTERNATIONAL,
                'name': 'Международная оплата',
                'description': 'Международные карточные платежи'
            },
            {
                'id': Platega.METHOD_CRYPTO,
                'name': 'Криптовалюта',
                'description': 'Криптовалютные платежи'
            }
        ]

    @staticmethod
    def is_success_status(status: str) -> bool:
        return status == Platega.STATUS_CONFIRMED

    @staticmethod
    def is_canceled_status(status: str) -> bool:
        return status == Platega.STATUS_CANCELED

    @staticmethod
    def is_chargeback_status(status: str) -> bool:
        return status == Platega.STATUS_CHARGEBACKED

    def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict] = None,
        extra_headers: Optional[Dict[str, str]] = None
    ) -> Any:
        url = f"{self.API_URL}{endpoint}"

        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'X-MerchantId': self.merchant_id,
            'X-Secret': self.secret,
            'User-Agent': f'Platega-Python-SDK/{self.VERSION}'
        }
        if extra_headers:
            headers.update(extra_headers)

        return self._execute(method, url, headers, data)

    def _request_hmac(
        self,
        method: str,
        path: str,
        data: Optional[Dict] = None
    ) -> Any:
        timestamp = str(int(time.time()))
        body = json.dumps(data) if data is not None else ''
        body_hash = hashlib.sha256(body.encode('utf-8')).hexdigest()
        string_to_sign = f"{method.upper()}\n{path}\n{timestamp}\n\n{body_hash}"
        signature = b64encode(
            hmac.new(
                self.secret.encode('utf-8'),
                string_to_sign.encode('utf-8'),
                hashlib.sha256
            ).digest()
        ).decode('ascii')

        url = f"{self.API_URL}{path}"
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'Authorization': f'PG-HMAC kid={self.merchant_id}, ts={timestamp}, sig={signature}',
            'User-Agent': f'Platega-Python-SDK/{self.VERSION}'
        }
        return self._execute(method, url, headers, data)

    def _execute(
        self,
        method: str,
        url: str,
        headers: Dict[str, str],
        data: Optional[Dict] = None
    ) -> Any:
        body = None
        if data is not None:
            body = json.dumps(data).encode('utf-8')
        elif method == 'POST':
            body = b''

        request = Request(url, data=body, headers=headers, method=method)

        try:
            with urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode('utf-8'))

        except HTTPError as e:
            try:
                error_data = json.loads(e.read().decode('utf-8'))
                message = error_data.get('message', str(e))
            except Exception:
                error_data = {}
                message = str(e)

            raise PlategaAPIError(message, e.code, error_data)

        except URLError as e:
            raise PlategaAPIError(f"Connection error: {e.reason}")

        except json.JSONDecodeError as e:
            raise PlategaAPIError(f"Invalid JSON response: {e}")
