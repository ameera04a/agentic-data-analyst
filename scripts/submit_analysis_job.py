"""Submit through the same authenticated admission path as the frontend."""

from getpass import getpass

import httpx


def main():
    token = getpass("Access token: ")
    question = input("Question: ").strip()
    response = httpx.post(
        "http://127.0.0.1:8000/analyses",
        json={"question": question},
        headers={"Authorization": f"Bearer {token}"},
    )
    print(response.status_code, response.json())


if __name__ == "__main__":
    main()
