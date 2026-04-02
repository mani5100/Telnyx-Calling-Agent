import os
import sys
import json
import base64
import argparse
from dotenv import load_dotenv
from telnyx import Telnyx

load_dotenv()

TELNYX_API_KEY = os.environ.get("TELNYX_API_KEY")
TELNYX_CONNECTION_ID = os.environ.get("TELNYX_CONNECTION_ID")
TELNYX_FROM_NUMBER = os.environ.get("TELNYX_FROM_NUMBER")
QUESTION1_URL = os.environ.get("QUESTION1_URL")
QUESTION2_URL = os.environ.get("QUESTION2_URL")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")

if not WEBHOOK_URL:
    print("Error: WEBHOOK_URL environment variable is required but not set.")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target_number")
    args = parser.parse_args()

    client_state = base64.b64encode(json.dumps({"stage": "Q1_PENDING"}).encode()).decode()

    try:
        client = Telnyx(api_key=TELNYX_API_KEY)
        response = client.calls.dial(
            connection_id=TELNYX_CONNECTION_ID,
            from_=TELNYX_FROM_NUMBER,
            to=args.target_number,
            webhook_url=WEBHOOK_URL,
            client_state=client_state,
        )
        print(f"Call initiated. call_leg_id: {response.data.call_leg_id}")
        sys.exit(0)
    except Exception as e:
        print(f"Error: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
