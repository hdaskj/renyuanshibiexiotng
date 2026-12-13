import json
import sys
import urllib.error

from e2e_smoke import json_request, multipart_search


def expect_api_error(action, expected_status, expected_code=None):
    try:
        action()
    except RuntimeError as error:
        message = str(error)
        assert f"-> {expected_status}:" in message, message
        if expected_code:
            assert expected_code in message, message
        return
    raise AssertionError(f"Expected HTTP {expected_status}")


def main():
    expect_api_error(
        lambda: json_request("/albums"),
        401,
        "AUTH_REQUIRED",
    )

    _, participant = json_request(
        "/auth/dev-login", "POST", {"username": "participant"}
    )
    _, owner = json_request("/auth/dev-login", "POST", {"username": "owner"})
    participant_token = participant["token"]
    owner_token = owner["token"]

    expect_api_error(
        lambda: json_request(
            "/search-requests",
            "POST",
            {"albumId": "album-cabin", "requestedDays": 0},
            participant_token,
        ),
        422,
        "SEARCH_VALIDATION_FAILED",
    )

    _, pending = json_request(
        "/search-requests",
        "POST",
        {"albumId": "album-cabin", "requestedDays": 7},
        participant_token,
    )
    expect_api_error(
        lambda: json_request(
            f"/search-requests/{pending['id']}",
            "PATCH",
            {"decision": "APPROVE", "approvedDays": 7},
            participant_token,
        ),
        403,
        "OWNER_REQUIRED",
    )

    _, approved = json_request(
        f"/search-requests/{pending['id']}",
        "PATCH",
        {"decision": "APPROVE", "approvedDays": 7},
        owner_token,
    )
    assert approved["status"] == "APPROVED"

    try:
        multipart_search(owner_token, pending["id"], "蓝色针织衫 木屋")
    except urllib.error.HTTPError as error:
        assert error.code == 403, error.code
    else:
        raise AssertionError("Owner must not search with a participant request")

    status, search = multipart_search(
        participant_token, pending["id"], "蓝色针织衫 木屋"
    )
    assert status == 202
    assert len(search["items"]) == 9

    expect_api_error(
        lambda: json_request(
            "/feedback",
            "POST",
            {
                "sessionId": search["id"],
                "resultId": "result-not-from-this-session",
                "relevance": "RELEVANT",
            },
            participant_token,
        ),
        404,
        "RESULT_NOT_FOUND",
    )
    expect_api_error(
        lambda: json_request(
            f"/search-sessions/{search['id']}/results",
            token=owner_token,
        ),
        403,
        "SESSION_FORBIDDEN",
    )

    print(
        json.dumps(
            {
                "status": "passed",
                "requestId": pending["id"],
                "sessionId": search["id"],
                "checks": [
                    "unauthenticated-request",
                    "invalid-duration",
                    "participant-cannot-approve",
                    "owner-cannot-search-as-participant",
                    "forged-feedback-result-rejected",
                    "other-user-cannot-read-results",
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"AUTHORIZATION SMOKE FAILED: {exc}", file=sys.stderr)
        raise
