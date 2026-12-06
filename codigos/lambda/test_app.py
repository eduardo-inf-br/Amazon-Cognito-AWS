import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("TABLE_NAME", "Records")

import app


class FakeTable:
    def __init__(self):
        self.items = {}

    def put_item(self, Item, **kwargs):
        self.items[(Item["userId"], Item["itemId"])] = Item

    def query(self, **kwargs):
        # O teste usa o sujeito conhecido; BotoDB expressions não são interpretadas aqui.
        return {"Items": [v for (u, _), v in self.items.items() if u == "user-123"]}

    def get_item(self, Key, **kwargs):
        item = self.items.get((Key["userId"], Key["itemId"]))
        return {"Item": item} if item else {}

    def update_item(self, Key, ExpressionAttributeValues, **kwargs):
        item = self.items.get((Key["userId"], Key["itemId"]))
        if not item:
            raise app.ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
        item.update({"title": ExpressionAttributeValues[":title"],
                     "description": ExpressionAttributeValues[":description"],
                     "status": ExpressionAttributeValues[":status"],
                     "updatedAt": ExpressionAttributeValues[":now"]})
        return {"Attributes": item}

    def delete_item(self, Key, **kwargs):
        if (Key["userId"], Key["itemId"]) not in self.items:
            raise app.ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "DeleteItem")
        del self.items[(Key["userId"], Key["itemId"])]


class Context:
    aws_request_id = "local-test-request"


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeTable()
        self.table_patch = patch.object(app, "table", self.fake)
        self.table_patch.start()
        self.addCleanup(self.table_patch.stop)

    def event(self, method, path, body=None, subject="user-123", params=None):
        return {
            "httpMethod": method,
            "path": path,
            "pathParameters": params,
            "body": json.dumps(body) if body is not None else None,
            "isBase64Encoded": False,
            "requestContext": {"authorizer": {"claims": {"sub": subject}}},
        }

    def test_post_then_get_and_owner_isolation(self):
        created = app.lambda_handler(
            self.event("POST", "/records", {"title": "Teste"}), Context()
        )
        self.assertEqual(created["statusCode"], 201)
        item = json.loads(created["body"])
        self.assertNotIn("userId", item)
        other = app.lambda_handler(self.event(
            "GET", f"/records/{item['itemId']}", subject="other-user",
            params={"id": item["itemId"]}), Context())
        self.assertEqual(other["statusCode"], 404)

    def test_rejects_client_supplied_user_id(self):
        response = app.lambda_handler(self.event(
            "POST", "/records", {"title": "Teste", "userId": "victim"}), Context())
        self.assertEqual(response["statusCode"], 400)

    def test_missing_claim_is_unauthorized(self):
        event = self.event("GET", "/records")
        event["requestContext"]["authorizer"]["claims"] = {}
        self.assertEqual(app.lambda_handler(event, Context())["statusCode"], 401)


if __name__ == "__main__":
    unittest.main()
