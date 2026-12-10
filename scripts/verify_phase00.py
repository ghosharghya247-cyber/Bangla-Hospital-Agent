"""Replay the README's synthetic demo through ASGI or a fresh loopback server."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi.testclient import TestClient

from app.main import create_app


def request_json(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def verify(client, *, isolated_test_tenants=False):
    assert request_json(client.get("/health")) == {"status": "ok", "profile": "local-demo"}
    assert client.get("/").status_code == 200
    assert client.get("/docs").status_code == 200
    schema = request_json(client.get("/openapi.json"))
    paths = schema["paths"]
    assert len(paths) == 9
    for path, operations in sorted(paths.items()):
        print(f"{', '.join(sorted(operations)).upper()} {path}")
    turn = paths["/api/calls/{cid}/turn"]["post"]
    assert turn["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/Turn")
    limits = schema["components"]["schemas"]["Turn"]["properties"]["text"]
    assert limits["minLength"] == 1 and limits["maxLength"] == 500
    assert any(p["name"] == "x-demo-tenant" and p["in"] == "header" for p in turn.get("parameters", [])) == isolated_test_tenants
    print(f"OpenAPI {schema['openapi']}; security schemes: {list(schema['components'].get('securitySchemes', {}))}")

    assert request_json(client.get("/api/bookings")) == []
    assert request_json(client.get("/api/sms")) == []
    call = request_json(client.post("/api/calls"))
    assert call["stage"] == "intent" and call["outcome"] == "OPEN"
    call_path = f"/api/calls/{call['call_id']}"
    for index, (message, stage) in enumerate(
        (
            ("সিরিয়াল বুক করতে চাই", "doctor"),
            ("১", "slot"),
            ("১", "name"),
            ("নমুনা রোগী", "age"),
            ("২৫", "phone"),
            ("01000000000", "confirm"),
            ("হ্যাঁ", "done"),
        ),
        start=1,
    ):
        turn_result = request_json(client.post(f"{call_path}/turn", json={"text": message}))
        expected_outcome = "BOOKED" if stage == "done" else "OPEN"
        assert (turn_result["stage"], turn_result["outcome"]) == (stage, expected_outcome)
        print(f"Turn {index} HTTP 200: {stage} / {expected_outcome} | {turn_result['reply']}")
        if stage == "confirm":
            assert request_json(client.get("/api/bookings")) == []
            assert request_json(client.get("/api/sms")) == []
            print("Before confirmation: 0 bookings, 0 SMS rows")

    bookings = request_json(client.get("/api/bookings"))
    sms = request_json(client.get("/api/sms"))
    assert len(bookings) == len(sms) == 1
    assert bookings[0]["serial"] == 1 and bookings[0]["call_id"] == call["call_id"]
    assert sms[0]["booking_id"] == bookings[0]["id"] and sms[0]["status"] == "SIMULATED"
    transcript = request_json(client.get(call_path))["transcript"]
    assert len(transcript) == 15
    assert [row["speaker"] for row in transcript] == ["agent"] + ["caller", "agent"] * 7
    assert all(isinstance(row["at"], int) for row in transcript)
    print("After confirmation: serial 1, 1 SIMULATED SMS row, 15 transcript entries")
    other_tenant = {"X-Demo-Tenant": "demo-b"}
    if isolated_test_tenants:
        request_json(client.get(call_path, headers=other_tenant), status=404)
        assert request_json(client.get("/api/bookings", headers=other_tenant)) == []
        print("Isolated test fixture demo-b: booked call lookup HTTP 404; 0 bookings")
    else:
        assert request_json(client.get(call_path, headers=other_tenant)) == request_json(client.get(call_path))
        print("The stand-alone simulator ignores the tenant header")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http", action="store_true", help="Use a fresh server on 127.0.0.1:8000")
    args = parser.parse_args()
    if args.http:
        with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as client:
            verify(client)
        return
    with TemporaryDirectory() as directory:
        url = f"sqlite:///{Path(directory) / 'phase00.db'}"
        with TestClient(create_app(url, isolated_test_tenants=True)) as client:
            verify(client, isolated_test_tenants=True)


if __name__ == "__main__":
    main()
