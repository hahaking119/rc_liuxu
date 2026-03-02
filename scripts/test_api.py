import time

import requests


BASE_URL = "http://localhost:8000"


def main() -> None:
    payload = {
        "business_name": "demo-business",
        "business_id": "order-12345",
        "method": "POST",
        "url": "https://httpbin.org/post",
        "headers": {
            "Content-Type": "application/json",
        },
        "body": '{"event":"payment.succeeded","amount":100}',
    }

    print("Submitting notification...")
    resp = requests.post(f"{BASE_URL}/api/v1/notifications", json=payload, timeout=10)
    print("Submit status:", resp.status_code, resp.text)
    resp.raise_for_status()
    notification_id = resp.json()["notification_id"]

    print("Notification ID:", notification_id)

    # 等待 worker 处理
    time.sleep(5)

    print("Querying notification status...")
    resp2 = requests.get(f"{BASE_URL}/api/v1/notifications/{notification_id}", timeout=10)
    print("Status code:", resp2.status_code)
    print("Body:", resp2.text)


if __name__ == "__main__":
    main()

